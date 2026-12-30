"""
필기 이벤트 표: 영상에서 펜 필기를 획 단위로 떼어, 획마다 언제·어디에·어떤 글자 위에 그려졌는지 기록한다.
(4/4 미팅 2번 "강의 내용에 맞춘 필기 입히기"의 첫 단계. 옮겨 그리기 전에, 무엇을 옮겨야 하는지부터 센다.)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\ink_events.py
    python ..\\..\\scripts\\ink_events.py --start 15 --end 120 --out ink_p2      2페이지 구간만
    python ..\\..\\scripts\\ink_events.py --no-speech                          그때의 발화 없이 추적만 한다. events.csv는 만들지 않는다 (전사, 번역을 기다리지 않을 때)
    python ..\\..\\scripts\\ink_events.py --table-only                         추적은 하지 않고, events.json에 그때의 발화를 붙여 events.csv만 다시 만든다

필요한 것: lecture01.mp4, pages_ko\\ (페이지를 알아보는 기준 화면), work\\lines\\ (글자 줄 위치, detect_lines.py 결과)
    있으면 함께 쓰는 것: prepared_en\\ (영문 화면. 어느 줄이 다시 쓰였는지 확인), subs\\ko.json, subs\\en.json (그 순간의 발화)

결과 (ink\\ 폴더):
    events.csv     획마다 한 줄: 시각, 페이지, 모양, 위치, 아래에 있는 글자, 분류, 지워진 시각, 그때의 발화
    events.json    같은 내용 + 획의 모양(mask: mask_box 크기의 흑백 PNG를 base64로), 윤곽 좌표, 글자 조각 위치 (옮겨 그릴 때 사용)
    clears.csv     필기가 한꺼번에 지워진 시각
    summary.txt    분류별·모양별·페이지별 집계
    check\\         확인용 그림: 지워지기 직전(또는 페이지를 떠나기 직전) 화면에 획 번호와 분류를 표시

분류 (영문 화면에서 그 필기를 옮겨야 하는지):
    한글              한글 단어 위. 영문 화면에서는 단어의 자리가 달라지므로 옮길 대상
    바뀐 줄의 영문·수식  영어로 다시 쓰인 줄 안의 영문·숫자·수식 위. 줄 안에서 자리가 밀릴 수 있어 확인 대상
    안 바뀌는 글자      영문 화면에서도 그대로인 줄(수식, 원래 영어인 줄) 위. 그대로 두면 됨
    빈 곳             글자가 없는 곳(여백의 글씨, 그림). 그대로 두면 됨
    글자와 겹친 글씨·그림  글자 줄보다 훨씬 큰 글씨·그림·화살표가 글자 위를 지나간 것. 글자에 친 표시가 아니므로 그대로 둠 (확인 대상)

실시간 규칙: 매 프레임에서 그 시각까지 들어온 화면만 쓴다. 획은 CLOSE_SEC초 동안 더 자라지 않으면
끝난 것으로 보고 그때 모양·대상·분류를 정한다 (decided_sec = 정한 시각).

영상 전체를 처리할 때는 먼저 프레임마다 몇 페이지인지 알아낸 뒤, 페이지마다 따로 동시에 추적한다.
한 페이지의 필기는 다른 페이지와 상관이 없으므로 앞에서부터 차례로 추적한 것과 결과가 같다.
"""
import argparse
import base64
import csv
import json
import re
import time
from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import view
from frames import WORKERS, cut_video, one_core, read_frames, video_info
from view import RECT, SMALL, area, px   # 영상 안 슬라이드 사각형, 페이지 비교용 축소 크기, 슬라이드 크기에 맞춘 픽셀 값

SAME_PAGE = 0.95              # 기준 화면과의 상관계수가 이 이상이면 같은 페이지 (realtime_sim.py와 같은 값)

K_ON = 2                      # 이만큼 연속으로 펜 색으로 보여야 필기로 인정 (한 프레임짜리 잡음 제외)
K_OFF = 4                     # 이만큼 연속으로 안 보여야 지워진 것으로 인정 (압축 잡음, 펜 커서에 가린 것 제외)
CLOSE_SEC = 0.8               # 획이 이 시간 동안 더 자라지 않으면 끝난 것으로 본다
ATTACH_PX = px(4)                 # 새로 생긴 조각이 그리는 중인 획에서 이 거리 안이면 같은 획
PEN_GAP_SEC, PEN_DIST = 0.3, px(24)   # 펜은 하나다: 방금(0.3초 안) 자란 획의 끝에서 24픽셀 안에 생긴 조각도 같은 획
                              # (필기가 검은 글자를 지나는 곳은 펜 색으로 보이지 않아, 한 번에 그은 선이 끊겨 보인다)
NOISE_PX = area(12)                 # 끝난 획 옆에 생긴 이보다 작은 조각은 가장자리 잡음으로 보고 그 획에 합친다
SPECK_PX, SPECK_DIST = area(12), px(8)   # 획에서 이만큼 떨어진 작은 조각은 압축 잡음으로 보고 뗀다
MIN_STROKE_PX = area(30)            # 이보다 작은 획은 잡음으로 버린다
CLEAR_FRAC, CLEAR_MIN_PX = 0.6, area(150)   # 한 프레임에 필기의 60% 이상이 사라지면 '한꺼번에 지움'
ERASE_RATIO, ERASE_SEC = 0.3, 1.0     # 획의 30% 미만만 남은 채 1초가 지나면 그 획은 지워진 것
ENTRY_SEC = 0.5               # 페이지에 들어온 직후 이 시간 안에 통째로 나타난 필기는 '전에 그려 둔 것'
TALL_LINES = 2.6              # 글씨·그림이 글자 줄 높이의 이 배수보다 크면 글자에 친 표시가 아니라 겹쳐 쓴 것으로 본다
GROUP_GAP, GROUP_DIST = 2.0, px(30)       # 2초 안에 30픽셀 안쪽에 이어 그린 획은 한 묶음 (손글씨 한 덩어리)
SPEECH_BEFORE, SPEECH_AFTER = 3.0, 0.5  # 획 시작 3초 전 ~ 끝 0.5초 뒤의 발화를 함께 적는다
LOST_SEC = 1.5                # 기준 화면에 없는 화면(다른 프로그램, 동영상 등)이 이보다 오래 이어지면 앞 페이지를 떠난 것으로 본다
PART_SEC = 60                 # 몇 페이지인지 알아낼 때 영상을 나누는 길이(초)

HANGUL = re.compile(r"[가-힣]")
KIND_KO = {"ko": "한글", "mixed": "바뀐 줄의 영문·수식", "fixed": "안 바뀌는 글자", "blank": "빈 곳", "over": "글자와 겹친 글씨·그림"}
SHAPE_KO = {"underline": "밑줄", "circle": "둘러싸기", "line": "선", "freeform": "글씨·그림"}
KIND_COLOR = {"ko": (0, 0, 230), "mixed": (0, 140, 255), "fixed": (0, 150, 0), "blank": (130, 130, 130), "over": (200, 0, 160)}  # BGR


def imread_any(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def ink_masks(hsv, pens):
    """진한 펜 색(필기로 인정하는 기준)과 옅은 펜 색(이미 필기인 곳이 유지되는 기준)."""
    return view.mask_of(hsv, pens) > 0, view.mask_of(hsv, pens, "weak") > 0


def prep(bgr):
    return cv2.GaussianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32), (3, 3), 0)


