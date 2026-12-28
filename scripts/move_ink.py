"""
필기 옮겨 그리기: 한글 단어에 친 필기를 영문 화면의 맞는 영어 구 자리로 옮겨 그린다.
(4/4 미팅 2번의 셋째 단계. 필기 이벤트 표와 대응표를 써서 실제로 옮긴 화면을 만든다.)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\move_ink.py --start 15 --end 120                 2페이지 구간. 영문 화면 + 옮긴 필기
    python ..\\..\\scripts\\move_ink.py --start 15 --end 120 --delay 4       학생 화면을 4초 늦춰 내보내는 경우
    python ..\\..\\scripts\\move_ink.py --start 15 --end 120 --compare 4     비교 영상 (원본 / 제자리 / 옮김 / 옮김 + 4초 지연)
    ... --stills 78.5,119                                                  그 시각의 비교 그림도 저장
    python ..\\..\\scripts\\move_ink.py --delay 4 --pairs-live                 짝 목록을 수업 중에 만드는 경우 (전체)

필요한 것: lecture01.mp4, pages_ko\\, prepared_en\\, ink\\events.json (ink_events.py 결과), align\\page_XX.json (align_phrases.py 결과)
결과: out\\out_en_ink.mp4 (--compare이면 out\\compare_ink.mp4), out\\ink_still_MMSS.jpg, out\\move_ink_report.csv (획마다 언제 옮겨졌는지)
      --pairs-live이면 이름에 _live가 붙는다 (out_en_ink_live.mp4, compare_ink_live.mp4, ink_still_live_MMSS.jpg, move_ink_report_live.csv)

옮기는 방법:
    획 아래의 한국어 구 → 대응표의 영어 구. 획의 가운데 선(뼈대)을 한국어 구의 가로 범위에서 영어 구의 가로 범위로 옮기고,
    옮긴 뼈대를 원래 펜 굵기로 다시 그린다 (영어 구가 더 길거나 짧아도 선 굵기가 변하지 않는다).
    구의 양 끝 CAP픽셀은 그대로 두고 가운데만 늘이거나 줄여서, 동그라미의 옆선 모양이 변하지 않게 한다.
    밑줄·글씨는 구마다 따로 옮긴다 (영어에서 떨어져 있으면 두 군데로 나뉜다). 동그라미는 끊지 않고 영어 구들을 한꺼번에 감싼다.
    대응표에 없는 필기(수식 위, 빈 곳, 대응표가 없는 페이지)는 제자리에 그린다.

실시간 조건: 획의 대상이 정해진 시각(events.json의 decided) 전에는 그 획이 어디로 갈지 모르므로 제자리에 그리고, 정해지면 옮긴다.
    --delay 초만큼 학생 화면을 늦춰 내보내면, 그 사이에 대상이 정해진 획은 처음부터 영어 자리에 그려진다.

빠르게 만들기: 영상을 1분씩 나눠 --workers개씩 동시에 그린 뒤 이어 붙인다. 프레임마다 그 시각의 화면과 필기 이벤트 표만 보고 그리므로,
    나눠서 그려도 한 번에 그린 것과 같다. (비교 영상, 비교 그림, --pairs-live는 나누지 않고 차례로 그린다)

짝 목록을 수업 중에 만드는 경우 (--pairs-live): 영문 화면은 미리 만들어 두고, 짝 목록(make_pairs.py)은 페이지가 처음 뜬 순간 요청한다고 본다.
    응답이 오고 대응표가 만들어질 때까지 그 페이지의 필기는 제자리에 그리고, 준비되면 옮긴다. 다시 본 페이지는 만들어 둔 것을 바로 쓴다.
    이 스크립트는 API를 부르지 않는다. make_pairs.py를 실행했을 때 기록된 응답 시간(--pairs-log 폴더의 page_XX.json의 seconds)을 쓰고,
    그때 받은 짝으로 만든 대응표를 --align-live 로 주면 수업 중 화면에는 그 대응표를 쓴다. 예:
        python ..\\..\\scripts\\screen\\make_pairs.py --redo --align work\\pairs_live\\align_spec.json --work work\\pairs_live
        python ..\\..\\scripts\\screen\\align_phrases.py --align work\\pairs_live\\align_spec.json --out work\\pairs_live\\align
        python ..\\..\\scripts\\move_ink.py --delay 4 --pairs-live --pairs-log work\\pairs_live --align-live work\\pairs_live\\align
"""
import argparse
import base64
import csv
import json
import re
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent / "screen"))
import align_phrases   # noqa: E402

from frames import WORKERS, cut_video, one_core, read_frames, video_info   # noqa: E402

