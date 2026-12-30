"""
강의 영상에서 "몇 초에 몇 페이지가 떠 있는지" 표(timeline.csv)를 만든다.

사용법 (C:\\lecture 폴더에서):
    pip install opencv-python numpy
    python build_timeline.py --video lecture01.mp4 --slides ko

결과:
    timeline.csv   구간별 시작, 끝, 페이지, 점수, 필기량, 검수 필요 여부
    work\\check\\    구간마다 [영상 화면 | 매칭된 원본 페이지]를 나란히 붙인 확인용 이미지
"""
import argparse
import csv
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import view
from frames import WORKERS, one_core, open_video, read_times, video_info
from view import RECT, SMALL   # 영상 안 슬라이드 사각형, 비교할 때 줄여 쓰는 크기 (속도용)

COVER = view.cover_mask(small=True)   # 교수 얼굴 화면 등에 가린 곳은 비교하지 않는다
# 이 점수보다 낮거나 2등과 차이가 작으면 "검수 필요"로 표시
MIN_SCORE = 0.60
MIN_MARGIN = 0.15
# 1등과 점수 차이가 이보다 작은 슬라이드끼리는 (제목만 있고 없는 표지 등) 서로 다른 픽셀 수로 가른다
ALIKE = 0.05
# 이보다 짧은 구간(초)은 전환 중 화면으로 보고 앞 구간에 합친다
MIN_SEGMENT = 2
# 영상을 이만큼(초)씩 나눠 동시에 읽는다
PART_SEC = 60


def imread_any(path):
    """한글 경로에서도 읽히는 imread."""
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def imwrite_any(path, img):
    ok, buf = cv2.imencode(Path(path).suffix, img)
    if ok:
        buf.tofile(str(path))


def page_number(path):
    nums = re.findall(r"\d+", path.stem)
    return int(nums[-1]) if nums else 0


def prep(bgr):
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return cv2.GaussianBlur(gray, (3, 3), 0)