def mmss(t):
    return f"{int(t) // 60:02d}:{t - 60 * (int(t) // 60):04.1f}"


COVER = view.cover_mask(small=True)   # 교수 얼굴 화면 등에 가린 곳은 비교하지 않는다


def own_ink(hsv, pens):
    """슬라이드에 원래 있는 펜 색 부분과, 다른 화면에 가린 부분 (True). 여기서는 필기를 찾지 않는다.
    남색 제목 글자처럼 펜 색의 경계에 걸친 색은 압축 잡음으로 깜빡이며 필기처럼 보이므로 함께 뺀다."""
    own = (cv2.dilate(view.mask_of(hsv, pens), view.box(7)) | cv2.dilate(view.mask_of(hsv, pens, "near"), view.box(3))) > 0
    hidden = view.cover_mask()
    return own if hidden is None else own | (cv2.dilate(hidden.astype(np.uint8), view.box(7)) > 0)


class Page:
    def __init__(self, no, ref, en, lines):
        self.no, self.ref, self.lines = no, ref, lines
        s = cv2.resize(ref, SMALL, interpolation=cv2.INTER_AREA)
        self.gray_small = prep(s)
        self.own_small = cv2.dilate(view.pen_mask(s), np.ones((5, 5), np.uint8))
        self.ground = view.Ground(s)
        self.pens = view.usable_pens(ref)
        self.skip = not self.pens          # 바탕이 펜과 같은 색이라(표지 등) 색으로 필기를 가려낼 수 없거나, 필기가 없는 영상
        hsv = cv2.cvtColor(ref, cv2.COLOR_BGR2HSV)
        strong, weak = ink_masks(hsv, self.pens)
        self.own = own_ink(hsv, self.pens)                                               # 슬라이드에 원래 있는 펜 색 부분
        self.weak = cv2.dilate(weak.astype(np.uint8), view.box(3)) > 0
        # 영문 화면과 다른 부분 = 영어로 다시 쓰인 줄
        self.changed = None
        if en is not None and en.shape == ref.shape:
            d = (cv2.absdiff(ref, en).max(axis=2) > 40).astype(np.uint8)
            self.changed = cv2.dilate(d, view.box(7, 15)) > 0
        gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY); back = float(np.median(gray))
        self.text = gray < 140 if back >= 128 else gray > back + 90                         # 기준 화면의 글자 픽셀
        self.label = np.zeros(ref.shape[:2], np.int32)   # 픽셀마다 어느 획인지 (지워진 획은 0으로 되돌린다)
        self.alive = set()                               # 이 페이지에 남아 있는 획
        self.visits = 0

    def similarity(self, small, small_ink):
        """필기를 뺀 부분으로 기준 화면과의 상관계수를 계산한다."""
        keep = cv2.dilate(self.ground.ink(small_ink, small) & cv2.bitwise_not(self.own_small), np.ones((3, 3), np.uint8)) == 0
        if COVER is not None: keep &= ~COVER
        return view.likeness(prep(small)[keep], self.gray_small[keep])

    def shows(self, small, small_ink):
        """이 화면이 이 페이지인지. 거의 빈 슬라이드에 필기가 가득하면 견줄 것이 적어 상관계수가 낮게 나오므로 (실측 0.90), 필기를 빼면 다른 곳이 거의 없는 것도 같은 페이지로 본다."""
        sim = self.similarity(small, small_ink)
        return sim >= SAME_PAGE or sim >= 0.7 and self.residue(small, small_ink) <= view.NEW_PX // 2

    def residue(self, small, small_ink):
        """필기를 빼고도 기준 화면과 다른 픽셀 수."""
        faint = view.mask_of(cv2.cvtColor(small, cv2.COLOR_BGR2HSV), view.PENS, "weak") if view.PENS else small_ink    # 가는 선은 줄이면 색이 옅어진다
        colored = self.ground.ink(small_ink | faint, small)
        return view.residue(prep(small), self.gray_small, colored & cv2.bitwise_not(self.own_small), colored)


def which_page(pages, cur, crop):
    """이 화면이 몇 페이지인지. 지금 페이지(cur)로 볼 수 있으면 그대로 두고, 아니면 가장 비슷한 페이지. 못 알아보면 None.
    글머리표가 하나씩 나타나는 슬라이드는 나타난 만큼이 저마다 한 페이지라 서로 아주 비슷하다. 그런 페이지끼리는 다른 픽셀 수로 가른다."""
    small = cv2.resize(crop, SMALL, interpolation=cv2.INTER_AREA); small_ink = view.pen_mask(small)
    off = None
    if cur is not None and cur.shows(small, small_ink):
        off = cur.residue(small, small_ink)
        if off <= view.NEW_PX: return cur
    alike = [p for p in pages if p is not cur and p.shows(small, small_ink)]
    if not alike: return None if off is None else cur
    if len(alike) == 1 and off is None: return alike[0]
    best = min(alike, key=lambda p: p.residue(small, small_ink))
    return cur if off is not None and best.residue(small, small_ink) > 0.5 * off else best


def which_pen(hsv, comp, pens):
    """이 조각이 어느 펜으로 그린 것인지 (view.PENS에서의 번호)."""
    if len(pens) == 1: return pens[0].no
    return max(pens, key=lambda p: int(np.count_nonzero(view.in_ranges(hsv, p.strong)[comp]))).no


# ---------- 획 하나를 보고 모양·대상·분류 정하기 ----------