RECT = (376, 108, 893, 502)   # 영상 안 슬라이드 사각형: x, y, 너비, 높이
CAP = 8                       # 구의 양 끝에서 이만큼은 늘이거나 줄이지 않는다 (동그라미 옆선 보존)
PAD = 10                      # 구의 양 끝 밖으로 나간 필기는 이만큼까지만 함께 옮긴다
MOVE_KINDS = ("ko", "mixed")  # ink_events.py의 분류 중 옮길 대상
PEN = (201, 92, 43)           # 펜 색(BGR). 영상에서 필기 색을 재면 그 값으로 바꾼다
BRIDGE = 7                    # 필기가 검은 글자를 지나며 끊긴 틈을 이 크기까지 이어서 뼈대를 만든다
SEEN = 4                      # 지금까지 그려진 부분을 이만큼 넓혀서, 글자에 가려 끊긴 틈을 잇는다
PART_SEC = 60                 # 나눠 그릴 때 구간 하나의 길이(초)
PAIRS_LOCAL_SEC = 1.0         # 짝 목록을 받은 뒤 대응표를 만드는 시간(초). align_phrases.py 한 페이지 실측 0.8초 이하


def imread_any(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def blue_mask(bgr):
    return cv2.inRange(cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV), (100, 90, 90), (130, 255, 255))


def thin(mask):
    """선의 가운데 한 픽셀만 남긴다 (Zhang-Suen 세선화). 획 하나 크기의 작은 그림에만 쓴다."""
    img = np.pad(mask.astype(np.uint8), 1)
    while True:
        changed = False
        for step in (0, 1):
            p2, p3, p4, p5 = img[:-2, 1:-1], img[:-2, 2:], img[1:-1, 2:], img[2:, 2:]
            p6, p7, p8, p9 = img[2:, 1:-1], img[2:, :-2], img[1:-1, :-2], img[:-2, :-2]
            ring = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            b = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9
            a = sum(((ring[k] == 0) & (ring[k + 1] == 1)).astype(np.uint8) for k in range(8))
            cond = ((p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)) if step == 0 else ((p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0))
            rem = (img[1:-1, 1:-1] == 1) & (b >= 2) & (b <= 6) & (a == 1) & cond
            if rem.any():
                img[1:-1, 1:-1][rem] = 0; changed = True
        if not changed:
            return img[1:-1, 1:-1].astype(bool)


def line_hulls(boxes):
    """같은 줄에 있는 상자들을 하나로 합친다 (동그라미가 감쌀 범위)."""
    rows = []
    for b in sorted(boxes, key=lambda q: (q[1], q[0])):
        for r in rows:
            if abs(r[1] - b[1]) < 6:
                r[0], r[1], r[2], r[3] = min(r[0], b[0]), min(r[1], b[1]), max(r[2], b[2]), max(r[3], b[3]); break
        else:
            rows.append(list(b))
    return rows


def segments(K, E):
    """한국어 상자들(K)의 가로축을 영어 상자들(E)의 가로축으로 옮기는 조각 목록.
    조각 하나 = 한국어 상자 i의 [sx0, sx1) 구간을 영어 상자 j의 [dx0, dx1) 구간으로, 세로로 dy만큼."""
    kw, ew = [b[2] - b[0] for b in K], [b[2] - b[0] for b in E]
    Kt, Et = float(sum(kw)), float(sum(ew))
    ck, ce = np.concatenate([[0.0], np.cumsum(kw)]), np.concatenate([[0.0], np.cumsum(ew)])
    c = float(int(min(CAP, 0.25 * Kt, 0.25 * Et)))
    kx, ex = ([0.0, c, Kt - c, Kt], [0.0, c, Et - c, Et]) if c >= 1 else ([0.0, Kt], [0.0, Et])
    f = lambda a: float(np.interp(a, kx, ex))
    finv = lambda b: float(np.interp(b, ex, kx))
    cuts = sorted({round(float(v), 3) for v in list(ck) + kx + [finv(v) for v in ce]})
    segs = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        if b - a < 1e-6: continue
        mid = (a + b) / 2
        i = min(int(np.searchsorted(ck, mid, side="right")) - 1, len(K) - 1)
        j = min(int(np.searchsorted(ce, f(mid), side="right")) - 1, len(E) - 1)
        segs.append({"i": i, "j": j, "sx0": K[i][0] + a - ck[i], "sx1": K[i][0] + b - ck[i],
                     "dx0": E[j][0] + f(a) - ce[j], "dx1": E[j][0] + f(b) - ce[j]})
    # 구의 양 끝 밖으로 조금 나간 필기 (동그라미의 옆선, 밑줄의 끝)는 크기 그대로 옮긴다
    segs.append({"i": 0, "j": 0, "sx0": K[0][0] - PAD, "sx1": K[0][0], "dx0": E[0][0] - PAD, "dx1": E[0][0]})
    segs.append({"i": len(K) - 1, "j": len(E) - 1, "sx0": K[-1][2], "sx1": K[-1][2] + PAD, "dx0": E[-1][2], "dx1": E[-1][2] + PAD})
    for s in segs:
        k, e = K[s["i"]], E[s["j"]]
        # 영어 글자의 기준선은 상자 아래에서 글자 크기의 0.22배 위, 한글 줄의 아래 끝은 기준선보다 0.11배 아래 (render_en.py의 배치)
        s["dy"] = int(round((e[3] - k[3]) - 0.11 * (e[3] - e[1])))
        for key in ("sx0", "sx1", "dx0", "dx1"):
            s[key] = int(round(s[key]))
    return [s for s in segs if s["sx1"] > s["sx0"] and s["dx1"] > s["dx0"]]


