"""
timeline.csv대로 영상 속 슬라이드를 영문 슬라이드로 바꾸고, 펜 필기는 그대로 얹는다.

사용법 (C:\\lecture 폴더에서):
    python compose_en.py --start 0 --end 624          처음 10분 24초만
    python compose_en.py                              영상 전체

필요한 것: lecture01.mp4, timeline.csv, ko\\ (한국어 원본 이미지), en\\ (영문 이미지), ffmpeg
결과: out\\out_en.mp4 (음성은 원본 그대로)
"""
import argparse
import bisect
import csv
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np

import view
from frames import color_args
from view import RECT, SMALL   # 영상 안 슬라이드 사각형, 페이지 확인용 축소 크기

NEAR_BOUNDARY = 1.5           # 페이지가 바뀌는 시각 앞뒤 몇 초를 프레임 단위로 다시 확인할지
LOW_SCORE = 0.5               # 이보다 낮으면 다른 페이지일 수 있으니 전체 페이지와 다시 비교


def imread_any(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def page_number(path):
    nums = re.findall(r"\d+", path.stem)
    return int(nums[-1]) if nums else 0


def prep(bgr):
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return cv2.GaussianBlur(gray, (3, 3), 0)


def load_folder(folder):
    paths = [p for p in Path(folder).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")]
    if not paths:
        raise SystemExit(f"이미지를 찾지 못했습니다: {folder}")
    return {page_number(p): imread_any(p) for p in paths}


def load_timeline(path):
    segs = []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            segs.append((float(row["start_sec"]), float(row["end_sec"]), int(row["page"])))
    return segs


def scores_against(frame_small, grays):
    """필기를 뺀 나머지 부분으로 각 페이지와의 상관계수를 계산한다."""
    mask = cv2.dilate(view.pen_mask(frame_small), np.ones((3, 3), np.uint8))
    keep = mask == 0
    hidden = view.cover_mask(small=True)
    if hidden is not None: keep &= ~hidden
    a = prep(frame_small)[keep]
    b = grays[:, keep]
    a = a - a.mean()
    b = b - b.mean(axis=1, keepdims=True)
    return (b @ a) / (np.sqrt((b**2).sum(axis=1) * (a**2).sum()) + 1e-6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--timeline", default="timeline.csv")
    ap.add_argument("--ko", default="ko")
    ap.add_argument("--en", default="en")
    ap.add_argument("--out", default="out/out_en.mp4")
    ap.add_argument("--start", type=float, default=0.0, help="시작 시각(초)")
    ap.add_argument("--end", type=float, default=None, help="끝 시각(초)")
    ap.add_argument("--no-ink", action="store_true", help="필기를 얹지 않고 슬라이드만 교체")
    args = ap.parse_args()

    x, y, w, h = RECT
    hidden = view.cover_mask()
    segs = load_timeline(args.timeline)
    starts = [s[0] for s in segs]
    boundaries = starts[1:]
    ko_raw, en_raw = load_folder(args.ko), load_folder(args.en)
    used = sorted({s[2] for s in segs})
    missing = [p for p in used if p not in en_raw or p not in ko_raw]
    if missing:
        raise SystemExit(f"ko 또는 en 폴더에 없는 페이지: {missing}")

    idx_of = {p: i for i, p in enumerate(used)}
    ko_small = np.stack([prep(cv2.resize(ko_raw[p], SMALL, interpolation=cv2.INTER_AREA)) for p in used])
    en_img, ko_blue = {}, {}
    for p in used:
        en_img[p] = cv2.resize(en_raw[p], (w, h), interpolation=cv2.INTER_AREA).astype(np.float32)
        ko_rect = cv2.resize(ko_raw[p], (w, h), interpolation=cv2.INTER_AREA)
        # 원본 슬라이드에 원래 있던 파란 부분은 필기로 보지 않는다
        ko_blue[p] = cv2.dilate(view.pen_mask(ko_rect), view.box(7))

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"영상을 열지 못했습니다: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if args.start > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, args.start - 2) * 1000)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    tmp = str(Path(args.out).with_suffix("")) + "_video_only.mp4"
    writer = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    kernel3 = np.ones((3, 3), np.uint8)
    first_t, count, changed = None, 0, 0

    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if t + 1e-3 < args.start:
            continue
        if args.end is not None and t >= args.end:
            break
        ok, frame = cap.retrieve()
        if not ok:
            break
        if first_t is None:
            first_t = t
        crop = frame[y:y + h, x:x + w]

        # 이 프레임의 페이지: 기본은 timeline, 경계 근처이거나 점수가 낮으면 프레임 단위로 다시 확인
        i = max(0, bisect.bisect_right(starts, t) - 1)
        page = segs[i][2]
        small = cv2.resize(crop, SMALL, interpolation=cv2.INTER_AREA)
        near = any(abs(t - b) < NEAR_BOUNDARY for b in boundaries[max(0, i - 1):i + 1])
        if near:
            sc = scores_against(small, ko_small)
        else:
            own = scores_against(small, ko_small[idx_of[page]:idx_of[page] + 1])[0]
            sc = scores_against(small, ko_small) if own < LOW_SCORE else None
        if sc is not None:
            best = used[int(np.argmax(sc))]
            if best != page and sc[idx_of[best]] > sc[idx_of[page]] + 0.1:
                page = best
                changed += 1

        new = en_img[page]
        if not args.no_ink:
            ink = view.pen_mask(crop) & cv2.bitwise_not(ko_blue[page])
            ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, kernel3)
            ink = cv2.dilate(ink, kernel3)
            alpha = (cv2.GaussianBlur(ink, (3, 3), 0).astype(np.float32) / 255.0)[..., None]
            new = new * (1 - alpha) + crop.astype(np.float32) * alpha
        if hidden is not None: new = np.where(hidden[..., None], crop, new)      # 교수 얼굴 화면은 원래 영상 그대로
        frame[y:y + h, x:x + w] = np.clip(new, 0, 255).astype(np.uint8)
        writer.write(frame)
        count += 1
        if count % int(fps * 60) == 0:
            print(f"  {count / fps / 60:.0f}분 분량 처리")

    cap.release()
    writer.release()
    if count == 0:
        raise SystemExit("처리한 프레임이 없습니다. --start, --end 값을 확인하세요.")
    print(f"프레임 {count}장 합성 (timeline과 다르게 프레임 단위로 고친 것 {changed}장)")

    # 원본 음성을 붙이고 일반 플레이어에서 재생되는 형식으로 다시 저장
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", tmp,
           "-ss", f"{first_t:.3f}", "-t", f"{count / fps:.3f}", "-i", args.video,
           "-map", "0:v", "-map", "1:a?", *color_args(args.video), "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", args.out]
    subprocess.run(cmd, check=True)
    Path(tmp).unlink(missing_ok=True)
    print(f"완료 → {args.out}")


if __name__ == "__main__":
    main()
