"""
영상마다 다른 것을 한 곳에서 읽는다: 슬라이드가 화면의 어디에 있는지, 무슨 색 펜으로 필기했는지.
화면을 다루는 스크립트들이 함께 쓴다. 직접 실행하지 않는다.

차시 폴더의 view.json (find_view.py가 영상을 보고 만든다. 틀렸으면 웹에서 고치거나 이 파일을 직접 고친다):
    frame    영상의 크기 [너비, 높이]
    slide    영상 안 슬라이드 사각형 [x, y, 너비, 높이]
    cover    슬라이드 위에 겹쳐 있는 것(교수 얼굴 화면 등)의 사각형 목록. 그 안은 번역하지 않고 원래 영상을 그대로 둔다
    pens     필기한 펜 목록. 하나는 {"name": 이름, "color": [R, G, B]}. 필기가 없는 영상이면 빈 목록
    checked  사람이 확인했는지
view.json이 없으면 1주 1차시의 값(DEFAULT)을 쓴다. 이 파일이 생기기 전에 만든 차시들이 그대로 돌게 하기 위해서다.

글자와 필기의 크기에 맞춰 정한 픽셀 값(획을 잇는 거리, 줄 높이의 한도 등)은 모두 너비 893픽셀짜리 슬라이드에서 잰 것이다.
슬라이드가 그보다 크거나 작게 나오는 영상에서는 px, odd, area로 그만큼 늘리거나 줄여서 쓴다.
"""
import copy
import json
from pathlib import Path

import cv2
import numpy as np

FILE = "view.json"
DEFAULT = {"frame": [1280, 720], "slide": [376, 108, 893, 502], "cover": [], "pens": [{"name": "파랑", "color": [43, 92, 201]}]}
BASE_W = 893                  # 픽셀 값들을 정할 때의 슬라이드 너비
NAMES = [(8, "빨강"), (22, "주황"), (35, "노랑"), (85, "초록"), (100, "하늘"), (131, "파랑"), (150, "보라"), (170, "분홍"), (181, "빨강")]


def color_name(rgb):
    h, s, v = to_hsv(rgb)
    if s < 70: return "검정" if v < 110 else "흰색" if v > 190 else "회색"
    return next(name for top, name in NAMES if h < top)


def to_hsv(rgb):
    return tuple(int(c) for c in cv2.cvtColor(np.array([[list(rgb)[::-1]]], np.uint8), cv2.COLOR_BGR2HSV)[0, 0])


class Pen:
    """펜 하나의 색 범위 (OpenCV HSV).
    strong  필기로 인정하는 색          weak  이미 필기인 곳이 유지되는 옅은 색
    near    슬라이드에 원래 이 색이 있으면 필기로 보지 않을 색 (압축 잡음으로 펜 색처럼 깜빡이는 색까지)
    page_max  기준 화면에 이 색이 이보다 많으면 그 페이지에서는 색으로 필기를 가려낼 수 없다"""

    def __init__(self, color, name=None):
        self.color = [int(c) for c in color]; self.name = name or color_name(color)
        self.bgr = tuple(float(c) for c in self.color[::-1])
        h, s, v = to_hsv(self.color)
        self.page_max = 0.25
        if s >= 70:
            if 110 <= h <= 120: lo, hi = 100, 130     # 1주 1차시의 파란 펜에서 정한 범위
            elif 104 <= h < 110: lo, hi = 98, 126
            else: lo, hi = h - 12, h + 12
            s0, v0 = int(np.clip(0.45 * s, 55, 90)), int(np.clip(0.45 * v, 50, 90))
            self.strong = hue_ranges(lo, hi, s0, v0)
            self.weak = hue_ranges(lo - 5, hi + 5, s0 - 40 if s0 >= 90 else round(s0 * 0.6), v0 - 30 if v0 >= 90 else round(v0 * 0.67))
            self.near = hue_ranges(lo - 5, hi + 10, s0 - 40 if s0 >= 90 else round(s0 * 0.6), 40)
            self.bright = round(0.746 * v)            # 슬라이드의 어두운 같은 계열 색(남색 글머리 기호)과 가르는 밝기 (파란 펜에서 150)
        else:                                         # 검정, 회색, 흰색 펜: 색이 없으므로 밝기로 가린다
            self.page_max, self.bright = 0.25, 0
            if v < 128:
                top = min(v + 45, 120)
                self.strong, self.weak, self.near = (hsv_box(0, 180, 0, 255, 0, t) for t in (top, top + 30, top + 40))
            else:
                low = max(v - 45, 135)
                self.strong, self.weak, self.near = (hsv_box(0, 180, 0, c, t, 255) for c, t in ((70, low), (90, low - 30), (100, low - 40)))


    def vivid(self, k):
        """펜 색의 k배보다 옅은 색은 필기로 보지 않게 좁힌 펜. (바탕의 주황 칸과 그 위의 빨간 필기를 가를 때)"""
        out, s = copy.copy(self), int(k * to_hsv(self.color)[1])
        up = lambda ranges, low: [((a[0], max(a[1], low), a[2]), b) for a, b in ranges]     # noqa: E731
        out.strong, out.weak, out.near = up(self.strong, s), up(self.weak, int(0.9 * s)), up(self.near, int(0.9 * s))
        return out


