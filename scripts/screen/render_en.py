"""
2번 과제 2단계: 번역 사양(screen_spec.json)에 따라 한국어 줄을 지우고 같은 자리에 영어를 써넣는다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\screen\\render_en.py pages lines screen_spec.json pages_en

결과: pages_en\\ (영어로 바꾼 화면), pages_ko\\ (남은 필기를 지운 한국어 화면)

screen_spec.json 형식: 페이지마다 문단 목록. 문단 하나는
    lines  이 문단이 차지하는 줄. 줄의 세로 위치(y) 또는 [x0, y0, x1, y1] 상자
    en     써넣을 영어. $X$ 수식 기울임, _ ^ 아래·위 첨자, {r}..{/r} 빨강, {b}..{/b} 굵게,
           {@k:x0-x1} 원본 k번째 줄의 x0~x1 구간 픽셀을 그대로 옮김 (수식 보존용)
    b, s, align, w, right, extra, g, x0  굵게, 글자 크기, 정렬(left, center, right), 폭, 오른쪽 한계, 추가 줄, 크기 묶음, 시작 x
어느 쪽으로든 원본의 다른 글, 그림, 표의 선, 색 상자의 가장자리를 넘어가지 않게 쓴다 (원래 글이 차지하던 폭은 늘 쓴다).
"""
import json, re, sys
from pathlib import Path
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import view   # noqa: E402
from view import px   # noqa: E402  픽셀 값은 너비 893픽셀짜리 슬라이드 기준이고, 슬라이드 크기에 맞춰 늘거나 준다

# 글꼴: 원본 슬라이드(맑은 고딕, Cambria Math)에 가까운 것부터 찾는다. 없으면 다음 후보를 쓴다.
def _first(*paths):
    return next((q for q in paths if Path(q).exists()), paths[-1])

_W, _L = "C:/Windows/Fonts/", "/usr/share/fonts/"
FONTS = {
    "sans": _first(_W + "malgun.ttf", _L + "opentype/noto/NotoSansCJK-Regular.ttc", _W + "arial.ttf", _L + "truetype/liberation/LiberationSans-Regular.ttf"),
    "sansb": _first(_W + "malgunbd.ttf", _L + "opentype/noto/NotoSansCJK-Bold.ttc", _W + "arialbd.ttf", _L + "truetype/liberation/LiberationSans-Bold.ttf"),
    "math": _first(_W + "cambriai.ttf", _W + "timesi.ttf", _L + "truetype/liberation/LiberationSerif-Italic.ttf"),
    "mathup": _first(_W + "cambria.ttc", _W + "times.ttf", _L + "truetype/liberation/LiberationSerif-Regular.ttf"),
    "sym": _first(_W + "seguisym.ttf", _L + "truetype/dejavu/DejaVuSans.ttf", _L + "opentype/noto/NotoSansCJK-Regular.ttc"),   # 다른 글꼴에 없는 기호 (➡, ✓, ≈)
}
EM_PER_BODY = 0.98     # 한글 몸통 높이 → 글자 크기(em) 환산
BASE_UP = 0.11         # 한글 아래 끝에서 라틴 기준선까지 (em 비율)
_cache = {}
def font(kind, size):
    key = (kind, round(size * 2))
    if key not in _cache: _cache[key] = ImageFont.truetype(FONTS[kind], max(4, round(size * 2) / 2))
    return _cache[key]

_drawn = {}
def has_glyph(kind, ch):
    """이 글꼴에 이 글자가 있는지. 없는 글자는 빈 네모로 그려지므로 그 모양과 견준다."""
    if ch.isascii(): return True
    if (kind, ch) not in _drawn:
        a, b = (font(kind, 40).getmask(c) for c in (ch, "\U0010FFFE"))
        _drawn[kind, ch] = a.size != b.size or bytes(a) != bytes(b)
    return _drawn[kind, ch]

def by_font(kind, text):
    """글을 [(글꼴, 조각), ...]으로 나눈다. 이 글꼴에 없는 기호만 기호 글꼴로 쓴다."""
    out = []
    for ch in text:
        k = kind if has_glyph(kind, ch) or not has_glyph("sym", ch) else "sym"
        if out and out[-1][0] == k: out[-1][1] += ch
        else: out.append([k, ch])
    return out

def text_mask(img, bg, thr=60):
    d = np.abs(img.astype(np.int32) - np.array(bg, np.int32)).sum(axis=2)
    return d > thr