def load_slides(folder):
    paths = [p for p in Path(folder).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")]
    paths.sort(key=page_number)
    if not paths:
        raise SystemExit(f"슬라이드 이미지를 찾지 못했습니다: {folder}")
    pages, grays, colors = [], [], []
    for p in paths:
        img = imread_any(p)
        small = cv2.resize(img, SMALL, interpolation=cv2.INTER_AREA)
        pages.append(page_number(p))
        grays.append(prep(small))
        colors.append(small)
    return pages, np.stack(grays), colors


def match(frame_small, slide_grays):
    """필기 부분을 빼고 각 페이지와의 상관계수를 계산한다."""
    mask = cv2.dilate(view.pen_mask(frame_small), np.ones((3, 3), np.uint8))
    keep = mask == 0
    if COVER is not None: keep &= ~COVER
    a = prep(frame_small)[keep]
    b = slide_grays[:, keep]
    a = a - a.mean()
    b = b - b.mean(axis=1, keepdims=True)
    scores = (b @ a) / (np.sqrt((b**2).sum(axis=1) * (a**2).sum()) + 1e-6)
    return scores, float((mask > 0).mean())


def fmt(sec):
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


_grounds = {}      # 슬라이드 순번 → (바탕색, 원래 있던 펜 색). 거의 같은 슬라이드가 있을 때만 만든다


def closest(small, scores, slide_grays, slide_colors):
    """점수가 가장 높은 슬라이드. 거의 같은 점수의 슬라이드가 또 있으면, 필기를 빼고 다른 픽셀이 훨씬 적은 것."""
    best = int(np.argmax(scores))
    near = [int(k) for k in np.flatnonzero(scores > scores[best] - ALIKE)]
    if len(near) == 1: return best
    now, colored, off = prep(small), view.pen_mask(small), {}
    for k in near:
        if k not in _grounds:
            _grounds[k] = view.Ground(slide_colors[k]), cv2.dilate(view.pen_mask(slide_colors[k]), np.ones((5, 5), np.uint8))
        ground, own = _grounds[k]
        ink = ground.ink(colored, small)
        off[k] = view.residue(now, slide_grays[k], ink & cv2.bitwise_not(own), ink)
    least = min(near, key=lambda k: (off[k], -scores[k]))
    return least if off[best] > view.NEW_PX and off[least] < 0.5 * off[best] else best


def look(sec, crop, slide_grays, slide_colors):
    """슬라이드 부분을 자른 화면 한 장이 몇 번째 슬라이드인지 본다: ((초, 슬라이드 순번, 점수, 2등과 차이, 필기량), 줄인 화면)"""
    small = cv2.resize(crop, SMALL, interpolation=cv2.INTER_AREA)
    scores, ink = match(small, slide_grays)
    best = closest(small, scores, slide_grays, slide_colors)
    margin = float(scores[best] - np.delete(scores, best).max()) if len(scores) > 1 else 1.0
    return (sec, best, float(scores[best]), margin, ink), small


def read_part(job):
    """영상 한 구간에서 1초마다 한 장씩 보고 어느 페이지인지 정한다.
    돌려주는 값: ([(초, 페이지, 점수, 2등과 차이, 필기량), ...], {초: 줄인 화면}, 마지막 프레임 시각)"""
    video, slide_grays, slide_colors, start, end = job
    one_core()
    x, y, w, h = RECT
    rows, crops, next_sec, last_t = [], {}, start, 0.0
    cap = open_video(video)
    for last_t in read_times(cap, start, end):
        if last_t + 1e-3 < next_sec:
            continue
        ok, frame = cap.retrieve()
        if not ok:
            break
        sec = max(next_sec, int(last_t))
        next_sec = sec + 1
        row, small = look(sec, frame[y:y + h, x:x + w], slide_grays, slide_colors)
        rows.append(row)
        crops[sec] = cv2.imencode(".jpg", small)[1]  # 메모리 절약을 위해 압축해 보관
    cap.release()
    return rows, crops, last_t


def merge_rows(rows):
    """1초마다 본 결과를 같은 페이지가 이어지는 구간으로 묶는다: [{"idx": 슬라이드 순번, "rows": [...]}, ...]"""
    segs = []
    for r in rows:
        if segs and segs[-1]["idx"] == r[1]:
            segs[-1]["rows"].append(r)
        else:
            segs.append({"idx": r[1], "rows": [r]})
    # 너무 짧은 구간은 앞 구간에 합친다
    merged = []
    for s in segs:
        if merged and len(s["rows"]) < MIN_SEGMENT:
            merged[-1]["rows"].extend(s["rows"])
        elif merged and merged[-1]["idx"] == s["idx"]:
            merged[-1]["rows"].extend(s["rows"])
        else:
            merged.append(s)
    return merged


def save_table(merged, pages, slide_colors, crops, out, check):
    """구간을 표(timeline.csv)로 쓰고, 구간마다 확인용 이미지를 만든다. 돌려주는 값: 검수가 필요한 구간 수"""
    check_dir = Path(check)
    check_dir.mkdir(parents=True, exist_ok=True)
    review_count = 0
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f)
        wr.writerow(["start", "end", "start_sec", "end_sec", "page", "score", "margin", "ink_max", "review"])
        for n, s in enumerate(merged, 1):
            rs = [r for r in s["rows"] if r[1] == s["idx"]] or s["rows"]
            start, end = s["rows"][0][0], s["rows"][-1][0] + 1
            score = float(np.median([r[2] for r in rs]))
            margin = float(np.median([r[3] for r in rs]))
            ink = max(r[4] for r in s["rows"])
            review = score < MIN_SCORE or margin < MIN_MARGIN
            review_count += review
            page = pages[s["idx"]]
            wr.writerow([fmt(start), fmt(end), start, end, page, f"{score:.3f}", f"{margin:.3f}",
                         f"{ink:.4f}", "Y" if review else ""])
            # 확인용 이미지: 구간 끝 무렵 화면(필기가 가장 많을 때)과 매칭된 페이지
            last = s["rows"][-1][0] if len(s["rows"]) < 3 else s["rows"][-2][0]
            pair = np.hstack([cv2.imdecode(crops[last], cv2.IMREAD_COLOR), slide_colors[s["idx"]]])
            tag = "_REVIEW" if review else ""
            imwrite_any(check_dir / f"{n:03d}_{fmt(start).replace(':', '')}_p{page:02d}{tag}.jpg", pair)
    return review_count


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--slides", default="ko")
    ap.add_argument("--out", default="timeline.csv")
    ap.add_argument("--check", default="work/check")
    ap.add_argument("--workers", type=int, default=WORKERS, help=f"동시에 읽을 구간 수 (기본: 이 컴퓨터의 코어 수 {WORKERS})")
    args = ap.parse_args()

    pages, slide_grays, slide_colors = load_slides(args.slides)
    print(f"슬라이드 {len(pages)}장 읽음")

    fps, length, width, height = video_info(args.video)
    print(f"영상 {width}x{height}, {fps:.2f}fps, 약 {fmt(int(length))}")
    if (width, height) != view.FRAME:
        print(f"주의: 슬라이드 자리는 {view.FRAME[0]}x{view.FRAME[1]} 화면에서 정한 것입니다. find_view.py로 다시 찾아야 합니다.")

    rows = []  # 1초마다: (초, 페이지, 점수, 2등과 차이, 필기량)
    crops, last_t = {}, 0.0
    starts = list(range(0, max(1, int(length)), PART_SEC))
    jobs = [(args.video, slide_grays, slide_colors, a, b) for a, b in zip(starts, starts[1:] + [None])]
    with ProcessPoolExecutor(min(args.workers, len(jobs))) as pool:
        for (_, _, _, start, _), (part, part_crops, part_last) in zip(jobs, pool.map(read_part, jobs)):
            rows += part; crops.update(part_crops); last_t = max(last_t, part_last)
            if start % 300 == 0:
                print(f"  {fmt(start)} 처리 중", flush=True)
    if not rows:
        raise SystemExit("프레임을 읽지 못했습니다.")

    merged = merge_rows(rows)
    review_count = save_table(merged, pages, slide_colors, crops, args.out, args.check)
    print(f"\n마지막 프레임 시각 {fmt(int(last_t))} (플레이어에 보이는 영상 길이와 1초 이내로 같아야 함)")
    print(f"구간 {len(merged)}개 → {args.out}")
    print(f"검수 필요 {review_count}개 (check 폴더에서 파일명에 REVIEW가 붙은 것)")


if __name__ == "__main__":
    main()