def plan_stroke(e, pairs, size):
    """획 하나를 어떻게 옮길지: 획의 픽셀을 가장 가까운 한국어 상자에 나눠 주고, 상자마다 옮길 조각을 만든다."""
    H, W = size
    x0, y0, x1, y1 = e["mask_box"]
    m = cv2.imdecode(np.frombuffer(base64.b64decode(e["mask"]), np.uint8), cv2.IMREAD_GRAYSCALE) > 0
    if e["shape"] == "circle":   # 동그라미는 끊지 않는다: 감싼 한국어 구 전체 → 영어 구 전체
        units = [(line_hulls([b for p in pairs for b in p["ko_boxes"]]), line_hulls([b for p in pairs for b in p["en_boxes"]]))]
    else:                        # 밑줄·글씨는 구마다 따로
        units = [(p["ko_boxes"], p["en_boxes"]) for p in pairs]
    kboxes = [(u, i, b) for u, (K, _) in enumerate(units) for i, b in enumerate(K)]
    # 뼈대: 글자를 지나며 끊긴 틈을 이은 뒤 가운데 선만 남긴다
    pad = BRIDGE
    big = np.pad(m.astype(np.uint8), pad)
    sk = thin(cv2.morphologyEx(big, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (BRIDGE, BRIDGE))))
    ys, xs = np.nonzero(sk)
    X, Y = xs + x0 - pad, ys + y0 - pad
    ok = (X >= 0) & (X < W) & (Y >= 0) & (Y < H)
    X, Y = X[ok], Y[ok]
    best, bd = np.zeros(len(X), int), np.full(len(X), 1e9)
    for n, (_, _, b) in enumerate(kboxes):
        # 밑줄은 줄 아래에 그려지므로 상자의 아래쪽을 조금 넓혀서 잰다
        d = np.hypot(np.maximum(np.maximum(b[0] - X, X - (b[2] - 1)), 0), np.maximum(np.maximum(b[1] - 4 - Y, Y - (b[3] + 8)), 0)) + 0.01 * n
        sel = d < bd
        best[sel], bd[sel] = n, d[sel]
    full = np.zeros((H, W), np.uint8)
    full[y0:y1, x0:x1][m] = 1
    segs, parts = [], {}
    for u, (K, E) in enumerate(units):
        for s in segments(K, E):
            n = next(k for k, (uu, ii, _) in enumerate(kboxes) if uu == u and ii == s["i"])
            if n not in parts:                             # 이 한국어 상자에 속한 뼈대 픽셀
                parts[n] = np.zeros((H, W), np.uint8)
                parts[n][Y[best == n], X[best == n]] = 1
            part = parts[n]
            rows = np.nonzero(part[:, max(0, s["sx0"]):max(0, s["sx1"])].any(axis=1))[0]
            if len(rows):
                ry0, ry1 = int(rows[0]), int(rows[-1]) + 1
                segs.append(dict(s, part=part[ry0:ry1, max(0, s["sx0"]):max(0, min(W, s["sx1"]))].copy(), ry0=ry0, ry1=ry1))
    # 마스크는 획이 있는 범위만 잘라 둔다: ((y0, y1, x0, x1), 마스크). 그 밖은 모두 0이다
    def cut(mask, margin):
        b = max(0, y0 - margin), min(H, y1 + margin), max(0, x0 - margin), min(W, x1 + margin)
        return b, mask[b[0]:b[1], b[2]:b[3]].copy()
    return {"id": e["id"], "t0": e["t0"], "decided": e["decided"], "erased": e["erased"], "segs": segs, "units": len(units),
            "own": cut(cv2.dilate(full, np.ones((3, 3), np.uint8)), 1 + SEEN),   # 이 획의 픽셀 (가장자리 포함). 뒤에 SEEN픽셀 넓혀 쓸 자리까지
            "near": cut(cv2.dilate(full, np.ones((5, 5), np.uint8)) > 0, 2),     # 제자리 그림에서 지울 범위
            "width": m.sum() / max(1, len(X))}                            # 펜 굵기 = 넓이 / 뼈대 길이