def hsv_box(h0, h1, s0, s1, v0, v1):
    return [((h0, s0, v0), (h1, s1, v1))]


def hue_ranges(lo, hi, s, v):
    """색상 범위. 빨강처럼 0을 걸치는 색은 둘로 나눈다 (OpenCV의 색상 값은 0~179가 한 바퀴다)."""
    if lo < 0: return hsv_box(lo + 180, 179, s, 255, v, 255) + hsv_box(0, hi, s, 255, v, 255)
    if hi > 179: return hsv_box(lo, 179, s, 255, v, 255) + hsv_box(0, hi - 180, s, 255, v, 255)
    return hsv_box(lo, hi, s, 255, v, 255)


def load(folder="."):
    """차시 폴더의 view.json. 없으면 1주 1차시의 값. 손으로 고치다 틀린 파일이면 다른 영역으로 계속 가지 않고 멈춘다."""
    path = Path(folder) / FILE
    if not path.is_file(): return dict(DEFAULT)
    why = problem(path)
    if why: raise SystemExit(f"{path}을 읽을 수 없습니다: {why}. 고치거나, 지우고 find_view.py --redo로 다시 찾으세요.")
    return {**DEFAULT, **json.loads(path.read_text(encoding="utf-8-sig"))}


def problem(path):
    """view.json이 쓸 수 있는 것인지. 돌려주는 값: 틀린 점 (없으면 빈 글)"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))      # 메모장이나 PowerShell이 앞에 붙이는 표시(BOM)는 괜찮다
    except (OSError, ValueError) as e:
        return f"JSON 형식이 틀림 ({e})"
    if not isinstance(data, dict): return "{ }로 감싼 값이 아님"
    data = {**DEFAULT, **data}
    try:
        (W, H), (x, y, w, h) = data["frame"], data["slide"]
        for r in data["cover"]: _, _, _, _ = r
        for p in data["pens"]: _, _, _ = p["color"]
        if x < 0 or y < 0 or w < 100 or h < 100 or x + w > W or y + h > H: return f"slide {data['slide']}가 화면 {data['frame']}을 벗어남"
    except (KeyError, TypeError, ValueError):
        return "frame, slide, cover, pens의 모양이 틀림"
    return ""


def save(data, folder="."):
    (Path(folder) / FILE).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def pens_of(data):
    pens = [Pen(p["color"], p.get("name")) for p in data["pens"]]
    for n, p in enumerate(pens): p.no = n      # 획마다 어느 펜으로 그렸는지 적을 때 쓰는 번호
    return pens


# ---------- 이 차시의 값 (스크립트는 차시 폴더에서 돈다) ----------

DATA = load()
FRAME = tuple(DATA["frame"])
RECT = tuple(DATA["slide"])
COVER = [tuple(c) for c in DATA["cover"]]
PENS = pens_of(DATA)
K = RECT[2] / BASE_W
if abs(K - 1) < 0.02: K = 1.0
SMALL = (446, round(446 * RECT[3] / RECT[2]))      # 페이지를 비교할 때 줄여 쓰는 크기


def px(n):
    """893픽셀 너비에서 n픽셀인 길이."""
    return max(1, round(n * K)) if n > 0 else -max(1, round(-n * K)) if n < 0 else 0


def odd(n):
    """893픽셀 너비에서 n(홀수)픽셀인 네모 붓의 크기."""
    return 2 * max(1 if n > 1 else 0, round((n - 1) / 2 * K)) + 1


def area(n):
    """893픽셀 너비에서 n픽셀인 넓이."""
    return max(1, round(n * K * K))


def box(n, m=None):
    return np.ones((odd(n), odd(m or n)), np.uint8)


def in_ranges(hsv, ranges):
    out = cv2.inRange(hsv, *ranges[0])
    for r in ranges[1:]: out |= cv2.inRange(hsv, *r)
    return out


def mask_of(hsv, pens, which="strong"):
    """펜들 가운데 어느 하나의 색인 픽셀 (0 또는 255)."""
    out = np.zeros(hsv.shape[:2], np.uint8)
    for p in pens: out |= in_ranges(hsv, getattr(p, which))
    return out


def pen_mask(bgr, pens=None):
    """필기 색인 픽셀 (0 또는 255)."""
    return mask_of(cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV), PENS if pens is None else pens)


def fit_pens(ref, pens=None):
    """이 기준 화면에 맞춘 펜들. 화면에 펜과 비슷한 옅은 색이 넓게 있으면, 그 색은 빠지고 진한 펜 색만 남게 범위를 좁힌다."""
    hsv = cv2.cvtColor(ref, cv2.COLOR_BGR2HSV)
    share, out = lambda q: (in_ranges(hsv, q.strong) > 0).mean(), []     # noqa: E731
    for p in PENS if pens is None else pens:
        if p.bright and share(p) > 0.01: p = next((q for q in map(p.vivid, (0.55, 0.65, 0.75)) if share(q) <= 0.01), p)
        out.append(p)
    return out


def usable_pens(ref, pens=None):
    """이 기준 화면에서 색으로 필기를 가려낼 수 있는 펜들 (fit_pens로 맞춘 것). 표지처럼 바탕이 거의 펜과 같은 색이면 가려낼 수 없다."""
    hsv = cv2.cvtColor(ref, cv2.COLOR_BGR2HSV)
    return [p for p in fit_pens(ref, pens) if (in_ranges(hsv, p.strong) > 0).mean() <= p.page_max]


def cover_mask(small=False):
    """슬라이드 안에서 다른 화면에 가린 부분 (True). 가린 것이 없으면 None."""
    if not COVER: return None
    x, y, w, h = RECT
    m = np.zeros((h, w), np.uint8)
    for a, b, c, d in COVER: m[max(0, b - y):max(0, b + d - y), max(0, a - x):max(0, a + c - x)] = 1
    if not m.any(): return None
    if small: m = cv2.dilate(cv2.resize(m, SMALL, interpolation=cv2.INTER_NEAREST), np.ones((3, 3), np.uint8))
    return m > 0


# ---------- 화면 비교 (SMALL 크기의 흐린 흑백 화면끼리) ----------

NEW_PX = 60       # 필기를 빼고도 이만큼 넘게 다르면 다른 화면이다 (실측: 같은 페이지 28 이하. 짧은 글머리표 한 줄이 나타나면 80 이상)


def likeness(a, b):
    """두 화면(비교할 픽셀만 1차원으로)의 상관계수. 거의 빈 화면끼리는 압축 잡음이나 마우스 커서만 비교하게 되므로, 밝기 6만큼의 잡음은 같은 것으로 쳐 준다."""
    a, b = a - a.mean(), b - b.mean()
    slack = 36.0 * len(a)
    return float(((a * b).sum() + slack) / np.sqrt(((a * a).sum() + slack) * ((b * b).sum() + slack)))


class Ground:
    """페이지의 바탕색. 바탕이 펜과 비슷한 색인 곳(빨간 펜과 주황 표지 등)에서는 펜 색이라는 것만으로 필기라고 볼 수 없다.
    그런 곳에서 글자가 사라지거나 나타난 것을 필기로 잘못 보고 넘기지 않게, 바탕보다 펜 색에 더 가까워진 픽셀만 필기로 남긴다.
    바탕이 펜과 비슷한 색인 화면으로 넘어간 것도 필기가 아니다. 펜 색이 넓게 빈틈없이 칠해졌으면 바탕이 바뀐 것으로 본다."""

    CLOSER = 15      # 색 거리가 이보다 많이 펜 쪽으로 움직여야 필기다
    WIDE = 25        # 필기의 획은 이보다 가늘다 (SMALL 크기의 픽셀. 형광펜보다 넓다)
    FILLED = 0.05    # 그보다 넓게 칠해진 곳이 화면의 이만큼 넘으면 바탕이다

    def __init__(self, color):
        """color: 이 페이지의 기준 화면 (SMALL 크기)"""
        back = cv2.medianBlur(color, 31)      # 글자와 필기의 획보다 훨씬 넓게 보아 바탕색만 남긴다
        self.like_pen = mask_of(cv2.cvtColor(back, cv2.COLOR_BGR2HSV), PENS, "weak") > 0
        self.far = [self.distance(back, p) for p in PENS] if self.like_pen.any() else []

    @staticmethod
    def distance(img, pen):
        return np.sqrt(((img.astype(np.float32) - np.float32(pen.bgr)) ** 2).sum(axis=2))

    def ink(self, colored, now):
        """펜 색인 픽셀(colored) 가운데 필기로 볼 것. now: 지금 화면 (SMALL 크기)"""
        out = colored
        if self.far:
            closer = np.zeros(self.like_pen.shape, bool)
            for pen, far in zip(PENS, self.far): closer |= self.distance(now, pen) + self.CLOSER < far
            out = colored.copy(); out[self.like_pen & ~closer] = 0
        if (out > 0).mean() > self.FILLED:
            wide = cv2.morphologyEx(out, cv2.MORPH_OPEN, np.ones((self.WIDE, self.WIDE), np.uint8)) > 0
            if wide.mean() > self.FILLED: out = out.copy(); out[cv2.dilate(wide.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = 0
        return out


def residue(now, ref, ink, colored):
    """필기(ink)와 그 둘레를 빼고도 서로 다른 픽셀 수. 상관계수로는 안 보이는 작은 차이(글머리표 한 줄이 더 나타난 것)를 찾는다.
    colored는 지금 펜 색인 픽셀 전부다. 슬라이드의 펜 색 글자 바로 옆에 그은 필기는 ink에서 빠져 있어서, 지금 펜 색인 곳도 다르다고 보지 않는다."""
    skip = (cv2.dilate(ink, np.ones((7, 7), np.uint8)) | cv2.dilate(colored, np.ones((3, 3), np.uint8))) > 0
    hidden = cover_mask(small=True)
    if hidden is not None: skip |= hidden
    return int(np.count_nonzero((np.abs(now - ref) > 50) & ~skip))


def fill_cover(img):
    """가린 부분을 화면의 바탕색으로 칠한다 (글자 인식과 번역이 교수 얼굴 화면을 보지 않게)."""
    m = cover_mask()
    if m is None: return img
    out = img.copy()
    q = (img[~m] >> 3).astype(np.int32)
    keys, count = np.unique(q[:, 0] << 10 | q[:, 1] << 5 | q[:, 2], return_counts=True)
    k = int(keys[count.argmax()])
    near = (q == [k >> 10, k >> 5 & 31, k & 31]).all(axis=1)
    out[m] = np.median(img[~m][near], axis=0)
    return out