def flat_color(img, x0, y0, x1, y1):
    """상자 안에서 가장 넓은 색과 그 색이 차지하는 비율. 표의 선이 글자에 붙어 있어 둘레로는 배경색을 알 수 없을 때 쓴다."""
    p = img[max(0, y0):y1, max(0, x0):x1].reshape(-1, 3)
    if not len(p): return None, 0.0
    keys, counts = np.unique(p // 16, axis=0, return_counts=True)
    near = p[(np.abs(p // 16 - keys[counts.argmax()].astype(np.int32)) <= 1).all(axis=1)]
    bg = np.median(near, axis=0)
    return bg, float((~text_mask(p[None], bg, 45)).mean())

def bg_color(img, x0, y0, x1, y1):
    """배경색 = 상자 둘레 2픽셀 띠의 중앙값. 띠의 색이 고르지 않으면 (표의 선, 색 상자의 가장자리) 상자 안에서 가장 넓은 색을 쓴다."""
    bg, var = ring_color(img, x0, y0, x1, y1)
    if var >= 12:
        inner, share = flat_color(img, x0, y0, x1, y1)
        if share > 0.5: return inner, FLAT
    return bg, var

FLAT = 1e6     # bg_color가 둘레 대신 상자 안의 색을 썼다는 표시
SAME_INK = 0.25          # 줄 상자 옆으로 넓힐 때, 넓힌 곳의 픽셀 가운데 이만큼은 글자색이어야 한다
def ring_color(img, x0, y0, x1, y1):
    H, W = img.shape[:2]
    X0, Y0, X1, Y1 = max(0, x0 - px(3)), max(0, y0 - px(3)), min(W, x1 + px(3)), min(H, y1 + px(3))
    ring = np.concatenate([img[Y0:Y0 + 2, X0:X1].reshape(-1, 3), img[Y1 - 2:Y1, X0:X1].reshape(-1, 3),
                           img[Y0:Y1, X0:X0 + 2].reshape(-1, 3), img[Y0:Y1, X1 - 2:X1].reshape(-1, 3)])
    return np.median(ring, axis=0), float(ring.std(axis=0).max())

def bg_fill(img, x0, y0, x1, y1, bg):
    """상자를 채울 색. 바탕의 밝기가 서서히 변하는 슬라이드에서 지운 자리가 네모나게 보이지 않도록, 둘레의 색이 기울어진 만큼 안쪽도 기울여 채운다.
    바탕이 고르면 배경색 하나다. 한쪽 끝에서만 색이 변하는 띠처럼 기울기 하나로 맞지 않으면 열마다 이어 채운다 (side_fill)."""
    H, W = img.shape[:2]
    X0, Y0, X1, Y1 = max(0, x0 - px(3)), max(0, y0 - px(3)), min(W, x1 + px(3)), min(H, y1 + px(3))
    edge = np.ones((Y1 - Y0, X1 - X0), bool); edge[2:-2, 2:-2] = False
    ys, xs = np.nonzero(edge & ~text_mask(img[Y0:Y1, X0:X1], bg, 45))      # 둘레에 걸친 글자는 뺀다
    if len(ys) < 50: return bg
    at = lambda y, x: np.stack([np.ones(x.shape), x / W, y / H], axis=-1)   # noqa: E731
    fit = np.linalg.lstsq(at(ys + Y0, xs + X0), img[ys + Y0, xs + X0].astype(np.float64), rcond=None)[0]
    if np.abs(at(ys + Y0, xs + X0) @ fit - img[ys + Y0, xs + X0]).mean() > 2.5:
        side = side_fill(img, x0, y0, x1, y1)
        if side is not None: return np.round(side[:min(H, y1) - y0, :min(W, x1) - x0])
    yy, xx = np.mgrid[y0:min(H, y1), x0:min(W, x1)]
    fill = at(yy, xx) @ fit
    return bg if np.abs(fill - bg).max() < 3 else np.clip(np.round(fill), 0, 255)

def side_fill(img, x0, y0, x1, y1):
    """가로로 색이 변하는 제목 띠나 색이 다른 두 면에 걸친 글의 바탕: 글 바로 위와 바로 아래의 색을 열마다 이어 채운다.
    한쪽이 띠 바깥이면 (위아래 색이 서로 다르면) 글 사이에 더 많이 보이는 쪽의 색만 쓴다. 위아래에 다른 글이나 그림이 붙어 있어 색이 매끄럽지 않으면 None."""
    H, W = img.shape[:2]; x0, x1 = max(0, x0), min(W, x1)
    def strip(y, step):
        for k in range(px(6)):
            row = img[min(max(y + step * k, 0), H - 1), x0:x1][None]
            smooth = cv2.medianBlur(row, view.odd(31))
            if (cv2.absdiff(row, smooth).sum(axis=2) > 45).mean() < 0.03: return smooth[0].astype(np.float64)
    if x1 - x0 < px(20): return None
    top, bot = strip(y0 - 1, -1), strip(y1, 1)
    if top is None or bot is None: return None
    if (np.abs(top - bot).sum(axis=1) > 60).mean() > 0.1:
        part = img[max(0, y0):y1, x0:x1].astype(np.float64)
        same = [(np.abs(part - c[None]).sum(axis=2) < 60).mean() for c in (top, bot)]
        if max(same) < 0.35: return None
        top = bot = (top, bot)[int(same[1] > same[0])]
    k = np.linspace(0, 1, y1 - y0)[:, None, None]
    return top[None] * (1 - k) + bot[None] * k

def tighten(img, line):
    """Tesseract 줄 상자를 실제 글자 픽셀에 맞춰 조인다. 몸통 위/아래(top,bot)와 전체 범위(y0,y1)."""
    x0, x1 = line["x0"], line["x1"]; cy = (line["y0"] + line["y1"]) // 2
    Y0, Y1 = max(0, line["y0"] - px(4)), min(img.shape[0], line["y1"] + px(4))
    bg, _ = bg_color(img, x0, line["y0"], x1, line["y1"])
    m = text_mask(img[Y0:Y1, x0:x1 + 1], bg)
    cnt = m.sum(axis=1); dense = cnt[cnt > 0]
    rows = cnt >= (max(2, 0.08 * np.median(dense)) if len(dense) else 1)   # 쉼표 꼬리처럼 듬성한 행은 줄 사이로 본다
    c = min(max(cy - Y0, 0), len(rows) - 1)
    if not rows[c]:
        idx = np.where(rows)[0]
        if len(idx) == 0: return dict(line, top=line["y0"], bot=line["y1"])
        c = idx[np.argmin(abs(idx - c))]
    a = b = c; lo, hi = max(0, line["y0"] - px(2) - Y0), min(len(rows) - 1, line["y1"] + px(1) - Y0)   # 이웃 줄로 번지지 않게 상자 근처로 제한
    while a > lo and rows[a - 1]: a -= 1
    while b < hi and rows[b + 1]: b += 1
    high = line["y1"] - line["y0"]
    # '응용'처럼 글자 안에 빈 행이 있어 위쪽이나 아래쪽 절반만 잡힌 것: 상자 안의 가까운 획까지 잇는다. 글자가 많으면 빈 행이 생기지 않으므로, 긴 줄은 상자가 옆 줄까지 걸친 것이다
    if b - a + 1 < 0.6 * high and x1 - x0 < 5 * high:
        near = [k for k in range(max(lo, line["y0"] - Y0), min(hi, line["y1"] - 1 - Y0) + 1) if rows[k]]
        for k in sorted(near, reverse=True):
            if a - 0.15 * high <= k < a: a = k
        for k in near:
            if b < k <= b + 0.15 * high: b = k
    # 상자 바로 옆(4픽셀 이내)에 붙어 있는 글자도 같은 줄이다 (OCR이 줄 첫 글자를 빼먹는 경우)
    # 색이 다른 것 (글머리 기호, 화살표, 로고)과 위아래로 뻗은 선 (표, 상자의 테두리)은 글자가 아니다
    d = img[Y0 + a:Y0 + b + 1].astype(np.float32) - np.array(bg, np.float32); far = np.abs(d).sum(axis=2)
    inside = d[:, x0:x1 + 1][far[:, x0:x1 + 1] > 60]
    ink = np.median(inside[np.abs(inside).sum(axis=1) >= np.percentile(np.abs(inside).sum(axis=1), 80)], axis=0) if len(inside) else np.ones(3, np.float32)
    alike = (d @ ink) > 0.96 * np.linalg.norm(d, axis=2) * np.linalg.norm(ink)
    band = ((far > 60) & alike).sum(axis=0) > ((far > 60) & ~alike).sum(axis=0)
    band &= ~(text_mask(img[max(0, Y0 + a - px(8)):Y0 + b + 1 + px(8)], bg).mean(axis=0) > 0.97)
    other = ((far > 60) & ~alike).mean(axis=0)      # 열마다 다른 색이 차지하는 비율. 절반이 넘으면 그림의 테두리라 건너뛰지 않는다
    def grow(x, step):
        gap, start = 0, x
        while 0 <= x + step < img.shape[1] and gap <= px(4) and abs(x - start) < px(12):   # 최대 12픽셀까지만 (배경 그림을 따라가지 않게)
            x += step; gap = 0 if band[x] else gap + 1
            if other[x] > 0.5: break
        end = x - step * gap
        if band[start + step:start + 3 * step:step].any(): return end          # 상자 끝에서 잘린 글자
        # 떨어져 있는 것은 글자색과 거의 같은 색이 있어야 글자다 (글자색과 비슷하지만 다른 색인 글머리 기호가 있다)
        new = slice(end, start) if step < 0 else slice(start + 1, end + 1)
        added = d[:, new][far[:, new] > 60]
        if len(added) and ((added @ ink) > 0.985 * np.linalg.norm(added, axis=1) * np.linalg.norm(ink)).mean() < SAME_INK: return start
        return end
    nx0, nx1 = grow(x0, -1), grow(x1, 1)
    if (nx0, nx1) != (x0, x1):
        x0, x1 = nx0, nx1; m = text_mask(img[Y0:Y1, x0:x1 + 1], bg)
    sub = m[a:b + 1]; cols = np.where(sub.any(axis=0))[0]
    tops = np.array([np.argmax(sub[:, k]) for k in cols]); bots = np.array([sub.shape[0] - 1 - np.argmax(sub[::-1, k]) for k in cols])
    x0, x1 = x0 + int(cols.min()), x0 + int(cols.max()) + 1
    def margin(xs):          # 글 옆으로 더 지워도 되는 폭: 바로 옆에 다른 색의 그림이 있으면 그 앞까지만
        return next((k for k, x in enumerate(xs) if 0 <= x < len(other) and other[x] > 0.2), px(2))
    return dict(line, y0=Y0 + a, y1=Y0 + b + 1, own=(min(Y0 + a, line["y0"]), max(Y0 + b + 1, line["y1"])), side=(margin(range(x0 - 1, x0 - 1 - px(2), -1)), margin(range(x1, x1 + px(2)))), top=Y0 + a + int(np.percentile(tops, 6)), bot=Y0 + a + int(np.percentile(bots, 94)) + 1,
                x0=x0, x1=x1)

def tails(orig, l, box, bg):
    """지운 상자의 위나 아래로 조금 나가 남은 글자의 끝: 괄호의 아래 끝, g와 y의 꼬리, 쉼표. 화면 크기의 마스크 조각과 그 자리를 돌려준다.
    상자 안의 글자와 이어진 것만 본다. 글자보다 훨씬 넓거나 더 멀리 이어지는 것은 밑줄이나 표의 선이라 두고, 색이 다른 것도 둔다."""
    x0, y0, x1, y1 = box; high = l["y1"] - l["y0"]; d = max(px(4), int(round(0.3 * high)))
    X0, X1, Y0, Y1 = max(0, x0), min(orig.shape[1], x1), max(0, y0 - d), min(orig.shape[0], y1 + d)
    part = orig[Y0:Y1, X0:X1]; mask = text_mask(part, bg, 45).astype(np.uint8)
    count, label, stat, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    left = np.zeros(mask.shape, bool); inside = slice(y0 - Y0 if y0 > Y0 else 0, y1 - Y0)
    ink = np.array(text_color(orig, l, bg)[::-1], np.float32) - np.array(bg, np.float32)
    a, b = l.get("own", (l["y0"], l["y1"]))         # 이 줄의 글자가 있는 자리. 바로 밑에 남길 줄의 글자 끝이 상자에 걸친 것은 건드리지 않는다
    for k in np.intersect1d(label[inside], label[max(0, a - Y0):max(0, b - Y0)]):
        x, y, w, h, _ = stat[k]
        if k == 0 or w > 1.5 * high or w == mask.shape[1] or (Y0 > 0 and y == 0) or (Y1 < orig.shape[0] and y + h == mask.shape[0]): continue
        rest = label == k; rest[inside] = False
        if not rest.any(): continue
        c = part[rest].astype(np.float32) - np.array(bg, np.float32)
        if ((c @ ink) > 0.96 * np.linalg.norm(c, axis=1) * np.linalg.norm(ink)).mean() > 0.5: left |= rest
    return left, (slice(Y0, Y1), slice(X0, X1))

def room(img, l, bg, edge=60):
    """줄의 왼쪽과 오른쪽으로 원본에서 비어 있는 곳의 끝 (x). 다른 글, 그림, 표의 선, 색 상자의 가장자리에서 멈춘다. edge: 색이 이만큼 넘게 달라지면 가장자리로 본다."""
    rows = slice(max(0, l["top"]), max(l["top"] + 1, l["bot"]))
    band, hidden = img[rows].astype(np.int32), view.cover_mask()
    hidden = hidden[rows].any(axis=0) if hidden is not None and hidden.shape == img.shape[:2] else np.zeros(img.shape[1], bool)   # 교수 화면에 가리는 곳에도 쓰지 않는다
    def reach(x, step, end):
        ref = np.array(l["ends"][step > 0] if "ends" in l else bg, float)
        while x != end:
            col = band[:, x]
            if hidden[x] or (np.abs(col - ref).sum(axis=1) > edge).any(): break
            ref = 0.9 * ref + 0.1 * np.median(col, axis=0); x += step      # 바탕색이 서서히 변하는 슬라이드도 따라간다
        return x
    return reach(max(0, l["x0"] - px(4)), -1, -1) + 1, reach(min(img.shape[1] - 1, l["x1"] + px(4)), 1, img.shape[1])

def text_color(img, l, bg):
    crop = img[l["y0"]:l["y1"], l["x0"]:l["x1"]].astype(np.int32)
    if "fill" in l:      # 바탕색이 자리마다 다르면 바탕과 다른 픽셀만 글자로 본다
        ink = np.abs(crop - l["fill"][:crop.shape[0], :crop.shape[1]]).sum(axis=2) > 60
        if ink.any(): crop = crop[ink]
    crop = crop.reshape(-1, 3)
    d = np.abs(crop - np.array(bg, np.int32)).sum(axis=1)
    sel = crop[d >= np.percentile(d, 92)]
    return tuple(int(v) for v in np.median(sel, axis=0)[::-1])   # RGB

CLEANED = "pages/cleaned.txt"

def clean_ink(img):
    """뽑은 화면에 남아 있는 펜 필기를 지운다 (바탕이 펜과 같은 색인 표지는 건드리지 않음).
    extract_pages.py가 여러 화면을 겹쳐 이미 지운 페이지들(CLEANED 표시)은 그대로 둔다. 거기 남은 펜 색은 슬라이드에 원래 있는 글자다."""
    if Path(CLEANED).exists(): return img
    hsv, m = cv2.cvtColor(img, cv2.COLOR_BGR2HSV), np.zeros(img.shape[:2], np.uint8)
    for p in view.PENS:
        if not p.bright: continue            # 검정이나 회색 펜은 글자와 색이 같아서 이 방법으로 지울 수 없다
        s0 = p.strong[0][0][1]
        hues = [(a[0], b[0]) for a, b in p.strong]
        ink = view.in_ranges(hsv, [((a, s0, p.bright), (b, 255, 255)) for a, b in hues])   # 펜은 밝고, 슬라이드의 어두운 같은 계열 색(남색 글머리 기호)은 어두워서 제외
        dark = view.in_ranges(hsv, [((a, s0, 0), (b, 255, p.bright - 1)) for a, b in hues])
        ink &= cv2.bitwise_not(cv2.dilate(dark, view.box(7)))
        if (ink > 0).mean() <= 0.05: m |= ink
    if not m.any(): return img
    return cv2.inpaint(img, cv2.dilate(m, view.box(5)), px(3), cv2.INPAINT_TELEA)

GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ",
         "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "omega": "ω", "Sigma": "Σ", "Delta": "Δ", "Omega": "Ω"}
SYMBOL = {"cdot": "·", "times": "×", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "neq": "≠", "infty": "∞", "int": "∫",
          "sum": "Σ", "equiv": "≡", "approx": "≈", "pm": "±", "to": "→", "ast": "*", "left": "", "right": "", ",": " ", ";": " ", " ": " "}
UPRIGHT = {"sin", "cos", "tan", "log", "ln", "exp", "Pr", "max", "min", "lim", "E", "Var"}


def clean_math(m):
    """모델이 LaTeX처럼 쓴 수식을 화면에 쓸 수 있는 글자로 바꾼다. (예: 역슬래시 sigma → σ)"""
    m = re.sub(r"\\([A-Za-z]+|[,; ])", lambda mo: GREEK.get(mo.group(1), SYMBOL.get(mo.group(1), mo.group(1))), m)
    return m.replace("\\", "")


def protect_math(text):
    """$...$ 안의 공백이 단어 나누기에 걸리지 않도록 임시 문자로 바꾼다."""
    return re.sub(r"\$[^$]*\$", lambda mo: mo.group(0).replace(" ", "\x00"), text)


TOK = re.compile(r"(\{r\}|\{/r\}|\{b\}|\{/b\}|\$[^$]*\$|\{@\d+:\d+-\d+\})")
def parse_word(word, st):
    """단어 하나를 조각(run) 목록으로. st = 현재 스타일 상태(빨강, 굵게)."""
    runs = []
    for part in TOK.split(word):
        if not part: continue
        if part == "{r}": st["r"] = True
        elif part == "{/r}": st["r"] = False
        elif part == "{b}": st["b"] = True
        elif part == "{/b}": st["b"] = False
        elif re.fullmatch(r"\{@\d+:\d+-\d+\}", part):
            k, a, b = map(int, re.match(r"\{@(\d+):(\d+)-(\d+)\}", part).groups()); runs.append(("patch", (k, a, b), dict(st)))
        elif part.startswith("$"):
            for m in re.finditer(r"([_^])(\{[^}]*\}|.)|([^_^]+)", clean_math(part[1:-1].replace("\x00", " "))):
                if m.group(3): runs.append(("math", m.group(3), dict(st, lvl=0)))
                else: runs.append(("math", m.group(2).strip("{}"), dict(st, lvl=-1 if m.group(1) == "_" else 1)))
        else: runs.append(("text", part, dict(st)))
    return runs

def measure(runs, em, src_lines):
    w = 0; out = []
    for kind, val, st in runs:
        if kind == "patch":
            k, a, b = val; out.append((kind, val, st, b - a)); w += b - a; continue
        if kind == "math":
            size = em * (0.66 if st["lvl"] else 1.0); pieces = re.findall(r"[A-Za-zͰ-Ͽ]+|[^A-Za-zͰ-Ͽ]+", val)
            for pc in pieces:
                for k, q in by_font("math" if re.match(r"[A-Za-zͰ-Ͽ]", pc) and pc not in UPRIGHT else "mathup", pc):
                    f = font(k, size); pw = f.getlength(q); out.append(("math", q, dict(st, f=f), pw)); w += pw
            continue
        for k, q in by_font("sansb" if st.get("b") else "sans", val):
            f = font(k, em); pw = f.getlength(q); out.append((kind, q, dict(st, f=f), pw)); w += pw
    return out, w

def layout(text, em, slots, src_lines, bold):
    st = {"r": False, "b": bold}; space = font("sans", em).getlength(" ")
    lines = [[]]; x = 0; si = 0
    for word in protect_math(text).split():
        runs, w = measure(parse_word(word, st), em, src_lines)
        avail = slots[min(si, len(slots) - 1)]["w"]
        if lines[-1] and x + space + w > avail:
            lines.append([]); x = 0; si += 1
        if lines[-1]: x += space
        lines[-1].append((x, runs)); x += w
    widths = [(ln[-1][0] + sum(r[3] for r in ln[-1][1])) if ln else 0 for ln in lines]
    fits = len(lines) <= len(slots) and all(wd <= slots[min(i, len(slots) - 1)]["w"] + 0.5 for i, wd in enumerate(widths))
    return lines, widths, fits

def render_page(img, lines_json, spec, right_default, record=None):
    """record에 빈 dict를 주면 써넣은 위치를 기록해 준다 (필기를 영어 단어 자리로 옮길 때 사용):
       record["paras"] = 문단마다 지운 한국어 줄 상자와 써넣은 글의 배치, record["words"] = 써넣은 영어 단어마다 글자별 가로 범위."""
    orig = img.copy(); out = img.copy(); report = []
    pidx = {id(p): k for k, p in enumerate(spec)}
    if record is not None: record["paras"], record["words"] = [], []
    def find(y):
        c = [l for l in lines_json if l["y0"] - px(2) <= y <= l["y1"] + px(2)]
        if not c: return None
        return min(c, key=lambda l: (abs((l["y0"] + l["y1"]) / 2 - y) > px(4), -(l["x1"] - l["x0"])))   # 같은 높이면 가장 긴 줄
    paras = []
    for p in spec:
        ls = []
        found = [find(ref) if not isinstance(ref, list) else {"x0": ref[0], "y0": ref[1], "x1": ref[2], "y1": ref[3]} for ref in p["lines"]]
        if any(f is None for f in found):   # 줄을 못 찾은 문단은 건너뛴다 (원본 유지)
            report.append({"y": p["lines"][0], "em0": 0, "em": 0, "fits": False, "lines": "줄 없음"}); continue
        for l in found:
            l = dict(l)
            if "x0" in p: l["x0"] = p["x0"]
            if "x1" in p: l["x1"] = p["x1"]
            ls.append(tighten(orig, l))
        paras.append((p, ls))
    # 1) 지우기
    rest = np.zeros(out.shape[:2], np.uint8)          # 상자 밖으로 조금 나가 남은 글자의 끝
    for p, ls in paras:
        for l in ls:
            left, right = l.get("side", (px(2), px(2)))
            x0, y0, x1, y1 = max(0, l["x0"] - left), max(0, l["y0"] - px(2)), l["x1"] + right, l["y1"] + px(4)
            bg, var = bg_color(orig, x0, y0, x1, y1)
            fill = side_fill(orig, x0, l["y0"] - 1, x1, l["y1"] + 1) if var >= 12 else None
            inner, share = flat_color(orig, l["x0"], l["y0"], l["x1"], l["y1"]) if var >= 12 else (None, 0)
            if fill is not None and share > 0.25:           # 글보다 조금 높은 가는 띠: 둘레의 색은 띠 바깥의 색이라 상자 안에는 거의 없다
                part = orig[l["y0"] - 1:l["y1"] + 1, x0:x1]
                if (np.abs(part - fill[:part.shape[0], :part.shape[1]]).sum(axis=2) < 60).mean() < 0.6 * share: fill, bg, var = None, inner, FLAT
            if var == FLAT and fill is not None:       # 가로로 색이 변하지 않으면 글자만 지운다
                row = fill.mean(axis=0)
                if np.percentile(np.abs(row - np.median(row, axis=0)).sum(axis=1), 90) < 25: fill = None
            if fill is not None:
                y0, y1 = max(0, l["y0"] - 1), l["y1"] + 1; fill = fill[y0 - l["y0"] + 1:]
                bg = np.median(fill.reshape(-1, 3), axis=0); l["ends"] = fill[0, 0], fill[0, -1]
                l["fill"] = fill[l["y0"] - y0:, l["x0"] - x0:]
            elif 12 <= var < FLAT and text_mask(orig[y0:y1, x0:x1], bg, 45).mean() > 0.6:     # 글보다 조금 큰 색 띠나 흰 칸: 둘레의 색은 띠 바깥의 색이다
                if share > 0.3: bg, var = inner, FLAT
            l["bg"] = bg; box = x0, y0, x1, y1          # 실제로 지우는 자리
            if fill is not None:
                part = orig[y0:y1, x0:x1]; fill = fill[:part.shape[0], :part.shape[1]]
                rows = (np.abs(part - fill).sum(axis=2) > 60).mean(axis=1) < 0.9      # 띠의 바깥까지 걸친 줄은 그대로 둔다
                out[y0:y1, x0:x1][rows] = np.round(fill[rows])
            elif var < 12: out[y0:y1, x0:x1] = bg_fill(orig, x0, y0, x1, y1, bg)
            elif var == FLAT:       # 바로 옆의 선은 두고, 글자만 둘레의 배경색으로 덮는다
                box = a, b, c, d = max(0, l["x0"] - 2), max(0, l["y0"] - 2), l["x1"] + 2, l["y1"] + 2
                part = orig[b:d, a:c]; plain = (~text_mask(part, bg, 45)).astype(np.float32); size = (view.odd(31), view.odd(31))
                near = cv2.blur(part.astype(np.float32) * plain[..., None], size) + 1e-3 * np.array(bg, np.float32)
                letters = cv2.dilate((plain == 0).astype(np.uint8), view.box(5)) > 0
                keep = np.zeros(plain.shape, bool)      # 글자 상자 바깥 테두리에 걸친 선
                for k in (0, 1, -2, -1):
                    if (plain[k] == 0).mean() > 0.9: keep[k] = True
                    if (plain[:, k] == 0).mean() > 0.9: keep[:, k] = True
                hide = letters & ~keep
                out[b:d, a:c][hide] = np.round(near / (cv2.blur(plain, size) + 1e-3)[..., None])[hide]
            else:
                m = np.zeros(out.shape[:2], np.uint8)
                m[y0:y1, x0:x1] = cv2.dilate(text_mask(orig[y0:y1, x0:x1], bg, 45).astype(np.uint8) * 255, view.box(3))
                out[:] = cv2.inpaint(out, m, px(4), cv2.INPAINT_TELEA)
            left, at = tails(orig, l, box, bg)
            rest[at][left] = 255
    rest[(out != orig).any(axis=2)] = 0               # 옆 줄을 지우며 함께 지워진 것
    if rest.any(): out = cv2.inpaint(out, cv2.dilate(rest, view.box(3)), px(3), cv2.INPAINT_TELEA)
    if record is not None: record["blank"] = out.copy()      # 바꿀 글을 지우기만 한 화면 (build_deck.py가 슬라이드 바탕으로 쓴다)
    # 2) 글자 크기 정하기: 줄 수 안에 들어갈 때까지 줄이고, 같은 수준의 문단끼리는 가장 작은 크기로 통일
    pil = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB)); draw = ImageDraw.Draw(pil)
    plans = []
    for p, ls in paras:
        if not p.get("en"): continue
        body = float(np.median([l["bot"] - l["top"] for l in ls]))
        em0 = p.get("s") or body * EM_PER_BODY
        right = p.get("right", right_default); align = p.get("align", "left")
        slots = []
        for l in ls:
            lo, hi = room(orig, l, l["bg"]); lo, hi, own, mid = lo + px(4), hi - px(4), l["x1"] - l["x0"], (l["x0"] + l["x1"]) / 2
            w = min(right, hi) - l["x0"] if align == "left" else l["x1"] - lo if align == "right" else min(p.get("w", own + px(40)), 2 * (mid - lo), 2 * (hi - mid))
            slots.append({"x": l["x0"], "w": max(w, own), "l": l})
            if align == "left" and len(ls) == 1 and not p.get("extra"):     # 오른쪽 끝에 가까운 한 줄짜리 글: 영어가 훨씬 길면 비어 있는 왼쪽에서 시작한다
                need = layout(p["en"], em0, [{"x": 0, "w": 1e6, "l": l}], ls, p.get("b", False))[1][0]
                if need > 1.25 * slots[-1]["w"]:                                 # 바탕의 옅은 경계는 넘어가도 된다
                    lo, hi = room(orig, l, l["bg"], 130); lo, hi = lo + px(4), hi - px(4)
                    slots[-1]["w"] = max(slots[-1]["w"], min(right, hi) - l["x0"])
                if need > 1.25 * slots[-1]["w"]:
                    x = max(min(max(lo, px(20)), l["x0"]), l["x0"] - (need - slots[-1]["w"]))
                    if l["x0"] - x > px(20): slots[-1].update(x=x, w=slots[-1]["w"] + l["x0"] - x)
        if p.get("extra"):   # 아래 여백에 같은 줄 간격으로 줄을 더 쓴다
            pitch = (ls[-1]["bot"] - ls[0]["bot"]) / (len(ls) - 1) if len(ls) > 1 else em0 * 1.2
            for k in range(p["extra"]):
                nl = dict(ls[-1]); nl["bot"] = ls[-1]["bot"] + round(pitch * (k + 1)); nl["top"] = nl["bot"] - round(body)
                slots.append({"x": nl["x0"], "w": slots[-1]["w"], "l": nl})
        plans.append({"p": p, "ls": ls, "slots": slots, "em0": em0, "align": align, "g": p.get("g")})
    def fit(pl, em0):
        em = em0
        ok = lambda e: layout(pl["p"]["en"], e, pl["slots"], pl["ls"], pl["p"].get("b", False))[2]
        while not ok(em) and em > em0 * 0.72: em -= 0.25
        pl["tight"] = not ok(em)
        while not ok(em) and em > em0 * 0.55: em -= 0.25   # 그래도 안 들어가면 넘치게 두지 않고 더 줄인다
        return em
    fixed = [pl for pl in plans if pl["p"].get("em")]        # 크기를 이미 정해 둔 문단 (하나씩 나타나는 슬라이드: builds.py)
    for pl in fixed: pl["em"], pl["tight"], pl["g"] = pl["p"]["em"], False, "fixed"
    # 묶음(g)이 지정되지 않은 문단은 들여쓰기(시작 x)가 같은 것끼리 묶는다
    auto = sorted((pl for pl in plans if pl["g"] is None), key=lambda q: q["ls"][0]["x0"])
    cid, prev = 0, None
    for pl in auto:
        x0 = pl["ls"][0]["x0"]
        if prev is not None and x0 - prev > px(5): cid += 1
        pl["g"] = ("auto", cid, pl["align"], bool(pl["p"].get("b"))); prev = x0
    for key in {pl["g"] for pl in plans} - {"fixed"}:        # 들여쓰기가 같아도 글자 크기가 뚜렷이 다르면 (제목과 그 아래 글) 따로 묶는다
        grp = sorted((pl for pl in plans if pl["g"] == key), key=lambda q: q["em0"])
        if isinstance(key, tuple) and key[0] == "auto":
            part = 0
            for a, b in zip(grp, grp[1:]):
                part += b["em0"] > 1.35 * a["em0"]
                if part: b["g"] = (*key, part)
    for key in {pl["g"] for pl in plans} - {"fixed"}:
        grp = [pl for pl in plans if pl["g"] == key]
        if isinstance(key, tuple) and key[0] == "auto" and not any(pl["p"].get("s") for pl in grp):
            med = float(np.median([pl["em0"] for pl in grp]))     # 줄마다 조금씩 다르게 잰 크기를 하나로 맞춘다
            for pl in grp: pl["em0"] = med
        ems = {id(pl): fit(pl, pl["em0"]) for pl in grp}
        em = min((ems[id(pl)] for pl in grp if not pl["tight"]), default=None)   # 유난히 긴 문단 하나 때문에 전체가 작아지지 않게
        for pl in grp: pl["em"] = ems[id(pl)] if (pl["tight"] or em is None) else em
    # 3) 써넣기
    for pl in plans:
        p, ls, slots, em0, em, align = pl["p"], pl["ls"], pl["slots"], pl["em0"], pl["em"], pl["align"]
        lines, widths, fits = layout(p["en"], em, slots, ls, p.get("b", False))
        color = tuple(p["color"]) if p.get("color") else text_color(orig, ls[0], ls[0]["bg"])
        if record is not None:
            record["paras"].append({"para": pidx[id(p)], "em": round(float(em), 2), "em0": float(em0), "align": align, "fits": fits,
                                    "color": color, "text": lines, "widths": widths, "x": [round(sl["x"], 1) for sl in slots], "w": [round(sl["w"], 1) for sl in slots],
                                    "lines": [{k: int(l[k]) for k in ("x0", "y0", "x1", "y1", "top", "bot")} for l in ls]})
        report.append({"y": ls[0]["y0"], "em0": round(em0, 1), "em": round(em, 1), "fits": fits, "lines": f"{len(lines)}/{len(slots)}"})
        for i, ln in enumerate(lines):
            sl = slots[min(i, len(slots) - 1)]; l = sl["l"]; base = l["bot"] - BASE_UP * em0 + (i - min(i, len(slots) - 1)) * em0 * 1.2
            off = 0 if align == "left" else l["x1"] - widths[i] - l["x0"] if align == "right" else ((l["x0"] + l["x1"]) / 2 - widths[i] / 2 - l["x0"])
            for x, runs in ln:
                cx = sl["x"] + off + x
                word = {"para": pidx[id(p)], "line": i, "y0": round(base - 0.78 * em, 1), "y1": round(base + 0.22 * em, 1), "chars": []}
                for kind, val, st, w in runs:
                    if kind == "text":      # 글자마다 가로 범위 (같은 글꼴로 잰 값이라 그려진 위치와 같다)
                        word["chars"] += [[ch, round(cx + st["f"].getlength(val[:k]), 1), round(cx + st["f"].getlength(val[:k + 1]), 1)] for k, ch in enumerate(val)]
                    elif kind == "math":    # 수식 조각은 한 덩어리로
                        word["chars"].append([val, round(cx, 1), round(cx + w, 1)])
                    else:                   # 원본에서 옮겨 온 조각: 원본의 몇 번째 줄, 어느 가로 구간이었는지도 남긴다
                        word["chars"].append(["\ufffc", round(cx, 1), round(cx + w, 1), *val])
                    col = (255, 0, 0) if st.get("r") else color
                    if kind == "patch":
                        k, a, b = val; s = ls[k]; h0, h1 = max(0, s["y0"] - px(3)), min(orig.shape[0], s["y1"] + px(3))
                        dy = l["bot"] - s["bot"]; X = int(round(cx))
                        t, u = max(0, -(h0 + dy)), max(0, -X)         # 화면 밖으로 나가는 부분은 잘라낸다
                        patch = orig[h0:h1, a:b][t:max(t, orig.shape[0] - h0 - dy), u:max(u, orig.shape[1] - X)]
                        arr = np.array(pil); arr[h0 + dy + t:h0 + dy + t + patch.shape[0], X + u:X + u + patch.shape[1]] = patch[:, :, ::-1]
                        pil = Image.fromarray(arr); draw = ImageDraw.Draw(pil)
                    else:
                        f = st["f"]; dy = 0
                        if kind == "math" and st["lvl"]: dy = em * (0.22 if st["lvl"] < 0 else -0.38)
                        draw.text((cx, base + dy), val, font=f, fill=col, anchor="ls")
                    cx += w
                if record is not None and word["chars"]: record["words"].append(word)
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR), report

if __name__ == "__main__":
    pages, work, specfile, outdir = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
    import builds
    outdir.mkdir(exist_ok=True); spec, partial = builds.expand(json.load(open(specfile, encoding="utf-8")), pages, work)
    only = sys.argv[5:]
    kodir = outdir.parent / "pages_ko"; kodir.mkdir(exist_ok=True)
    names = [f.stem for f in sorted(pages.glob("page_*.png"))]
    if not only:             # 페이지를 다시 나눴거나 번역 사양에서 빠진 페이지의 지난 화면은 지운다 (페이지를 골라 부르면 사양에 그 페이지만 있다)
        for old in list(kodir.glob("page_*.png")) + list(outdir.glob("page_*.png")):
            if old.stem not in (names if old.parent == kodir else spec): old.unlink()
        if any(n in spec for n in names): (outdir / "none.json").unlink(missing_ok=True)
        else: (outdir / "none.json").write_text("[]", encoding="utf-8")       # 바꿀 글이 하나도 없는 영상: 이 단계가 끝났다는 표시
    for name in names:
        if only and name not in only: continue
        img = clean_ink(cv2.imread(str(pages / f"{name}.png")))
        cv2.imwrite(str(kodir / f"{name}.png"), img)    # 페이지를 알아볼 때 쓰는 화면이라 번역할 글이 없는 페이지도 만든다
        if name not in spec:
            print(name, "번역할 글이 없음 (영상에서 원래 화면을 그대로 보인다)"); continue
        sp, lj = spec[name], json.load(open(work / f"{name}.json", encoding="utf-8"))
        res, rep = render_page(img, lj, sp["paras"], sp.get("right", 765))
        cv2.imwrite(str(outdir / f"{name}.png"), res)
        bad = [r for r in rep if not r["fits"]]
        print(name, f"({partial[name]}에서 가져옴)" if name in partial else "", f"{len(rep)}문단", "넘침:", bad if bad else "없음", "| 줄인 문단:", [(r["y"], r["em0"], r["em"]) for r in rep if r["em"] < r["em0"] - 0.1])