class PageInk:
    def __init__(self, no, ko, en, align, events, align_live=None):
        self.no, self.en, self.en8 = no, en.astype(np.float32), en
        self.blue = cv2.dilate(blue_mask(ko), np.ones((7, 7), np.uint8))
        # 남색 제목 글자는 압축 잡음으로 파랗게 깜빡이므로 필기로 보지 않는다 (ink_events.py와 같은 기준)
        navy = cv2.inRange(cv2.cvtColor(ko, cv2.COLOR_BGR2HSV), (95, 50, 40), (140, 255, 255))
        self.blue |= cv2.dilate(navy, np.ones((3, 3), np.uint8))
        self.enter, self.wait, self.ready = 0.0, None, 0.0   # --pairs-live: 처음 뜬 시각, 짝이 준비되기까지 걸린 시간, 준비된 시각
        self.plans, self.targets = self.plan(align, events, en.shape[:2])
        # 수업 중에 받은 짝으로 만든 대응표가 따로 있으면 수업 중 화면에는 그것을 쓴다
        self.live_plans, self.live_targets = self.plan(align_live, events, en.shape[:2]) if align_live is not None else (self.plans, self.targets)
        widths = [p["width"] for p in self.plans or self.live_plans]
        self.pen_w = int(np.clip(round(float(np.median(widths))), 2, 6)) if widths else 3

    def plan(self, align, events, size):
        """대응표 하나로 옮길 획의 계획과, 획마다 옮겨 갈 짝을 만든다."""
        plans, targets = [], {}
        if align is not None:
            pair_by_id = {p["id"]: p for pa in align["paras"] for p in pa["pairs"]}
            for r in align_phrases.strokes_on_pairs(events, self.no, align["paras"]):
                if r["move"] and r["pairs"] and not r["drawing"]:   # 글자를 지나간 큰 그림·글씨는 제자리에 둔다
                    e = next(q for q in events if q["id"] == r["stroke"])
                    plans.append(plan_stroke(e, [pair_by_id[i] for i in r["pairs"]], size))
                    targets[e["id"]] = r
        return plans, targets

    def alpha(self, crop):
        """이 프레임의 필기(파란 펜)를 얹을 진하기. realtime_sim.py와 같은 방식."""
        k3 = np.ones((3, 3), np.uint8)
        ink = blue_mask(crop) & cv2.bitwise_not(self.blue)
        ink = cv2.dilate(cv2.morphologyEx(ink, cv2.MORPH_CLOSE, k3), k3)
        return cv2.GaussianBlur(ink, (3, 3), 0).astype(np.float32) / 255.0

    def compose(self, crop, a, t, delay, move=True, live=False):
        """영문 화면 위에 필기를 얹는다. move=False면 모두 제자리(3차 미팅의 방식). live=True면 짝이 준비된 뒤에만 옮긴다."""
        H, W = a.shape
        ready = self.ready if live else 0.0
        moved = [p for p in (self.live_plans if live else self.plans)
                 if move and max(p["decided"], ready) <= t + delay and p["t0"] - 0.5 <= t and (p["erased"] is None or t <= p["erased"] + 0.5)]
        keep, ma = a, None
        if moved:
            keep = a.copy()
            for p in moved:
                (y0, y1, x0, x1), near = p["near"]
                keep[y0:y1, x0:x1][near] = 0.0
            ink = (a > 0.5).astype(np.uint8)
            k9 = np.ones((2 * SEEN + 1, 2 * SEEN + 1), np.uint8)
            mb = np.zeros(a.shape, np.uint8)         # 옮긴 뼈대
            for p in moved:
                (oy0, oy1, ox0, ox1), own = p["own"]
                drawn = ink[oy0:oy1, ox0:ox1] * own
                if not drawn.any(): continue
                seen = cv2.dilate(drawn, k9)         # 지금까지 그려진 부분 (글자에 가려 끊긴 틈은 이어 준다)
                for s in p["segs"]:
                    sx0, sx1 = max(0, s["sx0"]), min(W, s["sx1"])
                    if sx1 <= sx0: continue
                    ya, yb, xa, xb = max(s["ry0"], oy0), min(s["ry1"], oy1), max(sx0, ox0), min(sx1, ox1)
                    if yb <= ya or xb <= xa: continue
                    both = s["part"][ya - s["ry0"]:yb - s["ry0"], xa - sx0:xb - sx0] & seen[ya - oy0:yb - oy0, xa - ox0:xb - ox0]
                    if not both.any(): continue
                    src = np.zeros(s["part"].shape, np.float32)
                    src[ya - s["ry0"]:yb - s["ry0"], xa - sx0:xb - sx0] = both
                    wd = s["dx1"] - s["dx0"]
                    if (sx0, sx1) != (s["sx0"], s["sx1"]):     # 화면 밖으로 잘린 만큼 옮길 폭도 줄인다
                        wd = max(1, int(round(wd * (sx1 - sx0) / (s["sx1"] - s["sx0"]))))
                    dst = src if wd == src.shape[1] else cv2.resize(src, (wd, src.shape[0]), interpolation=cv2.INTER_AREA if wd < src.shape[1] else cv2.INTER_LINEAR)
                    dst = (dst > 0.2).astype(np.uint8)
                    Y0, X0 = s["ry0"] + s["dy"], s["dx0"]
                    ya, yb, xa, xb = max(0, Y0), min(H, Y0 + dst.shape[0]), max(0, X0), min(W, X0 + dst.shape[1])
                    if yb > ya and xb > xa:
                        mb[ya:yb, xa:xb] |= dst[ya - Y0:yb - Y0, xa - X0:xb - X0]
            # 뼈대를 원래 펜 굵기로 다시 그린다
            mb = cv2.dilate(mb, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (self.pen_w, self.pen_w)))
            ma = cv2.GaussianBlur(mb * 255, (3, 3), 0).astype(np.float32) / 255.0
        # 필기가 있는 픽셀만 섞는다. 나머지는 영문 화면 그대로다
        out = self.en8.copy()
        at = np.flatnonzero(keep > 0 if ma is None else (keep > 0) | (ma > 0))
        if len(at):
            k = keep.reshape(-1)[at][:, None]
            px = self.en.reshape(-1, 3)[at] * (1 - k) + np.ascontiguousarray(crop).reshape(-1, 3)[at].astype(np.float32) * k
            if ma is not None:
                m = ma.reshape(-1)[at][:, None]
                px = px * (1 - m) + np.array(PEN, np.float32) * m
            out.reshape(-1, 3)[at] = np.clip(px, 0, 255).astype(np.uint8)
        return out


