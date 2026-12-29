"""
영상에서 페이지마다 필기가 없는 화면을 한 장씩 만든다. (화면 번역의 입력)
한 페이지가 떠 있는 동안의 화면 여러 장에서, 자리마다 필기가 없을 때의 픽셀을 모아 한 장으로 합친다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\extract_pages.py
    python ..\\..\\scripts\\extract_pages.py --builds     글머리표가 하나씩 나타난 페이지들도 찾는다 (강의자료 없이 영상만 있을 때)

필요한 것: lecture01.mp4, timeline.csv, view.json (슬라이드 영역과 펜 색. 없으면 1주 1차시의 값)
결과: pages\\page_01.png, page_02.png, ... (슬라이드 영역만 자른 이미지. 교수 얼굴 화면 등에 가린 곳은 바탕색으로 칠한다)
      pages\\cleaned.txt (필기를 이미 지운 화면이라는 표시. 뒤의 단계가 다시 지우지 않는다)
      pages\\builds.json (--builds: 아직 다 나타나지 않은 페이지 → 다 나타난 페이지)
"""
import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import view
from builds import find_builds
from frames import WORKERS, frame_at, one_core, open_video
from view import RECT, SMALL

FIRST_SEC, MORE = 20, 12     # 페이지에 들어온 뒤 이만큼(초)은 1초마다 보고, 그 뒤는 고르게 이만큼만 본다
LOOK_MAX = 60                # 한 페이지에서 볼 화면 수의 한도
KEEP = 15                    # 그 가운데 필기가 적은 이만큼을 합친다


def clock(t):
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"


def times_of(segs):
    """한 페이지에서 볼 시각들. 넘어온 직후 1초는 건너뛴다."""
    out = []
    for a, b in segs:
        first = list(np.arange(a + 1.0, min(b, a + 1 + FIRST_SEC), 1.0)) or [(a + b) / 2]
        out += first
        if b - a > FIRST_SEC + MORE: out += list(np.linspace(a + 1 + FIRST_SEC, b - 1, MORE))
    if len(out) > LOOK_MAX: out = [out[k] for k in np.linspace(0, len(out) - 1, LOOK_MAX).astype(int)]
    return [float(t) for t in out]


def look(video, segs, pens):
    """한 페이지의 화면 가운데 필기가 적은 것들: [(필기 비율, 시각, 화면), ...]"""
    x, y, w, h = RECT
    cap, found = open_video(video), []
    for t in times_of(segs):
        frame = frame_at(cap, t)
        if frame is None: continue
        crop = frame[y:y + h, x:x + w]
        found.append((float((view.pen_mask(crop, pens) > 0).mean()), t, crop.copy()))
        if len(found) > 2 * KEEP: found = sorted(found, key=lambda q: q[:2])[:KEEP]
    cap.release()
    return sorted(found, key=lambda q: q[:2])[:KEEP]


def merge(found, pens):
    """화면 여러 장을 필기 없는 한 장으로 합친다: (화면, 가장 깨끗한 화면의 시각, 끝내 필기에 가렸던 비율)"""
    # 잠깐 나온 페이지에서 두 장만 보았는데 서로 다르면 (화면이 바뀌는 중), 겹쳐서 뒤섞지 않고 먼저 나온 것만 쓴다
    if len(found) == 2 and (cv2.absdiff(found[0][2], found[1][2]).max(axis=2) > 50).mean() > 0.05: found = [min(found, key=lambda q: q[1])]
    # 앞뒤 페이지의 화면이 섞였으면 뺀다: 필기를 빼고 견주어 가운데값과 많이 다른 것
    small = [cv2.resize(f, SMALL, interpolation=cv2.INTER_AREA) for _, _, f in found]
    gray = np.array([cv2.GaussianBlur(cv2.cvtColor(s, cv2.COLOR_BGR2GRAY).astype(np.float32), (3, 3), 0) for s in small])
    ink = [view.pen_mask(s) for s in small]
    middle, usual = np.median(gray, axis=0), view.pen_mask(np.median(small, axis=0).astype(np.uint8))   # usual: 이 가운데 반 넘게 나온 필기
    found = [q for q, g, m in zip(found, gray, ink) if view.residue(g, middle, m | usual, m | usual) <= 5 * view.NEW_PX] or found
    shots = np.array([f for _, _, f in found])
    marks = np.array([cv2.dilate(view.pen_mask(f, pens), view.box(5)) > 0 for f in shots])
    some, every = marks.any(axis=0), marks.all(axis=0)
    page = np.median(shots, axis=0).astype(np.uint8)
    at = np.nonzero(some & ~every)              # 어떤 화면에서는 필기에 가렸던 자리: 가리지 않은 화면들의 가운데값
    if len(at[0]):
        px = shots[:, at[0], at[1]].astype(np.float32)
        px[marks[:, at[0], at[1]]] = np.nan
        page[at] = np.nanmedian(px, axis=0).astype(np.uint8)
    page[every] = shots[0][every]               # 늘 펜 색인 자리는 슬라이드에 원래 있는 색으로 보고 가장 깨끗한 화면의 것을 그대로 쓴다
    return page, found[0][1], float(every.mean())


