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
from itertools import chain
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent / "screen"))
import align_phrases   # noqa: E402

import view   # noqa: E402
from frames import WORKERS, color_args, cut_video, frame_at, last_before, one_core, open_video, read_frames, steady, video_info   # noqa: E402
from ink_events import own_ink   # noqa: E402
from view import RECT   # noqa: E402  영상 안 슬라이드 사각형

CAP = view.px(8)              # 구의 양 끝에서 이만큼은 늘이거나 줄이지 않는다 (동그라미 옆선 보존)
PAD = view.px(10)             # 구의 양 끝 밖으로 나간 필기는 이만큼까지만 함께 옮긴다
MOVE_KINDS = ("ko", "mixed")  # ink_events.py의 분류 중 옮길 대상
COLORS = [p.bgr for p in view.PENS]   # 펜마다 옮긴 획을 그릴 색(BGR). 영상에서 필기 색을 재면 그 값으로 바꾼다
UNDER = [False] * len(COLORS)         # 펜마다: 글자가 필기 위로 비쳐 보이는지 (형광펜처럼). 영상에서 재서 정한다
BRIDGE = view.odd(7)          # 필기가 검은 글자를 지나며 끊긴 틈을 이 크기까지 이어서 뼈대를 만든다
NEAR = 2 * (view.odd(3) // 2) + 3     # 획의 둘레까지: alpha()가 필기를 넓히고 흐린 만큼
THICK = 2.6 * view.K          # 이보다 굵으면 굵은 펜 (1주 1차시의 펜은 2.3픽셀)
SEEN = view.px(4)             # 지금까지 그려진 부분을 이만큼 넓혀서, 글자에 가려 끊긴 틈을 잇는다
PART_SEC = 60                 # 나눠 그릴 때 구간 하나의 길이(초)
PAIRS_LOCAL_SEC = 1.0         # 짝 목록을 받은 뒤 대응표를 만드는 시간(초). align_phrases.py 한 페이지 실측 0.8초 이하


def imread_any(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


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
            if abs(r[1] - b[1]) < view.px(6):
                r[0], r[1], r[2], r[3] = min(r[0], b[0]), min(r[1], b[1]), max(r[2], b[2]), max(r[3], b[3]); break
        else:
            rows.append(list(b))
    return rows


def circle_unit(pairs, bbox):
    """동그라미가 감싼 한국어와 영어의 상자, 그리고 segments()에 줄 값. 여러 줄을 감싼 동그라미는 줄마다 끊지 않고 한 덩어리로 옮긴다."""
    K, E = (line_hulls([b for p in pairs for b in p[key]]) for key in ("ko_boxes", "en_boxes"))
    row, whole = None, lambda rows: [min(r[0] for r in rows), min(r[1] for r in rows), max(r[2] for r in rows), max(r[3] for r in rows)]   # noqa: E731
    if len(K) > 1:
        k, e = whole(K), whole(E)
        if e[3] - e[1] < 1.5 * (k[3] - k[1]):
            row = max(E, key=lambda r: r[3]); row = row[3] - row[1]
            K, E = [k], [e]
    # 글자보다 넓게 감싼 옆선까지 함께 옮긴다
    return K, E, row, tuple(int(np.clip(v, PAD, view.px(60))) for v in (K[0][0] - bbox[0] + 1, bbox[2] - K[-1][2] + 1))


def segments(K, E, row=None, pads=(PAD, PAD)):
    """한국어 상자들(K)의 가로축을 영어 상자들(E)의 가로축으로 옮기는 조각 목록.
    조각 하나 = 한국어 상자 i의 [sx0, sx1) 구간을 영어 상자 j의 [dx0, dx1) 구간으로, 세로로 dy만큼.
    row: 영어 상자가 여러 줄을 합친 것일 때 한 줄의 높이. pads: 구의 왼쪽, 오른쪽 끝 밖으로 나간 필기를 옮길 폭."""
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
    segs.append({"i": 0, "j": 0, "sx0": K[0][0] - pads[0], "sx1": K[0][0], "dx0": E[0][0] - pads[0], "dx1": E[0][0]})
    segs.append({"i": len(K) - 1, "j": len(E) - 1, "sx0": K[-1][2], "sx1": K[-1][2] + pads[1], "dx0": E[-1][2], "dx1": E[-1][2] + pads[1]})
    for s in segs:
        k, e = K[s["i"]], E[s["j"]]
        # 영어 글자의 기준선은 상자 아래에서 글자 크기의 0.22배 위, 한글 줄의 아래 끝은 기준선보다 0.11배 아래 (render_en.py의 배치)
        s["dy"] = int(round((e[3] - k[3]) - 0.11 * (row or e[3] - e[1])))
        for key in ("sx0", "sx1", "dx0", "dx1"):
            s[key] = int(round(s[key]))
    return [s for s in segs if s["sx1"] > s["sx0"] and s["dx1"] > s["dx0"]]


def text_near(ko):
    """화면의 글자와 그 둘레 (0 또는 1). 필기는 여기를 지날 때 펜 색으로 보이지 않아 끊긴다."""
    gray = cv2.cvtColor(ko, cv2.COLOR_BGR2GRAY)
    return cv2.dilate((cv2.absdiff(gray, cv2.medianBlur(gray, view.odd(21))) > 40).astype(np.uint8), view.box(5))


def replaced_text(ko, en):
    """(한국어 글자가 있다가 바뀐 자리, 새로 쓴 영어 글자의 진하기 0~1, 영문 화면에 있는 모든 글자의 진하기). 글자가 필기 위로 비쳐 보이는 영상에서 한국어를 빼고 영어를 비치게 할 때 쓴다."""
    def ink(img):
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return cv2.absdiff(gray, cv2.medianBlur(gray, view.odd(21))).astype(np.float32)
    changed = cv2.dilate((cv2.absdiff(ko, en).max(axis=2) > 30).astype(np.uint8), view.box(5))
    gone, letters = cv2.dilate((ink(ko) > 25).astype(np.uint8), view.box(3)) & changed, np.clip((ink(en) - 15) / 60, 0, 1).astype(np.float16)
    return gone, letters * changed, letters


def doubled(pairs, box):
    """"응용 계층(application layer)"의 두 짝처럼 같은 영어 구를 쓰는 짝 가운데 그리지 않을 쪽의 번호. 한 획을 같은 자리에 두 번 그리지 않게, 획이 지나간 만큼으로 보아 영어 구를 더 많이 덮는 쪽만 그린다."""
    wide = lambda boxes: sum(b[2] - b[0] for b in boxes)   # noqa: E731
    def share(p):       # 짝의 한국어 가운데 획이 지나간 비율 (밑줄은 상자의 아래에 있다)
        return sum(max(0, min(b[2], box[2]) - max(b[0], box[0])) for b in p["ko_boxes"]
                   if b[1] < box[3] and box[1] < b[3] + 0.9 * (b[3] - b[1])) / max(1, wide(p["ko_boxes"]))
    out = set()
    for p in pairs:
        same = [q for q in pairs if q["id"] in p.get("same_as", []) and q["id"] not in out]
        if not same: continue
        if share(p) * wide(p["en_boxes"]) > 1.15 * sum(share(q) * min(wide(q["en_boxes"]), wide(p["en_boxes"])) for q in same): out |= {q["id"] for q in same}
        else: out.add(p["id"])
    return out


def plan_stroke(e, pairs, size, text=None, pen_w=None):
    """획 하나를 어떻게 옮길지: 획의 픽셀을 가장 가까운 한국어 상자에 나눠 주고, 상자마다 옮길 조각을 만든다.
    text: 그 화면의 text_near(). 주면 끊긴 틈을 글자 둘레에서만 이어, 여러 번 겹쳐 그린 동그라미의 선들이 한 덩어리로 붙지 않는다.
    pen_w: 그 펜의 굵기. 주면 펜보다 훨씬 두꺼운 획(칠한 자리)은 뼈대 대신 모양 그대로 옮긴다."""
    H, W = size
    x0, y0, x1, y1 = e["mask_box"]
    m = cv2.imdecode(np.frombuffer(base64.b64decode(e["mask"]), np.uint8), cv2.IMREAD_GRAYSCALE) > 0
    if e["shape"] == "circle":   # 동그라미는 끊지 않는다: 감싼 한국어 구 전체 → 영어 구 전체
        units = [circle_unit(pairs, e["mask_box"])]
    else:                        # 밑줄·글씨는 구마다 따로
        skip = doubled(pairs, e["mask_box"])
        units = [(p["ko_boxes"], [] if p["id"] in skip else p["en_boxes"]) for p in pairs]
    kboxes = [(u, i, b) for u, (K, *_) in enumerate(units) for i, b in enumerate(K)]
    # 뼈대: 글자를 지나며 끊긴 틈을 이은 뒤 가운데 선만 남긴다
    pad = BRIDGE
    big = np.pad(m.astype(np.uint8), pad)
    joined = cv2.morphologyEx(big, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (BRIDGE, BRIDGE)))
    if text is not None:
        there = cv2.copyMakeBorder(text, pad, pad, pad, pad, cv2.BORDER_CONSTANT)[y0:y1 + 2 * pad, x0:x1 + 2 * pad]
        joined = cv2.morphologyEx(big, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) | (joined & there)
    sk = thin(joined)
    # 형광펜처럼 여러 번 칠해 한 덩어리가 된 획: 펜 굵기로는 깎이지 않고 남는 부분이 절반을 넘는다. 두 번 겹쳐 그린 동그라미처럼 사이가 빈 획은 아니다.
    # 가는 펜은 글자에 친 작은 고리도 글자 틈을 메우면 덩어리가 되므로 실제 필기만으로 잰다
    solid = False
    if pen_w:
        filled = big if text is None else big | (joined & cv2.erode(there, np.ones((3, 3), np.uint8)))   # 글자가 비친 자리만 메운 모양
        k = int(round(1.6 * pen_w)) + 1
        shape, most = (filled, 0.5) if pen_w >= THICK else (big, 0.6)
        solid = cv2.morphologyEx(shape, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))).sum() > most * shape.sum()
        if solid: sk = filled > 0
    ys, xs = np.nonzero(sk)
    X, Y = xs + x0 - pad, ys + y0 - pad
    ok = (X >= 0) & (X < W) & (Y >= 0) & (Y < H)
    X, Y = X[ok], Y[ok]
    best, bd = np.zeros(len(X), int), np.full(len(X), 1e9)
    for n, (_, _, b) in enumerate(kboxes):
        # 밑줄은 줄 아래에 그려지므로 상자의 아래쪽을 조금 넓혀서 잰다
        d = np.hypot(np.maximum(np.maximum(b[0] - X, X - (b[2] - 1)), 0), np.maximum(np.maximum(b[1] - view.px(4) - Y, Y - (b[3] + view.px(8))), 0)) + 0.01 * n
        sel = d < bd
        best[sel], bd[sel] = n, d[sel]
    full = np.zeros((H, W), np.uint8)
    full[y0:y1, x0:x1][m] = 1
    segs, parts = [], {}
    for u, unit in enumerate(units):
        for s in segments(*unit) if unit[1] else []:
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
    return {"id": e["id"], "t0": e["t0"], "decided": e["decided"], "erased": e["erased"], "pen": e.get("pen", 0), "segs": segs, "units": len(units),
            "own": cut(cv2.dilate(full, np.ones((3, 3), np.uint8)), 1 + SEEN),   # 이 획의 픽셀 (가장자리 포함). 뒤에 SEEN픽셀 넓혀 쓸 자리까지
            "near": cut(cv2.dilate(full, np.ones((NEAR, NEAR), np.uint8)) > 0, NEAR // 2),     # 제자리 그림에서 지울 범위
            "solid": solid, "width": m.sum() / max(1, len(X))}            # 펜 굵기 = 넓이 / 뼈대 길이


class PageInk:
    def __init__(self, no, ko, en, align, events, align_live=None):
        self.no, self.en8 = no, en              # 페이지마다 모든 그리기 프로세스가 하나씩 갖는 것이라 크지 않게 둔다
        self.pens = view.fit_pens(ko)
        self.own = own_ink(cv2.cvtColor(ko, cv2.COLOR_BGR2HSV), self.pens).astype(np.uint8) * 255   # 슬라이드에 원래 있는 펜 색 부분
        self.text = text_near(ko)
        self.gone, self.over, self.letters = replaced_text(ko, en)
        gray = cv2.cvtColor(ko, cv2.COLOR_BGR2GRAY)
        self.dark = cv2.absdiff(gray, cv2.medianBlur(gray, view.odd(21))) > 60     # 화면의 글자
        self.hidden = view.cover_mask()          # 교수 얼굴 화면 등에 가린 부분은 원래 영상을 그대로 보인다
        self.enter, self.wait, self.ready = 0.0, None, 0.0   # --pairs-live: 처음 뜬 시각, 짝이 준비되기까지 걸린 시간, 준비된 시각
        self.plans, self.targets = self.plan(align, events, en.shape[:2])
        # 수업 중에 받은 짝으로 만든 대응표가 따로 있으면 수업 중 화면에는 그것을 쓴다
        self.live_plans, self.live_targets = self.plan(align_live, events, en.shape[:2]) if align_live is not None else (self.plans, self.targets)
        self.pen_w = {}
        self.measure_width(self.plans or self.live_plans)

    def measure_width(self, plans):
        """펜마다 굵기를 정한다: 옮길 획들의 굵기 가운데 가운데값."""
        for n in {p["pen"] for p in plans if not p["solid"]}:
            self.pen_w[n] = int(np.clip(round(float(np.median([p["width"] for p in plans if p["pen"] == n and not p["solid"]]))), view.px(2), view.px(9)))

    def plan(self, align, events, size):
        """대응표 하나로 옮길 획의 계획과, 획마다 옮겨 갈 짝을 만든다."""
        plans, targets, habits = [], {}, PenHabits()
        for e in events: habits.learn(e)
        if align is not None:
            pair_by_id = {p["id"]: p for pa in align["paras"] for p in pa["pairs"]}
            for r in align_phrases.strokes_on_pairs(events, self.no, align["paras"]):
                if r["move"] and r["pairs"] and not r["drawing"]:   # 글자를 지나간 큰 그림·글씨는 제자리에 둔다
                    e = next(q for q in events if q["id"] == r["stroke"])
                    plans.append(plan_stroke(e, [pair_by_id[i] for i in r["pairs"]], size, self.text, habits.width(e.get("pen", 0))))
                    targets[e["id"]] = r
        return plans, targets

    def alpha(self, crop):
        """이 프레임의 필기를 얹을 진하기. realtime_sim.py와 같은 방식."""
        k3 = view.box(3)
        ink = view.pen_mask(crop, self.pens) & cv2.bitwise_not(self.own)
        wide = cv2.dilate(cv2.morphologyEx(ink, cv2.MORPH_CLOSE, k3), k3)
        lost = (wide > 0) & (ink == 0) & (self.gone > 0)
        if lost.any():       # 영어로 바뀐 한국어 글자가 필기 위로 비친 자리: 필기가 지나간 곳이면 필기로 채우고 (compose), 아니면 비운다
            filled = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (BRIDGE, BRIDGE)))
            wide[lost & (filled == 0)] = 0
        return cv2.GaussianBlur(wide, (3, 3), 0).astype(np.float32) / 255.0

    def pen_at(self, crop, box):
        """box 안의 픽셀마다 가장 가까운 필기의 펜 번호."""
        x0, y0, x1, y1 = box
        if len(self.pens) < 2: return np.full((y1 - y0, x1 - x0), self.pens[0].no if self.pens else 0)
        hsv, k = cv2.cvtColor(crop[y0:y1, x0:x1], cv2.COLOR_BGR2HSV), 2 * BRIDGE + 1
        near = [cv2.blur((view.in_ranges(hsv, p.strong) > 0).astype(np.float32), (k, k)) for p in self.pens]
        return np.array([p.no for p in self.pens])[np.argmax(near, axis=0)]

    def compose(self, crop, a, t, delay, move=True, live=False):
        """영문 화면 위에 필기를 얹는다. move=False면 모두 제자리(3차 미팅의 방식). live=True면 짝이 준비된 뒤에만 옮긴다."""
        H, W = a.shape
        ready = self.ready if live else 0.0
        moved = [p for p in (self.live_plans if live else self.plans)
                 if move and max(p["decided"], ready) <= t + delay and p["t0"] - 0.5 <= t and (p["erased"] is None or t <= p["erased"] + 0.5)]
        keep, layers = a, []                         # 제자리에 둘 필기의 진하기 / 펜마다 (색, 옮긴 필기의 진하기)
        if moved:
            keep = a.copy()
            for p in moved:
                (y0, y1, x0, x1), near = p["near"]
                keep[y0:y1, x0:x1][near] = 0.0
            ink = (a > 0.5).astype(np.uint8)
            k9 = np.ones((2 * SEEN + 1, 2 * SEEN + 1), np.uint8)
            bones = {n: np.zeros(a.shape, np.uint8) for n in sorted({p["pen"] for p in moved})}   # 펜마다 옮긴 뼈대
            solid = {n: np.zeros(a.shape, np.uint8) for n in sorted({p["pen"] for p in moved if p["solid"]})}   # 모양 그대로 옮긴 획
            for p in moved:
                (oy0, oy1, ox0, ox1), own = p["own"]
                drawn = ink[oy0:oy1, ox0:ox1] * own
                if not drawn.any(): continue
                mb = (solid if p["solid"] else bones)[p["pen"]]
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
            for n, mb in bones.items():
                size = self.pen_w.get(n, view.px(3))
                mb = cv2.dilate(mb, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
                if n in solid: mb |= solid[n]
                layers.append((COLORS[n], cv2.GaussianBlur(mb * 255, (3, 3), 0).astype(np.float32) / 255.0))
        # 필기가 있는 픽셀만 섞는다. 나머지는 영문 화면 그대로다
        out = self.en8.copy()
        some = keep > 0
        for _, ma in layers: some |= ma > 0
        at = np.flatnonzero(some)
        if len(at):
            k = keep.reshape(-1)[at][:, None]
            over, letters = (m.reshape(-1)[at][:, None].astype(np.float32) for m in (self.over, self.letters))     # 새로 쓴 영어 글자, 영문 화면의 모든 글자
            src = np.ascontiguousarray(crop).reshape(-1, 3)[at].astype(np.float32)
            fix = np.flatnonzero((k[:, 0] > 0) & ((self.gone.reshape(-1)[at] > 0) | (over[:, 0] > 0)))
            if len(fix):         # 제자리에 둔 필기에서 한국어 글자가 비친 픽셀은 펜 색으로 바꾸고, 글자가 비치는 펜이면 영어 글자를 위에 보인다
                fy, fx = np.divmod(at[fix], W); box = fx.min(), fy.min(), fx.max() + 1, fy.max() + 1
                pen = self.pen_at(crop, box)[fy - box[1], fx - box[0]]
                color = np.array(COLORS, np.float32)[pen]
                other = (np.abs(src[fix] - color).max(axis=1) > 60) & (self.gone.reshape(-1)[at[fix]] > 0)
                src[fix[other]] = color[other]
                k[fix] *= 1 - over[fix] * np.array(UNDER)[pen][:, None]
            px = self.en8.reshape(-1, 3)[at].astype(np.float32) * (1 - k) + src * k
            for n, (color, ma) in zip(bones if moved else (), layers):
                m = ma.reshape(-1)[at][:, None]
                if UNDER[n]: m = m * (1 - letters)
                px = px * (1 - m) + np.array(color, np.float32) * m
            out.reshape(-1, 3)[at] = np.clip(px, 0, 255).astype(np.uint8)
        if self.hidden is not None: out[self.hidden] = crop[self.hidden]
        return out


class PenHabits:
    """획들을 보고 알아낸 펜의 성질: 굵기, 글자가 필기 위로 비쳐 보이는지 (형광펜처럼 글자 아래에 깔리는 펜)."""
    def __init__(self):
        self.widths, self.on_text = {}, {}       # 펜 번호 → 획마다의 굵기 / [획이 지나간 글자 픽셀 수, 그 가운데 펜 색으로 덮인 수]

    def learn(self, e, page=None):
        """획 하나를 센다. page: 그 획이 있는 화면 (PageInk). 없으면 굵기만 잰다."""
        if not e.get("mask"): return
        n, (x0, y0, x1, y1) = e.get("pen", 0), e["mask_box"]
        m = (cv2.imdecode(np.frombuffer(base64.b64decode(e["mask"]), np.uint8), cv2.IMREAD_GRAYSCALE) > 0).astype(np.uint8)
        big = cv2.copyMakeBorder(m, BRIDGE, BRIDGE, BRIDGE, BRIDGE, cv2.BORDER_CONSTANT, value=0)
        edge = sum(cv2.arcLength(c, True) for c in cv2.findContours(big, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)[0])
        self.widths.setdefault(n, []).append(2 * np.count_nonzero(m) / max(1.0, edge))
        if page is None: return
        at = (cv2.morphologyEx(big, cv2.MORPH_CLOSE, view.box(7))[BRIDGE:-BRIDGE, BRIDGE:-BRIDGE] > 0) & page.dark[y0:y1, x0:x1]
        c = self.on_text.setdefault(n, [0, 0]); c[0] += int(at.sum()); c[1] += int(m[at].sum())

    def width(self, n):
        """펜의 굵기 (픽셀). 획을 몇 개 보기 전에는 None."""
        return float(np.median(self.widths[n])) if len(self.widths.get(n, ())) >= 5 else None

    def covered(self, n):
        """지나간 글자 가운데 필기에 덮인 비율. 글자를 충분히 지나가기 전에는 None."""
        a, b = self.on_text.get(n, (0, 0))
        return b / a if a >= view.area(200) else None

    def under(self):
        """펜마다 글자가 필기 위로 비쳐 보이는지."""
        return [(1.0 if self.covered(n) is None else self.covered(n)) < 0.65 for n in range(len(COLORS))]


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


def pen_colors(pg, crop, known):
    """이 화면에서 아직 재지 않은 펜들의 색을 잰다 (선의 가운데 픽셀만): {펜 번호: 색}. 필기가 적은 펜은 빠진다."""
    if len(known) == len(view.PENS): return {}
    hsv, out = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV), {}
    for p in pg.pens:
        if p.no in known: continue
        core = cv2.erode(view.in_ranges(hsv, p.strong) & cv2.bitwise_not(pg.own), np.ones((3, 3), np.uint8)) > 0
        if core.sum() > view.area(150): out[p.no] = tuple(float(v) for v in np.median(crop[core], axis=0))
    return out