def hole_area(u, k):
    """획이 둘러싼 안쪽 넓이. k픽셀보다 작은 틈은 닫힌 것으로 본다."""
    pad = k + 2
    big = cv2.copyMakeBorder(u, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    big = cv2.morphologyEx(big, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    cv2.floodFill(big, np.zeros((big.shape[0] + 2, big.shape[1] + 2), np.uint8), (0, 0), 2)
    return int((big == 0).sum())


def is_ring(m):
    """가운데가 비고 둘레에만 잉크가 있는 모양인지. 글자를 지나며 끊긴 동그라미도 잡는다."""
    h, w = m.shape
    if w < px(12) or h < px(10) or not 0.35 <= w / h <= 12:
        return False
    ys, xs = np.nonzero(m)
    u, v = (xs - (w - 1) / 2) / (w / 2), (ys - (h - 1) / 2) / (h / 2)
    if (np.hypot(u, v) < 0.45).mean() > 0.06:
        return False
    return len(np.unique(((np.arctan2(v, u) + np.pi) / (2 * np.pi) * 12).astype(int) % 12)) >= 10


def classify_shape(m):
    h, w = m.shape
    u = m.astype(np.uint8)
    if (min(w, h) >= px(10) and max(hole_area(u, view.odd(5)), hole_area(u, view.odd(11))) >= 0.30 * w * h) or is_ring(m):
        return "circle"
    ys, xs = np.nonzero(m)
    if len(xs) >= 3:
        pts = np.column_stack([xs, ys]).astype(np.float64)
        pts -= pts.mean(axis=0)
        _, vecs = np.linalg.eigh(np.cov(pts.T))
        proj = pts @ vecs                                  # 열 1 = 긴 방향, 열 0 = 짧은 방향
        length, thick = np.ptp(proj[:, 1]) + 1, np.ptp(proj[:, 0]) + 1
        # 굵은 펜으로 그은 밑줄은 펜 굵기만큼 두껍다. 보통 펜(3픽셀)보다 굵은 만큼은 빼고 잰다
        around = sum(cv2.arcLength(c, True) for c in cv2.findContours(cv2.copyMakeBorder(u, 1, 1, 1, 1, cv2.BORDER_CONSTANT), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)[0])
        pen = 2 * len(xs) / max(1.0, around)
        if length >= px(12) and pen > px(3) and length >= 3 * pen: thick -= pen - px(3)
        if length >= px(12) and thick <= min(max(px(6), 0.2 * length), px(22)):
            dx, dy = abs(vecs[0, 1]), abs(vecs[1, 1])
            return "underline" if dy <= 0.27 * dx else "line"   # 가로에서 15도 안쪽이면 밑줄
    return "freeform"


def find_targets(shape, bbox, cy, m, lines):
    """획이 가리키는 글자: ([(줄 번호, [[x0, x1, 글자], ...]), ...], 글자 줄보다 훨씬 큰 글씨·그림인지)"""
    x0, y0, x1, y1 = bbox

    def tokens_of(cand, lo=None, hi=None):
        picked = []
        for i in cand:
            a0, a1 = (x0, x1) if lo is None else (lo[i], hi[i])
            toks = []
            on_text = sum(max(0, min(a1, b) - max(a0, a)) for a, b, _ in lines[i]["toks"])     # 글자 하나에 친 작은 동그라미는 옆의 빈칸까지 감싼다. 글자 위를 지난 폭만으로 잰다
            for a, b, txt in lines[i]["toks"]:
                ov = min(a1, b) - max(a0, a)
                if ov > 0 and (ov >= 0.5 * (b - a) or ov >= 0.6 * (a1 - a0) or ov >= 0.6 * on_text and ov >= 0.35 * (a1 - a0)):
                    toks.append([a, b, txt])
            if toks:
                picked.append((i, toks))
        return picked

    def line_above():
        best, bd = None, 1e9
        for i, l in enumerate(lines):
            lh = l["y1"] - l["y0"]
            if min(x1, l["x1"]) - max(x0, l["x0"]) <= 0:
                continue
            # 밑줄은 글자 줄의 아래쪽 ~ 줄 아래 0.9줄 높이 사이에 그려진다 (글자 가운데를 지나는 줄도 포함)
            if l["y0"] + 0.35 * lh <= cy <= l["y1"] + 0.9 * lh and abs(cy - l["y1"]) < bd:
                best, bd = i, abs(cy - l["y1"])
        return tokens_of([] if best is None else [best])

    if shape == "underline":
        return line_above(), False
    if shape == "circle":
        # 줄의 가운데가 동그라미 안쪽(가장자리 20% 제외)을 지나야 그 줄을 둘러싼 것으로 본다
        mx, my, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, 0.8 * (x1 - x0) / 2, 0.8 * (y1 - y0) / 2
        lo, hi = {}, {}
        for i, l in enumerate(lines):
            d = ((l["y0"] + l["y1"]) / 2 - my) / ry
            if abs(d) < 1:
                half = rx * (1 - d * d) ** 0.5
                lo[i], hi[i] = mx - half, mx + half
        picked = tokens_of(list(lo), lo, hi)
        return (picked or (line_above() if y1 - y0 <= px(14) else [])), False
    picked = tokens_of([i for i, l in enumerate(lines)
                        if min(y1, l["y1"]) - max(y0, l["y0"]) >= 0.4 * (l["y1"] - l["y0"]) and min(x1, l["x1"]) - max(x0, l["x0"]) > 0])
    if not picked:
        return (line_above() if y1 - y0 <= px(14) else []), False   # 줄 바로 아래의 납작한 표시는 밑줄처럼 그 줄을 가리킨다
    # 글자 줄 옆 여백에 쓴 글씨가 줄에 살짝 걸친 경우는 글자 위로 보지 않는다
    on = np.zeros(m.shape, bool)
    for i, _ in picked:
        l = lines[i]
        on[max(0, l["y0"] - px(3) - y0):max(0, l["y1"] + px(3) - y0), max(0, l["x0"] - px(3) - x0):max(0, l["x1"] + px(3) - x0)] = True
    if (m & on).sum() < 0.15 * m.sum():
        return [], False
    lh = float(np.median([lines[i]["y1"] - lines[i]["y0"] for i, _ in picked]))
    return picked, (y1 - y0) > TALL_LINES * lh


def analyze(st, page):
    x0, y0, x1, y1 = st["bbox"]
    m = page.label[y0:y1, x0:x1] == st["id"]
    ys, _ = np.nonzero(m)
    cy = y0 + float(ys.mean())
    shape = classify_shape(m)
    picked, tall = find_targets(shape, st["bbox"], cy, m, page.lines)
    # 판단 근거로 볼 영역: 가리키는 글자 조각. 글자 줄을 못 찾았으면 동그라미 안쪽 / 밑줄 바로 위
    region = np.zeros(page.label.shape, bool)
    if picked:
        for i, toks in picked:
            l = page.lines[i]
            region[l["y0"]:l["y1"], max(0, min(t[0] for t in toks)):max(t[1] for t in toks)] = True
    elif shape == "circle":
        el = np.zeros(page.label.shape, np.uint8)
        cv2.ellipse(el, ((x0 + x1) // 2, (y0 + y1) // 2), (max(1, int(0.35 * (x1 - x0))), max(1, int(0.35 * (y1 - y0)))), 0, 0, 360, 1, -1)
        region = el > 0
    elif shape == "underline":
        region[max(0, int(cy) - px(18)):max(0, int(cy) - px(2)), x0:x1] = True
    changed = float(page.changed[region].mean()) if page.changed is not None and region.any() else None
    has_ko = any(HANGUL.search(t[2]) for _, toks in picked for t in toks)
    found_by_pixels = False
    if tall:
        kind = "over"
    elif picked:
        moved = changed >= 0.3 if changed is not None else any(page.lines[i]["ko"] for i, _ in picked)
        kind = ("ko" if has_ko else "mixed") if moved else "fixed"
    elif region.any() and int(page.text[region].sum()) >= max(area(10), 0.04 * int(region.sum())):
        # 글자 인식이 놓친 줄: 기준 화면에 글자 픽셀이 있으면 글자 위로 보고, 영문 화면에서 바뀌었는지로 나눈다
        kind, found_by_pixels = ("ko" if changed is not None and changed >= 0.3 else "fixed"), True
    else:
        kind = "blank"
    cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    st.update(shape=shape, kind=kind, en_changed=None if changed is None else round(changed, 2), found_by_pixels=found_by_pixels,
              mask=base64.b64encode(cv2.imencode(".png", m.astype(np.uint8) * 255)[1].tobytes()).decode("ascii"), mask_box=[x0, y0, x1, y1],
              ocr_ko_unchanged=bool(picked and has_ko and kind == "fixed"),
              targets=[{"line": i, "y0": page.lines[i]["y0"], "y1": page.lines[i]["y1"], "toks": toks} for i, toks in picked],
              contours=[(cv2.approxPolyDP(c, 1.0, True).reshape(-1, 2) + [x0, y0]).tolist() for c in cs if len(c) >= 3])


# ---------- 확인용 그림 ----------

def draw_check(crop, page, sts, title, final_id):
    Z = 2
    img = cv2.resize(crop, None, fx=Z, fy=Z, interpolation=cv2.INTER_CUBIC)
    for st in sts:
        col = KIND_COLOR[st["kind"]]
        x0, y0, x1, y1 = st["bbox"]
        cv2.rectangle(img, (x0 * Z - 2, y0 * Z - 2), (x1 * Z + 1, y1 * Z + 1), col, 1)
        for tg in st["targets"]:       # 가리키는 글자 조각에 색 띠
            a, b = min(t[0] for t in tg["toks"]), max(t[1] for t in tg["toks"])
            cv2.line(img, (a * Z, tg["y0"] * Z - 3), (b * Z, tg["y0"] * Z - 3), col, 2)
        tag = str(final_id[st["id"]])
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        tx, ty = x0 * Z - 2, max(th + 4, y0 * Z - 4)
        cv2.rectangle(img, (tx, ty - th - 3), (tx + tw + 4, ty + 2), col, -1)
        cv2.putText(img, tag, (tx + 2, ty - 1), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    bar = np.full((34, img.shape[1], 3), 255, np.uint8)
    cv2.putText(bar, title, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
    x = 470
    for key, name in (("ko", "Korean text (move)"), ("mixed", "EN/formula in rewritten line"), ("fixed", "unchanged text"), ("blank", "blank area"), ("over", "big drawing over text")):
        cv2.rectangle(bar, (x, 9), (x + 16, 25), KIND_COLOR[key], -1)
        cv2.putText(bar, name, (x + 22, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        x += 40 + 9 * len(name)
    return np.vstack([bar, img])


class Tracker:
    """영상을 한 프레임씩 받아 필기를 획 단위로 추적한다. 매 프레임에서 그 시각까지 들어온 화면만 쓴다.
    feed()를 부르면 그 프레임에서 대상이 정해진 획은 closed에, 지워진 획은 erased에 쌓인다 (읽는 쪽이 읽고 비운다)."""

    def __init__(self, pages, fps):
        self.pages, self.fps = pages, fps
        self.w, self.h = RECT[2], RECT[3]
        self.on_lag = (K_ON - 1) / fps          # 필기로 인정하기까지 늦어지는 시간만큼 시각을 앞당겨 적는다
        self.kernel_a = np.ones((2 * ATTACH_PX + 1, 2 * ATTACH_PX + 1), np.uint8)
        self.strokes, self.next_id = {}, 1      # 획 번호 → 기록
        self.low_since = {}                     # 거의 안 보이게 된 획 → 그렇게 된 시각
        self.clears, self.snaps, self.visits = [], [], []   # 한꺼번에 지움, 확인용 화면, 페이지 방문 기록
        self.cur, self.lost_t = None, None      # 지금 페이지, 화면을 못 알아보기 시작한 시각
        self.S = self.off_cnt = self.prev_strong = None     # 지금 필기인 픽셀, 안 보인 프레임 수, 앞 프레임의 진한 펜 색
        self.entered_t, self.ring, self.snapped = 0.0, deque(maxlen=K_OFF + 2), set()
        self.frame_ms, self.skipped, self.unknown = [], Counter(), 0
        self.closed, self.erased = [], []
        self.moved, self.cover = deque(maxlen=K_OFF + 2), view.cover_mask()     # 최근 프레임마다 화면이 바뀐 범위, 필기를 보지 않는 곳 (교수 얼굴 화면)

    def changed(self, before, crop):
        """앞 프레임과 다른 픽셀이 있는 범위 (y0, y1, x0, x1). 같으면 None."""
        d = cv2.absdiff(before, crop)
        if self.cover is not None: d[self.cover] = 0
        ys = np.flatnonzero(cv2.reduce(d.reshape(self.h, -1), 1, cv2.REDUCE_MAX))
        if not len(ys): return None
        xs = np.flatnonzero(cv2.reduce(d.reshape(self.h, -1)[ys[0]:ys[-1] + 1], 0, cv2.REDUCE_MAX).reshape(-1, 3).max(axis=1))
        return int(ys[0]), int(ys[-1]) + 1, int(xs[0]), int(xs[-1]) + 1

    def trim(self, st):
        """그리는 동안 획에 붙었다가 사라진 자국을 뗀다. 펜 색과 같은 색의 커서(형광펜의 작은 막대)가 지나간 자리다. 돌려주는 값: 남은 필기가 있는지."""
        if st["active"] < 0.25 * st["px"]: return False
        page, (x0, y0, x1, y1) = st["_page"], st["bbox"]
        lab = page.label[y0:y1, x0:x1]; mine = lab == st["id"]
        left = (mine & ~self.S[y0:y1, x0:x1]).astype(np.uint8)
        core = cv2.morphologyEx(left, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))       # 가장자리가 깜빡이는 것은 그대로 둔다
        drop = (left & cv2.dilate(core, np.ones((3, 3), np.uint8))) > 0
        # 획에서 떨어져 있는 티끌도 뗀다. 몇 픽셀만 있어도 획의 범위가 옆 줄까지 넓어져 엉뚱한 글자를 가리키게 된다
        n, cc, stats, _ = cv2.connectedComponentsWithStats((mine & ~drop).astype(np.uint8), 8)
        small = np.flatnonzero(stats[:, 4] < SPECK_PX); small = small[small > 0]
        if 0 < len(small) < n - 1:
            speck = np.isin(cc, small)
            drop |= speck & (cv2.dilate(((cc > 0) & ~speck).astype(np.uint8), np.ones((2 * SPECK_DIST + 1,) * 2, np.uint8)) == 0)
        if not drop.any(): return True
        st["active"] -= int((drop & (left == 0)).sum())
        lab[drop] = 0; st["px"] -= int(drop.sum()); ys, xs = np.nonzero(mine & ~drop)
        if len(xs): st["bbox"] = [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]
        return len(xs) > 0

    def close(self, st, t, how=None):
        st["open"], st["decided"] = False, t
        page = st["_page"]
        shown = how == "clear" or self.trim(st)
        if st["px"] < MIN_STROKE_PX or not shown:
            st["noise"] = True
            self.forget(st)
        else:
            analyze(st, page)
            self.closed.append(st)

    def forget(self, st):
        page = st["_page"]
        x0, y0, x1, y1 = st["bbox"]
        sub = page.label[y0:y1, x0:x1]
        sub[sub == st["id"]] = 0
        page.alive.discard(st["id"]); self.low_since.pop(st["id"], None)

    def erase(self, st, t, how):
        if st["open"]:
            self.close(st, t, how)
        if not st.get("noise"):
            st["erased"], st["erase_kind"] = t, how
            self.forget(st)
            self.erased.append(st)

    def snapshot(self, page, crop, t, why):
        ids = [i for i in page.alive if not self.strokes[i]["open"]]
        if crop is not None and any(i not in self.snapped for i in ids):
            self.snapped.update(ids)
            self.snaps.append({"page": page.no, "t": t, "why": why, "ids": sorted(ids), "png": cv2.imencode(".png", crop)[1]})

    def leave(self, t):
        cur, strokes, ring = self.cur, self.strokes, self.ring
        for i in list(cur.alive):
            if strokes[i]["open"]:
                self.close(strokes[i], t)
        self.snapshot(cur, ring[-1][1] if ring else None, ring[-1][0] if ring else t, "leave")
        self.visits[-1]["end"] = t

    def finish(self, t_end):
        """영상이 끝났을 때: 그리는 중이던 획을 확정하고 마지막 방문을 닫는다."""
        if self.cur is not None:
            self.leave(t_end)

    def feed(self, t, crop, page=None):
        """프레임 하나(슬라이드 부분)를 처리한다. 돌려주는 값: 알아본 페이지, 못 알아봤으면 None.
        몇 페이지인지 이미 알면 page로 준다."""
        tic = time.perf_counter()
        strokes, low_since, ring, fps = self.strokes, self.low_since, self.ring, self.fps
        w, h, on_lag = self.w, self.h, self.on_lag

        # 1) 지금 화면이 몇 페이지인지
        cur = self.cur
        page = page or which_page(self.pages, cur, crop)
        if page is None:               # 전환 중이거나 기준 화면에 없는 화면
            self.unknown += 1
            self.lost_t = t if self.lost_t is None else self.lost_t
            if cur is not None and t - self.lost_t >= LOST_SEC:      # 다른 화면으로 넘어간 채 돌아오지 않았다
                self.leave(self.lost_t); self.cur = None
            return None
        self.lost_t = None
        if page is not cur:
            if cur is not None:
                self.leave(t)
            cur = self.cur = page; cur.visits += 1; self.entered_t = t
            self.visits.append({"page": cur.no, "start": t, "end": None})
            self.S = np.zeros((h, w), bool); self.off_cnt = np.zeros((h, w), np.uint8); self.prev_strong = None; ring.clear(); self.moved.clear()
            for i in cur.alive:        # 전에 그려 둔 획은 다시 보이는지 확인한다
                strokes[i]["active"] = 0; low_since[i] = t
        if cur.skip:
            self.skipped[cur.no] += 1
            return cur
        entered_t, S = self.entered_t, self.S

        # 2) 필기인 픽셀 갱신. 요 몇 프레임 동안 화면이 바뀐 범위만 다시 계산한다 (그 밖은 다시 계산해도 같은 값이다)
        first = self.prev_strong is None
        self.moved.append((0, h, 0, w) if first else self.changed(ring[-1][1], crop))
        boxes = [b for b in self.moved if b]
        S_new, added, removed, n_removed = S, None, None, 0
        if boxes:
            y0, y1, x0, x1 = min(b[0] for b in boxes), max(b[1] for b in boxes), min(b[2] for b in boxes), max(b[3] for b in boxes)
            at = slice(y0, y1), slice(x0, x1)
            strong, weak = ink_masks(cv2.cvtColor(crop[at], cv2.COLOR_BGR2HSV), cur.pens)
            strong &= ~cur.own[at]
            if first:
                self.prev_strong = strong; ring.append((t, crop.copy()))
                return cur
            on2 = strong & self.prev_strong[at]
            self.prev_strong[at] = strong
            off_cnt = np.where(strong | (weak & ~cur.weak[at]), 0, np.minimum(self.off_cnt[at], 250) + 1).astype(np.uint8)
            self.off_cnt[at] = off_cnt
            now = (S[at] | on2) & (off_cnt < K_OFF)
            if (now != S[at]).any():
                S_new = S.copy(); S_new[at] = now
                added, removed = S_new & ~S, S & ~S_new
                n_removed = int(np.count_nonzero(removed))

        # 3) 사라진 픽셀: 획마다 남은 양을 줄이고, 한꺼번에 많이 사라졌으면 '지움'으로 기록
        if n_removed:
            lab = cur.label[removed]; lab = lab[lab > 0]
            ids, cnt = np.unique(lab, return_counts=True)
            for i, c in zip(ids.tolist(), cnt.tolist()):
                st = strokes[i]; st["active"] -= c
                if st["active"] < ERASE_RATIO * st["px"]:
                    low_since.setdefault(i, t)
            n_before = int(np.count_nonzero(S))
            if n_before >= CLEAR_MIN_PX and n_removed >= CLEAR_FRAC * n_before:
                t_clear = t - K_OFF / fps
                self.snapshot(cur, ring[0][1] if ring else None, ring[0][0] if ring else t, "clear")
                gone = [i for i in list(cur.alive) if strokes[i]["active"] < ERASE_RATIO * strokes[i]["px"]]
                for i in gone:
                    self.erase(strokes[i], t_clear, "clear")
                self.clears.append({"t": t_clear, "page": cur.no, "strokes": sum(1 for i in gone if not strokes[i].get("noise")), "px": n_removed})

        # 4) 새로 생긴 픽셀: 다시 보이게 된 획이면 되살리고, 아니면 그리는 중인 획에 붙이거나 새 획으로 만든다
        if added is not None and added.any():
            lab = cur.label[added]; lab = lab[lab > 0]
            ids, cnt = np.unique(lab, return_counts=True)
            for i, c in zip(ids.tolist(), cnt.tolist()):
                st = strokes[i]; st["active"] += c
                if st["active"] >= ERASE_RATIO * st["px"]:
                    low_since.pop(i, None)
            fresh = added & (cur.label == 0)
            if fresh.any():
                n, cc, stats, _ = cv2.connectedComponentsWithStats(fresh.astype(np.uint8), 8)
                at_entry = t - entered_t <= ENTRY_SEC
                pending = []
                for k in range(1, n):
                    bx, by, bw, bh, area = (int(v) for v in stats[k])
                    x0, y0 = max(0, bx - ATTACH_PX), max(0, by - ATTACH_PX)
                    x1, y1 = min(w, bx + bw + ATTACH_PX), min(h, by + bh + ATTACH_PX)
                    comp = cc[y0:y1, x0:x1] == k
                    pending.append({"box": [bx, by, bx + bw, by + bh], "area": area, "win": (slice(y0, y1), slice(x0, x1)), "comp": comp,
                                    "pen": which_pen(cv2.cvtColor(crop[y0:y1, x0:x1], cv2.COLOR_BGR2HSV), comp, cur.pens),
                                    "near": cv2.dilate(comp.astype(np.uint8), self.kernel_a) > 0})

                def owner(c):
                    """이 조각이 붙을 획: (획, 자란 것으로 볼지). 없으면 None."""
                    lab = cur.label[c["win"]][c["near"] & S_new[c["win"]]]; lab = lab[lab > 0]
                    order = []
                    if lab.size:
                        ids, cnt = np.unique(lab, return_counts=True)
                        order = [int(ids[j]) for j in np.argsort(-cnt) if strokes[int(ids[j])]["pen"] == c["pen"] or c["area"] < NOISE_PX]
                        opened = [i for i in order if strokes[i]["open"]]
                        if opened: return strokes[opened[0]], True
                    best, bd = None, PEN_DIST + 1
                    for i in cur.alive:               # 펜 끝 가까이에 생긴 조각
                        st = strokes[i]
                        if st["open"] and st["pen"] == c["pen"] and t - on_lag - st["t1"] <= PEN_GAP_SEC:
                            a = c["box"]
                            for b in st["tip"] + st["tip_prev"]:
                                d = max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3], 0)
                                if d < bd: best, bd = st, d
                    if best is not None: return best, True
                    if order and c["area"] < NOISE_PX: return strokes[order[0]], False
                    return None

                def put(c, st, grow):
                    box = c["box"]
                    cur.label[c["win"]][c["comp"]] = st["id"]
                    st["px"] += c["area"]; st["active"] += c["area"]
                    b = st["bbox"]; st["bbox"] = [min(b[0], box[0]), min(b[1], box[1]), max(b[2], box[2]), max(b[3], box[3])]
                    if grow:
                        if st["tip_t"] != t:
                            if st["tip"]: st["tip_prev"] = st["tip"]
                            st["tip"], st["tip_t"] = [], t; st["frames"] += 1
                        st["tip"].append(box); st["t1"] = t - on_lag
                        st["new_px"] = st.get("new_px", 0) + c["area"]
                        if st["new_px"] >= NOISE_PX: st["t_drawn"], st["new_px"] = t - on_lag, 0      # 몇 픽셀 깜빡인 것은 그린 것으로 치지 않는다

                while pending:
                    moved = True
                    while moved:
                        moved = False
                        for c in pending[:]:
                            got = owner(c)
                            if got is not None:
                                put(c, *got); pending.remove(c); moved = True
                    if pending:                       # 어디에도 붙지 않는 조각 중 가장 큰 것부터 새 획으로
                        c = max(pending, key=lambda q: q["area"]); pending.remove(c)
                        st = {"id": self.next_id, "page": cur.no, "_page": cur, "t0": t - on_lag, "t1": t - on_lag, "px": 0, "active": 0,
                              "open": True, "decided": None, "bbox": list(c["box"]), "erased": None, "erase_kind": "",
                              "at_entry": at_entry, "pen": c["pen"], "frames": 0, "tip": [], "tip_prev": [], "tip_t": None}
                        strokes[self.next_id] = st; cur.alive.add(self.next_id); self.next_id += 1
                        put(c, st, True)
        self.S = S_new

        # 5) 다 그린 획 확정, 가려진 채 오래 안 보이는 획은 지워진 것으로 처리
        for i in list(cur.alive):
            st = strokes[i]
            if st["open"] and t - on_lag - st.get("t_drawn", st["t0"]) >= CLOSE_SEC:
                self.close(st, t)
        for i, since in list(low_since.items()):
            st = strokes[i]
            if st["_page"] is cur and t - since >= ERASE_SEC:
                self.erase(st, max(since, st["t1"]) if since > entered_t else entered_t, "erase" if since > entered_t else "gone")
        ring.append((t, crop.copy()))
        self.frame_ms.append((time.perf_counter() - tic) * 1000)
        return cur


# ---------- 획마다 한 줄인 표 (events.csv) ----------

class Speech:
    """전사와 번역에서 어느 순간의 말을 찾는다. 파일이 없으면 빈칸."""

    def __init__(self, subs_ko, subs_en):
        self.words, self.units = [], []
        if subs_ko and Path(subs_ko).exists():
            self.words = [(w["start"], w["end"], w["word"].strip()) for s in json.load(open(subs_ko, encoding="utf-8"))["segments"] for w in s.get("words", [])]
        if subs_en and Path(subs_en).exists():
            self.units = json.load(open(subs_en, encoding="utf-8"))["units"]

    def around(self, t0, t1):
        """t0부터 t1까지 그린 획 둘레의 말: (한국어, 영어)"""
        return (" ".join(wd for a, b, wd in self.words if b > t0 - SPEECH_BEFORE and a < t1 + SPEECH_AFTER),
                " ".join(u["en"] for u in self.units if u["end"] > t0 - 1.0 and u["start"] < t1 + SPEECH_AFTER and u.get("en")))


def table_row(s):
    """획 하나를 표의 한 줄로."""
    return {"id": s["id"], "group": s["group"], "page": s["page"], "start": mmss(s["t0"]), "end": mmss(s["t1"]),
            "start_sec": f"{s['t0']:.2f}", "end_sec": f"{s['t1']:.2f}", "decided_sec": f"{s['decided']:.2f}",
            "shape": SHAPE_KO[s["shape"]], "kind": KIND_KO[s["kind"]],
            "x0": s["bbox"][0], "y0": s["bbox"][1], "x1": s["bbox"][2], "y1": s["bbox"][3], "px": s["px"],
            "target_text": s["target_text"], "line_text": s["line_text"],
            "en_changed": "" if s["en_changed"] is None else s["en_changed"],
            "erased_sec": "" if s["erased"] is None else f"{s['erased']:.2f}", "erase_kind": s["erase_kind"],
            "note": s["note"], "speech_ko": s["speech_ko"], "speech_en": s["speech_en"]}


def write_table(rows, path):
    cols = ["id", "group", "page", "start", "end", "start_sec", "end_sec", "decided_sec", "shape", "kind", "x0", "y0", "x1", "y1", "px",
            "target_text", "line_text", "en_changed", "erased_sec", "erase_kind", "note", "speech_ko", "speech_en"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=cols); wr.writeheader(); wr.writerows(rows)


def table_only(out, subs_ko, subs_en):
    """events.json의 획마다 그때의 말을 붙여 events.csv를 만든다. 추적은 다시 하지 않는다."""
    speech, rows = Speech(subs_ko, subs_en), []
    for e in json.load(open(out / "events.json", encoding="utf-8"))["events"]:
        ko, en = speech.around(e["t0"], e["t1"])
        rows.append(table_row(dict(e, speech_ko=ko, speech_en=en)))
    write_table(rows, out / "events.csv")
    print(f"획 {len(rows)}개에 그때의 말을 붙임 → {out / 'events.csv'}")


# ---------- 페이지마다 나눠 동시에 추적하기 ----------

_shared = {}   # 나눠 맡은 프로세스마다 한 번 받아 두는 것 (영상 이름, 페이지, 초당 프레임 수)


def start_worker(shared):
    one_core()
    _shared.update(shared)


def find_pages(job):
    """한 구간의 프레임마다 몇 페이지인지 알아낸다. before는 바로 앞 구간에서 마지막으로 알아본 페이지 (모르면 None).
    돌려주는 값: ([(시각, 페이지 번호 또는 None), ...], 처음 알아본 프레임이 그 페이지로도 보일 수 있는 페이지들)"""
    start, end, before = job
    x, y, w, h = RECT
    pages = _shared["pages"]
    cur = next((p for p in pages if p.no == before), None)
    seen, alike = [], None
    for t, frame in read_frames(_shared["video"], start, end):
        crop = frame[y:y + h, x:x + w]
        page = which_page(pages, cur, crop)
        if page is not None:
            cur = page
            if alike is None:
                small = cv2.resize(crop, SMALL, interpolation=cv2.INTER_AREA); small_ink = view.pen_mask(small)
                alike = [p.no for p in pages if p.shows(small, small_ink)]
        seen.append((t, None if page is None else page.no))
    return seen, alike or []


def track_page(job):
    """한 페이지의 필기를 추적한다. visits: [(들어온 시각, 다음 페이지로 넘어간 시각, 끝난 시각, 못 알아본 프레임의 시각들), ...]
    돌려주는 값: (획 목록, 방문마다 (확인용 화면들, 지움들, 방문 기록), 프레임마다 걸린 시간)"""
    no, visits = job
    x, y, w, h = RECT
    page = next(p for p in _shared["pages"] if p.no == no)
    tr = Tracker([page], _shared["fps"])
    per_visit = []
    for start, end, left, lost in visits:
        a, b = len(tr.snaps), len(tr.clears)
        for t, frame in read_frames(_shared["video"], start, end):
            if t not in lost:
                tr.feed(t, frame[y:y + h, x:x + w], page)
        tr.leave(left)
        tr.cur = None                    # 다음 방문의 첫 프레임에서 이 페이지에 다시 들어온 것으로 본다
        per_visit.append((tr.snaps[a:], tr.clears[b:], tr.visits[-1]))
    for st in tr.strokes.values():
        del st["_page"]                  # 화면 그림까지 돌려보내지 않는다
    return list(tr.strokes.values()), per_visit, tr.frame_ms


def track_all(video, pages, start, end, workers):
    """영상 전체를 추적한다. 앞에서부터 Tracker.feed()로 한 프레임씩 처리한 것과 같은 결과를 담은 Tracker를 돌려준다.
    돌려주는 값: (Tracker, 첫 프레임 시각, 프레임 수, 끝 시각)"""
    fps, length, _, _ = video_info(video)
    tr = Tracker(pages, fps)
    with ProcessPoolExecutor(workers, initializer=start_worker, initargs=({"video": video, "pages": pages, "fps": fps},)) as pool:
        # 1) 프레임마다 몇 페이지인지. 구간마다 따로 알아내므로, 앞 구간의 마지막 페이지로도 볼 수 있는 화면에서 시작한 구간은 그 페이지에서 이어서 다시 본다
        parts = cut_video(start, end, length, fps, PART_SEC)
        seen, cur = [], None
        for (a, b), (part, alike) in zip(parts, pool.map(find_pages, [(a, b, None) for a, b in parts])):
            first = next((no for _, no in part if no is not None), None)
            if cur is not None and first != cur and cur in alike:
                part, _ = pool.submit(find_pages, (a, b, cur)).result()
            seen += part
            cur = next((no for _, no in reversed(part) if no is not None), cur)
        if not seen:
            return tr, None, 0, start
        first_t, count = seen[0][0], len(seen)
        t_end = first_t + count / fps
        # 2) 같은 페이지가 이어지는 동안을 한 번의 방문으로 묶는다 (못 알아본 프레임이 LOST_SEC초를 넘게 이어지지 않으면 방문을 끊지 않는다)
        visits, since = [], None
        for t, no in seen:
            if no is None:
                tr.unknown += 1
                since = t if since is None else since
                if visits:
                    visits[-1]["lost"].add(t)
                    if t - since >= LOST_SEC: visits[-1].setdefault("end", since)
                continue
            since = None
            if not visits or visits[-1]["page"] != no or "end" in visits[-1]:
                visits.append({"page": no, "start": t, "frames": 0, "lost": set()})
            visits[-1]["frames"] += 1
        for n, v in enumerate(visits):
            v["order"] = n
            v.setdefault("end", visits[n + 1]["start"] if n + 1 < len(visits) else None)
        print(f"  화면 {count}장에서 페이지 방문 {len(visits)}번을 찾음", flush=True)
        # 3) 페이지마다 동시에 추적한다. 오래 떠 있던 페이지부터 맡긴다
        found, jobs = {}, {}
        for p in pages:
            mine = [v for v in visits if v["page"] == p.no]
            if p.skip:
                for v in mine:
                    tr.skipped[p.no] += v["frames"]
                    found[v["order"]] = ([], [], {"page": p.no, "start": v["start"], "end": v["end"] or t_end})
            elif mine:
                jobs[p.no] = mine
        order = sorted(jobs, key=lambda no: -sum(v["frames"] for v in jobs[no]))
        todo = [(no, [(v["start"], v["end"] or end, v["end"] or t_end, v["lost"]) for v in jobs[no]]) for no in order]
        strokes = []
        for no, (sts, per_visit, frame_ms) in zip(order, pool.map(track_page, todo)):
            print(f"  {no}페이지: 획 {sum(1 for s in sts if not s.get('noise'))}개", flush=True)
            strokes += [(no, s) for s in sts]
            tr.frame_ms += frame_ms
            for v, got in zip(jobs[no], per_visit):
                found[v["order"]] = got
    # 4) 획 번호를 그려진 순서대로 다시 매겨 하나로 합친다
    by_no, new_id = {p.no: p for p in pages}, {}
    for n, (no, s) in enumerate(sorted(strokes, key=lambda q: (q[1]["t0"], q[1]["id"])), 1):
        new_id[no, s["id"]] = n
        s.update(id=n, _page=by_no[no])
        tr.strokes[n] = s
    for n in range(len(visits)):
        snaps, clears, visit = found[n]
        tr.snaps += [dict(sn, ids=[new_id[sn["page"], i] for i in sn["ids"]]) for sn in snaps]
        tr.clears += clears
        tr.visits.append(visit)
    return tr, first_t, count, t_end


def save_results(tr, pages, speech, video, first_t, count, t_end, out, table=True):
    """추적을 마친 Tracker의 획을 정리해 out 폴더에 저장한다. table=False면 events.csv는 만들지 않는다 (발화를 나중에 --table-only로 붙일 때)."""
    fps = tr.fps
    strokes, clears, snaps, visits = tr.strokes, tr.clears, tr.snaps, tr.visits
    frame_ms, skipped, unknown = tr.frame_ms, tr.skipped, tr.unknown

    # ---------- 정리: 번호 다시 매기기, 묶음, 발화 ----------
    kept = sorted((s for s in strokes.values() if not s.get("noise") and "shape" in s), key=lambda s: (s["t0"], s["id"]))
    final_id = {s["id"]: n + 1 for n, s in enumerate(kept)}
    group, prev = 0, None
    for s in kept:
        if prev is not None and s["page"] == prev["page"] and s["t0"] - prev["t1"] <= GROUP_GAP:
            a, b = s["bbox"], prev["bbox"]
            gap = max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3], 0)
        else:
            gap = 1e9
        if gap > GROUP_DIST: group += 1
        s["group"] = group; prev = s
        s["speech_ko"], s["speech_en"] = speech.around(s["t0"], s["t1"])
        s["target_text"] = " / ".join(" ".join(t[2] for t in tg["toks"]) for tg in s["targets"])
        s["line_text"] = " / ".join(s["_page"].lines[tg["line"]]["text"] for tg in s["targets"])

    (out / "check").mkdir(parents=True, exist_ok=True)
    for old in (out / "check").glob("*.jpg"):
        old.unlink()
    rows = []
    for s in kept:
        note = []
        if s["at_entry"]: note.append("페이지에 들어올 때 이미 있던 필기")
        if s["frames"] <= 1 and not s["at_entry"]: note.append("한 프레임에 통째로 나타남")
        if s["ocr_ko_unchanged"]: note.append("글자 인식은 한글인데 영문 화면에서 안 바뀐 줄")
        if s["found_by_pixels"]: note.append("글자 줄을 찾지 못해 화면의 글자 픽셀로 판단")
        rows.append(table_row(dict(s, id=final_id[s["id"]], note="; ".join(note))))
    if table:
        write_table(rows, out / "events.csv")
    with open(out / "clears.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=["time", "sec", "page", "strokes", "px"]); wr.writeheader()
        for c in clears:
            wr.writerow({"time": mmss(c["t"]), "sec": f"{c['t']:.2f}", "page": c["page"], "strokes": c["strokes"], "px": c["px"]})
    params = {k: v for k, v in globals().items() if k.isupper() and isinstance(v, (int, float, tuple)) and k not in ("WORKERS", "PART_SEC")}
    json.dump({"video": video, "start": first_t, "end": t_end, "fps": fps, "rect": RECT, "params": params, "visits": visits,
               "events": [{"id": r["id"], "group": s["group"], "page": s["page"], "t0": round(s["t0"], 3), "t1": round(s["t1"], 3),
                           "decided": round(s["decided"], 3), "erased": None if s["erased"] is None else round(s["erased"], 3),
                           "erase_kind": s["erase_kind"], "shape": s["shape"], "kind": s["kind"], "bbox": s["bbox"], "px": s["px"],
                           "at_entry": s["at_entry"], "pen": s["pen"], "frames": s["frames"], "en_changed": s["en_changed"], "note": r["note"],
                           "target_text": s["target_text"], "line_text": s["line_text"], "speech_ko": s["speech_ko"], "speech_en": s["speech_en"],
                           "targets": s["targets"], "contours": s["contours"], "mask_box": s["mask_box"], "mask": s["mask"]} for r, s in zip(rows, kept)]},
              open(out / "events.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    by_page = {p.no: p for p in pages}
    for n, sn in enumerate(snaps, 1):
        sts = [strokes[i] for i in sn["ids"] if i in final_id]
        if not sts: continue
        title = f"p{sn['page']:02d}  {mmss(sn['t'])}  {'before clear' if sn['why'] == 'clear' else 'before leaving page'}  strokes {len(sts)}"
        img = draw_check(cv2.imdecode(sn["png"], cv2.IMREAD_COLOR), by_page[sn["page"]], sts, title, final_id)
        name = f"{n:03d}_p{sn['page']:02d}_{int(sn['t']) // 60:02d}{int(sn['t']) % 60:02d}_{sn['why']}.jpg"
        cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tofile(str(out / "check" / name))

    # ---------- 집계 ----------
    drawn = [s for s in kept if not s["at_entry"]]
    L = [f"구간 {mmss(first_t)} ~ {mmss(t_end)}, 프레임 {count}장 ({fps:.0f}fps)",
         f"획 {len(drawn)}개 (묶음 {len({s['group'] for s in drawn})}개), 한꺼번에 지움 {len(clears)}번"]
    if len(kept) != len(drawn):
        L.append(f"  + 페이지에 들어올 때 이미 있던 필기 {len(kept) - len(drawn)}개 (아래 집계에서 제외)")
    L += ["", "분류별 (영문 화면에서 옮겨야 하는지)"]
    tot, totpx = max(1, len(drawn)), max(1, sum(s["px"] for s in drawn))
    for k in ("ko", "mixed", "fixed", "blank", "over"):
        sel = [s for s in drawn if s["kind"] == k]
        sh = Counter(SHAPE_KO[s["shape"]] for s in sel)
        L.append(f"  {KIND_KO[k]:<13} {len(sel):4d}개 ({100 * len(sel) / tot:4.1f}%)  잉크 {100 * sum(s['px'] for s in sel) / totpx:4.1f}%   "
                 + ", ".join(f"{a} {b}" for a, b in sh.most_common()))
    n_move = sum(1 for s in drawn if s["kind"] in ("ko", "mixed"))
    L.append(f"  → 영어로 다시 쓰인 줄 위의 필기(옮길 대상) {n_move}개 ({100 * n_move / tot:.1f}%), 그대로 두면 되는 필기 {len(drawn) - n_move}개 ({100 * (len(drawn) - n_move) / tot:.1f}%)")
    if len(view.PENS) > 1:
        L += ["", "펜별: " + ", ".join(f"{p.name} {sum(1 for s in drawn if s['pen'] == n)}개" for n, p in enumerate(view.PENS))]
    why_skip = "바탕이 펜과 같은 색이라 필기를 가려내지 않음" if view.PENS else "필기가 없는 영상이라 필기를 찾지 않음"
    L += ["", "페이지별 (한글 / 바뀐 줄의 영문·수식 / 안 바뀌는 글자 / 빈 곳 / 글자와 겹친 글씨·그림)"]
    for p in pages:
        sel = [s for s in drawn if s["page"] == p.no]
        c = Counter(s["kind"] for s in sel)
        extra = f"  ← {why_skip}" if p.skip else ""
        L.append(f"  {p.no}페이지: {len(sel):4d}개  ({c['ko']} / {c['mixed']} / {c['fixed']} / {c['blank']} / {c['over']}){extra}")
    lat = [s["decided"] - s["t1"] for s in drawn]
    dur = [s["t1"] - s["t0"] for s in drawn]
    L += ["", "실시간 조건"]
    if lat:
        L.append(f"  획 하나를 그리는 시간: 가운데값 {np.median(dur):.1f}초, 상위 10% {np.percentile(dur, 90):.1f}초")
        L.append(f"  획이 끝난 뒤 대상을 정하기까지: 평균 {np.mean(lat):.2f}초 (기다리는 시간 {CLOSE_SEC}초 포함)")
    if frame_ms:
        L.append(f"  프레임 처리: 평균 {np.mean(frame_ms):.1f}ms, 상위 1% {np.percentile(frame_ms, 99):.1f}ms (실시간 한계 {1000 / fps:.0f}ms)")
    for no, n in sorted(skipped.items()):
        L.append(f"  {no}페이지는 {why_skip}: {n / fps:.1f}초")
    if unknown:
        L.append(f"  어느 페이지인지 알 수 없던 프레임: {unknown}장 ({unknown / fps:.1f}초)")
    text = "\n".join(L)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)
    print(f"\n완료 → {out}  (events.csv, events.json, clears.csv, summary.txt, check 그림 {len(list((out / 'check').glob('*.jpg')))}장)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--pages-ko", default="pages_ko", help="페이지를 알아보는 기준 화면 폴더")
    ap.add_argument("--pages-en", default="prepared_en", help="영문 화면 폴더 (어느 줄이 다시 쓰였는지 확인. 없으면 글자 인식 결과로 판단)")
    ap.add_argument("--lines", default="work/lines", help="글자 줄 위치 폴더 (detect_lines.py 결과)")
    ap.add_argument("--subs-ko", default="subs/ko.json"); ap.add_argument("--subs-en", default="subs/en.json")
    ap.add_argument("--out", default="ink", help="결과 폴더")
    ap.add_argument("--start", type=float, default=0.0); ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--workers", type=int, default=WORKERS, help=f"동시에 처리할 개수 (기본: 이 컴퓨터의 코어 수 {WORKERS})")
    ap.add_argument("--no-speech", action="store_true", help="그때의 발화 없이 추적만 한다 (events.csv는 --table-only로 나중에 만든다)")
    ap.add_argument("--table-only", action="store_true", help="추적하지 않고 events.json에 발화를 붙여 events.csv만 다시 만든다")
    args = ap.parse_args()
    if args.table_only:
        table_only(Path(args.out), args.subs_ko, args.subs_en)
        return

    pages = []
    for f in sorted(Path(args.pages_ko).glob("page_*.png")):
        no = int(re.findall(r"\d+", f.stem)[-1])
        enf, lf = Path(args.pages_en) / f.name, Path(args.lines) / (f.stem + ".json")
        lines = json.load(open(lf, encoding="utf-8")) if lf.exists() else []
        pages.append(Page(no, imread_any(f), imread_any(enf) if enf.exists() else None, lines))
    if not pages:
        raise SystemExit(f"기준 화면(page_XX.png)을 찾지 못했습니다: {Path(args.pages_ko).resolve()}  (차시 폴더에서 실행했는지 확인하세요)")
    speech = Speech(*("", "") if args.no_speech else (args.subs_ko, args.subs_en))
    tr, first_t, count, t_end = track_all(args.video, pages, args.start, args.end, args.workers)
    if first_t is None:
        raise SystemExit("처리한 프레임이 없습니다. --start, --end 값을 확인하세요.")
    save_results(tr, pages, speech, args.video, first_t, count, t_end, Path(args.out), table=not args.no_speech)


if __name__ == "__main__":
    main()