def make_page(job):
    """한 페이지의 필기 없는 화면을 만든다: (페이지, 화면, 가장 깨끗한 화면의 시각, 끝내 필기에 가렸던 비율). 읽지 못했으면 화면이 None."""
    video, no, segs = job
    found = look(video, segs, view.PENS)
    if not found: return no, None, 0.0, 0.0
    page, t, hidden = merge(found, view.PENS)
    pens = view.fit_pens(page)
    if any(a is not b for a, b in zip(pens, view.PENS)):     # 슬라이드에 펜과 비슷한 옅은 색이 넓게 있다. 범위를 좁힌 펜으로 그 위의 필기도 찾아 지운다
        page, t, hidden = merge(look(video, segs, pens), pens)
    return no, view.fill_cover(page), t, hidden


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--timeline", default="timeline.csv")
    ap.add_argument("--out", default="pages")
    ap.add_argument("--builds", action="store_true", help="글머리표가 하나씩 나타난 페이지들을 찾아 builds.json에 적는다")
    ap.add_argument("--workers", type=int, default=WORKERS)
    args = ap.parse_args()

    segs, order = {}, []
    with open(args.timeline, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            no = int(row["page"])
            segs.setdefault(no, []).append((float(row["start_sec"]), float(row["end_sec"]))); order.append(no)
    out = Path(args.out)
    out.mkdir(exist_ok=True)
    pages = {}
    with ProcessPoolExecutor(min(args.workers, len(segs)), initializer=one_core) as pool:
        for no, page, t, hidden in pool.map(make_page, [(args.video, no, segs[no]) for no in sorted(segs)]):
            if page is None:
                print(f"page_{no:02d}: 화면을 읽지 못함"); continue
            pages[no] = page
            cv2.imencode(".png", page)[1].tofile(str(out / f"page_{no:02d}.png"))
            print(f"page_{no:02d}.png: 가장 깨끗한 화면 {clock(t)}, 늘 펜 색인 곳 {hidden * 100:.2f}%", flush=True)
    for old in out.glob("page_*.png"):           # 지난번에 더 많은 페이지로 나뉘었던 것이 남지 않게 한다
        if int(old.stem.split("_")[1]) not in pages: old.unlink()
    (out / "cleaned.txt").write_text("extract_pages.py가 필기를 지운 화면입니다.\n", encoding="utf-8")
    (out / "builds.json").unlink(missing_ok=True)
    if args.builds:
        builds = {f"page_{a:02d}": f"page_{b:02d}" for a, b in find_builds(pages, [no for no in order if no in pages]).items()}
        (out / "builds.json").write_text(json.dumps(builds, indent=1), encoding="utf-8")
        if builds: print(f"하나씩 나타난 페이지: {', '.join(f'{a} → {b}' for a, b in builds.items())}")
    print(f"\n{len(pages)}장 → {out}")


if __name__ == "__main__":
    main()