def stroke_colors(video, events, most=12):
    """획들이 다 그려진 화면에서 펜마다 색을 잰다: {펜 번호: 색}. 가는 선은 가장자리가 바탕색과 섞여 흐리므로, 선명한 쪽 1/4의 가운데값을 쓴다."""
    cap, (x, y, w, h), out = open_video(video), RECT, {}
    for n in range(len(view.PENS)):
        mine = [e for e in events if e.get("pen", 0) == n and not e.get("at_entry") and e.get("mask")]
        seen = []
        for e in [mine[int(i)] for i in np.linspace(0, len(mine) - 1, min(most, len(mine)))]:
            frame = frame_at(cap, e["decided"])
            if frame is None: continue
            x0, y0, x1, y1 = e["mask_box"]
            m = cv2.imdecode(np.frombuffer(base64.b64decode(e["mask"]), np.uint8), cv2.IMREAD_GRAYSCALE) > 0
            px = frame[y:y + h, x:x + w][y0:y1, x0:x1][m]
            px = px[(view.in_ranges(cv2.cvtColor(px[None], cv2.COLOR_BGR2HSV), view.PENS[n].strong) > 0)[0]]
            if len(px) >= 20:
                vivid = px.max(axis=1).astype(int) - px.min(axis=1)
                seen.append(np.median(px[np.argsort(vivid)[-(len(px) // 4):]], axis=0))
        if seen: out[n] = tuple(float(v) for v in np.median(seen, axis=0))
    cap.release()
    return out


def measure_pens(video, pages, visits, start, end, events):
    """영상에서 펜마다 필기가 처음 충분히 보이는 화면을 찾아 색을 잰다: {펜 번호: (그 시각, 색)}
    view.json이 있는 차시는 펜이 가늘 수도 있으므로 떼어 낸 획에서 잰다."""
    known, (x, y, w, h) = {}, RECT
    if Path(view.FILE).exists(): return {n: (0.0, color) for n, color in stroke_colors(video, events).items()}
    for t, frame in read_frames(video, start, end):
        pg = page_at(pages, visits, t)
        if pg is None: continue
        known.update({n: (t, color) for n, color in pen_colors(pg, frame[y:y + h, x:x + w], known).items()})
        if len(known) == len(view.PENS): break
    return known


_shared = {}   # 구간을 그리는 프로세스마다 한 번 받아 두는 것 (영상 이름, 페이지, 방문 기록, 펜 색)


def start_worker(shared):
    one_core()
    _shared.update(shared); UNDER[:] = shared["under"]


def draw_part(job):
    """한 구간을 그려 영상 조각 하나로 만든다. 돌려주는 값: (첫 프레임 시각, 프레임 수). 프레임이 없는 구간이면 (None, 0)."""
    start, end, path = job
    g = _shared
    x, y, w, h = RECT
    enc, first_t, count, plain, last = None, None, 0, list(COLORS), None
    frames = read_frames(g["video"], start, end)
    if not g["steady"] and start > 0:
        held = last_before(open_video(g["video"]), start)
        if held is not None: frames = chain([(start, held)], frames)
    for t, frame in frames:
        due = None if g["steady"] else round((t - start) * g["fps"])     # 프레임 간격이 들쭉날쭉한 영상은 시각에 맞춰 앞 프레임을 더 쓰거나 이번 것을 건너뛴다
        if due is not None and due < count: continue
        if enc is None:
            first_t = t
            enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{frame.shape[1]}x{frame.shape[0]}",
                                    "-r", str(g["fps"]), "-i", "-", *g["color"], "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                                    "-threads", "2", path], stdin=subprocess.PIPE)
        pg = page_at(g["pages"], g["visits"], t)
        if pg is not None:                       # 어느 페이지인지 모르는 프레임, 영문 화면이 없는 페이지는 원본 그대로
            for n, (since, color) in g["colors"].items(): COLORS[n] = color if t >= since else plain[n]
            crop = frame[y:y + h, x:x + w]
            frame[y:y + h, x:x + w] = pg.compose(crop, pg.alpha(crop), t, g["delay"])
        while last is not None and count < due: enc.stdin.write(last); count += 1
        enc.stdin.write(frame.data); count += 1
        if due is not None: last = frame.data.tobytes()
    if last is not None:
        while count < round(((g["length"] if end is None else end) - start) * g["fps"]): enc.stdin.write(last); count += 1
    COLORS[:] = plain
    if enc is not None:
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError(f"영상 조각을 만들지 못했습니다: {path}")
    return first_t, count


def draw_all(args, pages, visits, out_path):
    """영상을 PART_SEC초씩 나눠 동시에 그리고 이어 붙인다. 돌려주는 값: (첫 프레임 시각, 프레임 수, 초당 프레임 수)"""
    fps, length, _, _ = video_info(args.video)
    colors = measure_pens(args.video, pages, visits, args.start, args.end, json.load(open(args.events, encoding="utf-8"))["events"])
    parts = Path("work") / f"parts_{out_path.stem}"
    shutil.rmtree(parts, ignore_errors=True)     # 지난 실행이 중간에 멈춰 남은 조각
    parts.mkdir(parents=True)
    jobs = [(a, b, str(parts / f"{n:04d}.mp4")) for n, (a, b) in enumerate(cut_video(args.start, args.end, length, fps, PART_SEC))]
    shared = {"under": list(UNDER), "video": args.video, "fps": fps, "length": length, "steady": steady(args.video), "pages": pages, "visits": visits, "delay": args.delay, "colors": colors, "color": color_args(args.video)}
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
    first_t, count, known = None, 0, {}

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
            for n, color in pen_colors(pg, crop, known).items():   # 펜 색을 영상에서 잰다
                known[n] = COLORS[n] = color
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
                    "-map", "0:v", "-map", "1:a?", *color_args(args.video), "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out_path)], check=True)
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
    habits = PenHabits()
    for e in events:
        if e["page"] in pages: habits.learn(e, pages[e["page"]])
    UNDER[:] = habits.under()
    for n, p in enumerate(view.PENS):
        if habits.covered(n) is not None:
            print(f"  {p.name} 펜: 지나간 글자의 {habits.covered(n):.0%}가 필기에 덮임 → " + ("글자를 필기 위에 보인다" if UNDER[n] else "필기를 글자 위에 그린다"))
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