def pairs_status(pg, t, delay):
    """--pairs-live: 이 프레임이 학생 화면에 나갈 때 짝 목록이 어떤 상태인지. 화면을 delay초 늦춰 내보내므로 그때의 실제 시각은 t + delay."""
    if pg is None or pg.wait is None: return ""
    now = t + delay
    if now < pg.ready: return f"finding phrase pairs for this page... {max(0.0, now - pg.enter):.0f} s"
    if now < pg.ready + 5: return f"phrase pairs ready ({pg.wait:.0f} s after the page appeared)"
    return ""


def labeled(img, text):
    bar = np.full((26, img.shape[1], 3), 245, np.uint8)
    cv2.putText(bar, text, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (30, 30, 30), 1, cv2.LINE_AA)
    return np.vstack([bar, img])


# ---------- 구간으로 나눠 동시에 그리기 ----------

def page_at(pages, visits, t):
    """그 시각에 떠 있는 페이지. 모르는 화면이거나 영문 화면이 없는 페이지면 None."""
    return pages.get(next((v["page"] for v in visits if v["start"] <= t < (v["end"] or 1e9)), None))


def pen_color(pg, crop):
    """이 화면의 필기 색 (선의 가운데 픽셀만). 필기가 적으면 None."""
    core = cv2.erode(blue_mask(crop) & cv2.bitwise_not(pg.blue), np.ones((3, 3), np.uint8)) > 0
    return tuple(float(v) for v in np.median(crop[core], axis=0)) if core.sum() > 150 else None


def measure_pen(video, pages, visits, start, end):
    """영상에서 필기가 처음 충분히 보이는 화면을 찾아 펜 색을 잰다: (그 시각, 색). 필기가 없으면 (None, None)."""
    x, y, w, h = RECT
    for t, frame in read_frames(video, start, end):
        pg = page_at(pages, visits, t)
        color = pen_color(pg, frame[y:y + h, x:x + w]) if pg is not None else None
        if color is not None:
            return t, color
    return None, None


_shared = {}   # 구간을 그리는 프로세스마다 한 번 받아 두는 것 (영상 이름, 페이지, 방문 기록, 펜 색)


def start_worker(shared):
    one_core()
    _shared.update(shared)


def draw_part(job):
    """한 구간을 그려 영상 조각 하나로 만든다. 돌려주는 값: (첫 프레임 시각, 프레임 수). 프레임이 없는 구간이면 (None, 0)."""
    global PEN
    start, end, path = job
    g = _shared
    x, y, w, h = RECT
    enc, first_t, count, plain = None, None, 0, PEN
    for t, frame in read_frames(g["video"], start, end):
        if enc is None:
            first_t = t
            enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{frame.shape[1]}x{frame.shape[0]}",
                                    "-r", str(g["fps"]), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                                    "-threads", "2", path], stdin=subprocess.PIPE)
        pg = page_at(g["pages"], g["visits"], t)
        if pg is not None:                       # 어느 페이지인지 모르는 프레임, 영문 화면이 없는 페이지는 원본 그대로
            PEN = g["pen"] if g["pen_t"] is not None and t >= g["pen_t"] else plain
            crop = frame[y:y + h, x:x + w]
            frame[y:y + h, x:x + w] = pg.compose(crop, pg.alpha(crop), t, g["delay"])
        enc.stdin.write(frame.data)
        count += 1
    PEN = plain
    if enc is not None:
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError(f"영상 조각을 만들지 못했습니다: {path}")
    return first_t, count


