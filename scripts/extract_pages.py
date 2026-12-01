"""
영상에서 페이지마다 필기가 가장 적은 화면을 한 장씩 뽑는다. (2번 과제: 화면 자체 번역의 입력)

사용법 (C:\\lecture 폴더에서):
    python extract_pages.py

필요한 것: lecture01.mp4, timeline.csv
결과: pages\\page_01.png, page_02.png, ... (슬라이드 영역만 자른 이미지)
"""
import argparse
import csv
from pathlib import Path

import cv2
import numpy as np

RECT = (376, 108, 893, 502)   # 영상 안 슬라이드 사각형: x, y, 너비, 높이


def blue_ratio(bgr):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return float((cv2.inRange(hsv, (100, 90, 90), (130, 255, 255)) > 0).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--timeline", default="timeline.csv")
    ap.add_argument("--out", default="pages")
    args = ap.parse_args()

    segs = []
    with open(args.timeline, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            segs.append((float(row["start_sec"]), float(row["end_sec"]), int(row["page"])))

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"영상을 열지 못했습니다: {args.video}")
    x, y, w, h = RECT
    out = Path(args.out)
    out.mkdir(exist_ok=True)

    best = {}  # page -> (필기량, 시각, 이미지)
    for start, end, page in segs:
        # 구간 안에서 1초 간격으로 보되, 전환 직후 1초는 건너뛴다
        t = start + 1.0
        while t < end:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if not ok:
                break
            crop = frame[y:y + h, x:x + w]
            ink = blue_ratio(crop)
            if page not in best or ink < best[page][0] - 1e-4:
                best[page] = (ink, t, crop.copy())
            # 같은 페이지의 첫 화면이 가장 깨끗하므로 앞쪽 20초만 보면 충분하다
            if t - start > 20:
                break
            t += 1.0
    cap.release()

    for page in sorted(best):
        ink, t, crop = best[page]
        path = out / f"page_{page:02d}.png"
        cv2.imencode(".png", crop)[1].tofile(str(path))
        print(f"{path.name}: {int(t) // 60:02d}:{int(t) % 60:02d} 화면, 파란색 비율 {ink * 100:.2f}%")
    print(f"\n{len(best)}장 → {out}")


if __name__ == "__main__":
    main()