def draw_all(args, pages, visits, out_path):
    """영상을 PART_SEC초씩 나눠 동시에 그리고 이어 붙인다. 돌려주는 값: (첫 프레임 시각, 프레임 수, 초당 프레임 수)"""
    fps, length, _, _ = video_info(args.video)
    pen_t, pen = measure_pen(args.video, pages, visits, args.start, args.end)
    parts = Path("work") / f"parts_{out_path.stem}"
    shutil.rmtree(parts, ignore_errors=True)     # 지난 실행이 중간에 멈춰 남은 조각
    parts.mkdir(parents=True)
    jobs = [(a, b, str(parts / f"{n:04d}.mp4")) for n, (a, b) in enumerate(cut_video(args.start, args.end, length, fps, PART_SEC))]
    shared = {"video": args.video, "fps": fps, "pages": pages, "visits": visits, "delay": args.delay, "pen": pen, "pen_t": pen_t}
    first_t, count, made = None, 0, []
    with ProcessPoolExecutor(min(args.workers, len(jobs)), initializer=start_worker, initargs=(shared,)) as pool:
        for n, ((_, _, path), (t, c)) in enumerate(zip(jobs, pool.map(draw_part, jobs)), 1):
            if c:
                if first_t is None: first_t = t
                count += c; made.append(path)
            print(f"  {n} / {len(jobs)} 구간", flush=True)
    if not count:
        raise SystemExit("처리한 프레임이 없습니다. --start, --end 값을 확인하세요.")
    names = parts / "list.txt"
    names.write_text("".join(f"file '{Path(q).name}'\n" for q in made), encoding="utf-8")
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(names)]
    cmd += ["-ss", f"{first_t:.3f}", "-t", f"{count / fps:.3f}", "-i", args.video, "-map", "0:v", "-map", "1:a?", "-c:v", "copy"]
    whole = args.start == 0 and args.end is None
    cmd += ["-c:a", "copy"] if whole else ["-c:a", "aac", "-b:a", "160k"]   # 전체면 원래 강의 소리를 그대로 옮긴다
    subprocess.run(cmd + [str(out_path)], check=True)
    shutil.rmtree(parts, ignore_errors=True)
    return first_t, count, fps


def draw_in_order(args, pages, visits, out_path, tag):
    """영상을 앞에서부터 한 프레임씩 그린다 (비교 영상, 비교 그림, --pairs-live). 돌려주는 값: (첫 프레임 시각, 프레임 수, 초당 프레임 수)"""
    global PEN
    cmp_delay, live = args.compare, args.pairs_live
    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"영상을 열지 못했습니다: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    if args.start > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, args.start - 2) * 1000)
    x, y, w, h = RECT
    tmp = str(out_path.with_suffix("")) + "_video_only.mp4"
    out_size = (2 * w, 2 * (h + 26)) if cmp_delay is not None else size
    writer = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), fps, out_size)
    stills = sorted(float(v) for v in args.stills.split(",") if v.strip())
    still_delay = cmp_delay if cmp_delay is not None else (args.delay or 4.0)
    first_t, count, pen_done = None, 0, False

    def panels(crop, pg, a, t, d):
        if live:   # 아래 두 화면: 짝을 수업 전에 만들어 둔 경우 / 수업 중에 만드는 경우
            st = pairs_status(pg, t, d)
            return [labeled(crop, "original (Korean screen)"),
                    labeled(pg.compose(crop, a, t, 0, move=False), "English screen, ink kept in place"),
                    labeled(pg.compose(crop, a, t, d), f"ink moved, pairs prepared before class ({d:g} s screen delay)"),
                    labeled(pg.compose(crop, a, t, d, live=True), f"ink moved, pairs made in class ({d:g} s screen delay)" + (f" | {st}" if st else ""))]
        return [labeled(crop, "original (Korean screen)"),
                labeled(pg.compose(crop, a, t, 0, move=False), "English screen, ink kept in place"),
                labeled(pg.compose(crop, a, t, 0), "English screen, ink moved (no delay)"),
                labeled(pg.compose(crop, a, t, d), f"English screen, ink moved ({d:g} s screen delay)")]

    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if t + 1e-3 < args.start: continue
        if args.end is not None and t >= args.end: break
        ok, frame = cap.retrieve()
        if not ok: break
        if first_t is None: first_t = t
        crop = frame[y:y + h, x:x + w]
        pg = page_at(pages, visits, t)
        if pg is None:                       # 어느 페이지인지 모르는 프레임, 영문 화면이 없는 페이지는 원본 그대로
            img4 = [labeled(crop, "original (Korean screen)")] * 4 if cmp_delay is not None or stills else None
        else:
            a = pg.alpha(crop)
            if not pen_done:                                 # 펜 색을 영상에서 잰다 (선의 가운데 픽셀만)
                color = pen_color(pg, crop)
                if color is not None:
                    PEN = color; pen_done = True
            img4 = panels(crop, pg, a, t, still_delay) if cmp_delay is not None or (stills and t >= stills[0]) else None
            if cmp_delay is None:
                frame[y:y + h, x:x + w] = pg.compose(crop, a, t, args.delay, live=live)
                if live and pairs_status(pg, t, args.delay):   # 슬라이드 위 빈 띠에 짝 목록의 상태를 적는다
                    cv2.putText(frame, pairs_status(pg, t, args.delay), (x + 2, y - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (210, 210, 210), 1, cv2.LINE_AA)
        if stills and t >= stills[0] and img4 is not None:
            grid = np.vstack([np.hstack(img4[:2]), np.hstack(img4[2:])])
            name = out_path.parent / f"ink_still{tag}_{int(stills[0]) // 60:02d}{int(stills[0]) % 60:02d}.jpg"
            cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tofile(str(name))
            print(f"  비교 그림 → {name}")
            stills.pop(0)
        if cmp_delay is not None:
            writer.write(np.vstack([np.hstack(img4[:2]), np.hstack(img4[2:])]))
        else:
            writer.write(frame)
        count += 1
    cap.release(); writer.release()
    if count == 0:
        raise SystemExit("처리한 프레임이 없습니다. --start, --end 값을 확인하세요.")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", tmp, "-ss", f"{first_t:.3f}", "-t", f"{count / fps:.3f}", "-i", args.video,
                    "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out_path)], check=True)
    Path(tmp).unlink(missing_ok=True)
    return first_t, count, fps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--pages-ko", default="pages_ko"); ap.add_argument("--pages-en", default="prepared_en")
    ap.add_argument("--events", default="ink/events.json"); ap.add_argument("--align", default="align", help="대응표 폴더 (page_XX.json)")
    ap.add_argument("--start", type=float, default=0.0); ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--delay", type=float, default=0.0, help="학생 화면을 늦춰 내보내는 시간(초). 이 안에 대상이 정해진 획은 처음부터 영어 자리에 그려진다")
    ap.add_argument("--compare", type=float, default=None, metavar="초", help="비교 영상을 만든다: 원본 / 제자리 / 옮김(지연 없음) / 옮김(이 값만큼 지연)")
    ap.add_argument("--stills", default="", help="비교 그림을 저장할 시각(초)을 쉼표로 구분")
    ap.add_argument("--pairs-live", action="store_true", help="짝 목록을 수업 중에 만드는 경우. 페이지가 처음 뜬 순간 요청하고, 준비될 때까지 그 페이지의 필기는 제자리에 둔다")
    ap.add_argument("--pairs-log", default="work/pairs", help="--pairs-live: make_pairs.py가 남긴 기록 폴더 (page_XX.json의 seconds를 응답 시간으로 쓴다)")
    ap.add_argument("--pairs-sec", type=float, default=None, help="--pairs-live: 기록이 없는 페이지의 응답 시간(초). 기본: 기록 중 가장 긴 값")
    ap.add_argument("--align-live", default=None, help="--pairs-live: 수업 중에 받은 짝으로 만든 대응표 폴더. 빼면 --align과 같은 대응표를 쓴다")
    ap.add_argument("--workers", type=int, default=WORKERS, help=f"영상을 나눠 동시에 그릴 개수 (기본: 이 컴퓨터의 코어 수 {WORKERS})")
    ap.add_argument("--out", default=None, help="결과 영상 (기본 out/out_en_ink.mp4, --compare이면 out/compare_ink.mp4. --pairs-live이면 이름 끝에 _live)")
    args = ap.parse_args()

    data = json.load(open(args.events, encoding="utf-8"))
    events, visits = data["events"], data["visits"]
    pages = {}
    for f in sorted(Path(args.pages_ko).glob("page_*.png")):
        no = int(re.findall(r"\d+", f.stem)[-1])
        enf, af = Path(args.pages_en) / f.name, Path(args.align) / (f.stem + ".json")
        if not enf.exists(): continue
        align = json.load(open(af, encoding="utf-8")) if af.exists() else None
        lf = Path(args.align_live) / (f.stem + ".json") if args.pairs_live and args.align_live else None
        pages[no] = PageInk(no, imread_any(f), imread_any(enf), align, events, json.load(open(lf, encoding="utf-8")) if lf and lf.exists() else None)
    print("대응표가 있는 페이지:", [no for no, p in pages.items() if p.plans] or "없음",
          "| 옮길 획:", sum(len(p.plans) for p in pages.values()))
    live = args.pairs_live
    live_dir = Path(args.align_live or args.align)
    if live and args.align_live:
        print(f"수업 중에 받은 짝의 대응표({args.align_live})로 옮길 획:", sum(len(p.live_plans) for p in pages.values()))
    if live:   # 페이지마다 짝이 준비되는 시각 = 처음 뜬 시각 + 기록된 응답 시간 + 대응표 만드는 시간
        secs = {}
        for f in sorted(Path(args.pairs_log).glob("page_*.json")):
            sec = json.load(open(f, encoding="utf-8")).get("seconds")
            if sec is not None: secs[int(re.findall(r"\d+", f.stem)[-1])] = float(sec)
        fallback = args.pairs_sec if args.pairs_sec is not None else max(secs.values(), default=None)
        if fallback is None:
            raise SystemExit(f"{args.pairs_log} 에 응답 시간 기록이 없습니다. --pairs-sec 로 응답 시간을 정해 주세요.")
        print("짝 목록을 수업 중에 만드는 경우 (페이지가 처음 뜬 시각 → 짝이 준비된 시각):")
        for no, pg in sorted(pages.items()):
            if not (live_dir / f"page_{no:02d}.json").exists(): continue
            pg.enter = min(v["start"] for v in visits if v["page"] == no)
            pg.wait = secs.get(no, fallback) + PAIRS_LOCAL_SEC
            pg.ready = pg.enter + pg.wait
            print(f"  {no}페이지: {pg.enter:.1f}초 → {pg.ready:.1f}초 ({pg.wait:.1f}초" + ("" if no in secs else ", 기록이 없어 가정한 값") + ")")

    cmp_delay = args.compare
    tag = "_live" if live else ""
    out_path = Path(args.out or (f"out/compare_ink{tag}.mp4" if cmp_delay is not None else f"out/out_en_ink{tag}.mp4"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # 보통 영상은 나눠서 동시에 그리고, 비교 영상과 비교 그림, 수업 중에 받은 짝을 쓰는 영상은 차례로 그린다
    if cmp_delay is None and not args.stills and not live:
        first_t, count, fps = draw_all(args, pages, visits, out_path)
    else:
        first_t, count, fps = draw_in_order(args, pages, visits, out_path, tag)
    t_end = first_t + count / fps

    # 획마다 언제 옮겨졌는지
    rows, gone = [], []
    for pg in pages.values():
        for p in (pg.live_plans if live else pg.plans):
            if not (first_t <= p["t0"] < t_end): continue
            r = (pg.live_targets if live else pg.targets)[p["id"]]
            go = max(p["decided"], pg.ready) if live else p["decided"]     # 이 획을 옮길 수 있게 된 시각
            row = {"stroke": p["id"], "page": pg.no, "start": f"{p['t0']:.2f}", "decided": f"{p['decided']:.2f}"}
            if live: row["pairs_ready"] = f"{pg.ready:.2f}"
            row.update({"in_place_sec": f"{max(0.0, go - p['t0']):.2f}", "pieces": p["units"], "ko": r["ko"], "en": r["en"]})
            rows.append(row); gone.append(p["erased"] if p["erased"] is not None else 1e9)
    rep = out_path.parent / f"move_ink_report{tag}.csv"
    with open(rep, "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["stroke"]); wr.writeheader(); wr.writerows(rows)
    print(f"구간 {first_t:.0f}~{t_end:.0f}초, 프레임 {count}장, 옮긴 획 {len(rows)}개")
    if rows:
        wait = np.array([float(r["in_place_sec"]) for r in rows]); t0s = np.array([float(r["start"]) for r in rows]); gone = np.array(gone)
        print(f"  지연 없음: 획을 그리기 시작해서 영어 자리로 옮겨지기까지 평균 {wait.mean():.1f}초, 최대 {wait.max():.1f}초 (그동안은 제자리에 보임)")
        for d in sorted({v for v in (args.delay, cmp_delay) if v}):
            first = wait <= d
            never = ~first & (t0s + wait - d >= gone)      # 옮길 수 있게 되기 전에 지워진 획
            print(f"  화면 {d:g}초 지연: {int(first.sum())}개가 처음부터 영어 자리에 그려지고, {int((~first & ~never).sum())}개는 제자리에 보였다가 옮겨짐"
                  + (f", {int(never.sum())}개는 옮겨지기 전에 지워짐" if never.any() else ""))
    print(f"완료 → {out_path}, {rep}")


if __name__ == "__main__":
    main()
