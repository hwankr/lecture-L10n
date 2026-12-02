"""
2번 과제 2단계: 번역 사양(screen_spec.json)에 따라 한국어 줄을 지우고 같은 자리에 영어를 써넣는다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\screen\\render_en.py pages lines screen_spec.json pages_en

결과: pages_en\\ (영어로 바꾼 화면), pages_ko\\ (남은 필기를 지운 한국어 화면)

screen_spec.json 형식: 페이지마다 문단 목록. 문단 하나는
    lines  이 문단이 차지하는 줄. 줄의 세로 위치(y) 또는 [x0, y0, x1, y1] 상자
    en     써넣을 영어. $X$ 수식 기울임, _ ^ 아래·위 첨자, {r}..{/r} 빨강, {b}..{/b} 굵게,
           {@k:x0-x1} 원본 k번째 줄의 x0~x1 구간 픽셀을 그대로 옮김 (수식 보존용)
    b, s, align, w, right, extra, g, x0  굵게, 글자 크기, 정렬, 폭, 오른쪽 한계, 추가 줄, 크기 묶음, 시작 x
"""
import json, re, sys
from pathlib import Path
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont

# 글꼴: 원본 슬라이드(맑은 고딕, Cambria Math)에 가까운 것부터 찾는다. 없으면 다음 후보를 쓴다.
def _first(*paths):
    return next((q for q in paths if Path(q).exists()), paths[-1])

_W, _L = "C:/Windows/Fonts/", "/usr/share/fonts/"
FONTS = {
    "sans": _first(_W + "malgun.ttf", _L + "opentype/noto/NotoSansCJK-Regular.ttc", _W + "arial.ttf", _L + "truetype/liberation/LiberationSans-Regular.ttf"),
    "sansb": _first(_W + "malgunbd.ttf", _L + "opentype/noto/NotoSansCJK-Bold.ttc", _W + "arialbd.ttf", _L + "truetype/liberation/LiberationSans-Bold.ttf"),
    "math": _first(_W + "cambriai.ttf", _W + "timesi.ttf", _L + "truetype/liberation/LiberationSerif-Italic.ttf"),
    "mathup": _first(_W + "cambria.ttc", _W + "times.ttf", _L + "truetype/liberation/LiberationSerif-Regular.ttf"),
}
EM_PER_BODY = 0.98     # 한글 몸통 높이 → 글자 크기(em) 환산
BASE_UP = 0.11         # 한글 아래 끝에서 라틴 기준선까지 (em 비율)
_cache = {}
def font(kind, size):
    key = (kind, round(size * 2))
    if key not in _cache: _cache[key] = ImageFont.truetype(FONTS[kind], max(4, round(size * 2) / 2))
    return _cache[key]

def text_mask(img, bg, thr=60):
    d = np.abs(img.astype(np.int32) - np.array(bg, np.int32)).sum(axis=2)
    return d > thr

def bg_color(img, x0, y0, x1, y1):
    """상자 둘레 2픽셀 띠의 중앙값 = 배경색."""
    H, W = img.shape[:2]
    X0, Y0, X1, Y1 = max(0, x0 - 3), max(0, y0 - 3), min(W, x1 + 3), min(H, y1 + 3)
    ring = np.concatenate([img[Y0:Y0 + 2, X0:X1].reshape(-1, 3), img[Y1 - 2:Y1, X0:X1].reshape(-1, 3),
                           img[Y0:Y1, X0:X0 + 2].reshape(-1, 3), img[Y0:Y1, X1 - 2:X1].reshape(-1, 3)])
    return np.median(ring, axis=0), float(ring.std(axis=0).max())

def tighten(img, line):
    """Tesseract 줄 상자를 실제 글자 픽셀에 맞춰 조인다. 몸통 위/아래(top,bot)와 전체 범위(y0,y1)."""
    x0, x1 = line["x0"], line["x1"]; cy = (line["y0"] + line["y1"]) // 2
    Y0, Y1 = max(0, line["y0"] - 4), min(img.shape[0], line["y1"] + 4)
    bg, _ = bg_color(img, x0, line["y0"], x1, line["y1"])
    m = text_mask(img[Y0:Y1, x0:x1 + 1], bg)
    cnt = m.sum(axis=1); dense = cnt[cnt > 0]
    rows = cnt >= (max(2, 0.08 * np.median(dense)) if len(dense) else 1)   # 쉼표 꼬리처럼 듬성한 행은 줄 사이로 본다
    c = min(max(cy - Y0, 0), len(rows) - 1)
    if not rows[c]:
        idx = np.where(rows)[0]
        if len(idx) == 0: return dict(line, top=line["y0"], bot=line["y1"])
        c = idx[np.argmin(abs(idx - c))]
    a = b = c; lo, hi = max(0, line["y0"] - 2 - Y0), min(len(rows) - 1, line["y1"] + 1 - Y0)   # 이웃 줄로 번지지 않게 상자 근처로 제한
    while a > lo and rows[a - 1]: a -= 1
    while b < hi and rows[b + 1]: b += 1
    # 상자 바로 옆(4픽셀 이내)에 붙어 있는 글자도 같은 줄이다 (OCR이 줄 첫 글자를 빼먹는 경우)
    band = text_mask(img[Y0 + a:Y0 + b + 1, :], bg).any(axis=0)
    def grow(x, step):
        gap, start = 0, x
        while 0 <= x + step < img.shape[1] and gap <= 4 and abs(x - start) < 12:   # 최대 12픽셀까지만 (배경 그림을 따라가지 않게)
            x += step; gap = 0 if band[x] else gap + 1
        return x - step * gap
    nx0, nx1 = grow(x0, -1), grow(x1, 1)
    if (nx0, nx1) != (x0, x1):
        x0, x1 = nx0, nx1; m = text_mask(img[Y0:Y1, x0:x1 + 1], bg)
    sub = m[a:b + 1]; cols = np.where(sub.any(axis=0))[0]
    tops = np.array([np.argmax(sub[:, k]) for k in cols]); bots = np.array([sub.shape[0] - 1 - np.argmax(sub[::-1, k]) for k in cols])
    return dict(line, y0=Y0 + a, y1=Y0 + b + 1, top=Y0 + a + int(np.percentile(tops, 6)), bot=Y0 + a + int(np.percentile(bots, 94)) + 1,
                x0=x0 + int(cols.min()), x1=x0 + int(cols.max()) + 1)

def text_color(img, l, bg):
    crop = img[l["y0"]:l["y1"], l["x0"]:l["x1"]].reshape(-1, 3).astype(np.int32)
    d = np.abs(crop - np.array(bg, np.int32)).sum(axis=1)
    sel = crop[d >= np.percentile(d, 92)]
    return tuple(int(v) for v in np.median(sel, axis=0)[::-1])   # RGB

def clean_ink(img):
    """뽑은 화면에 남아 있는 파란 펜 필기를 지운다 (파란 바탕 표지는 건드리지 않음)."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV); m = cv2.inRange(hsv, (100, 90, 150), (130, 255, 255))   # 펜은 밝은 파랑, 슬라이드의 남색 글머리 기호는 어두워서 제외
    navy = cv2.inRange(hsv, (100, 90, 0), (130, 255, 149))
    m = m & cv2.bitwise_not(cv2.dilate(navy, np.ones((7, 7), np.uint8)))
    if (m > 0).mean() > 0.05 or not m.any(): return img
    return cv2.inpaint(img, cv2.dilate(m, np.ones((5, 5), np.uint8)), 3, cv2.INPAINT_TELEA)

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
        elif part.startswith("{@"):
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
                f = font("math" if re.match(r"[A-Za-zͰ-Ͽ]", pc) and pc not in UPRIGHT else "mathup", size)
                pw = f.getlength(pc); out.append(("math", pc, dict(st, f=f), pw)); w += pw
            continue
        f = font("sansb" if st.get("b") else "sans", em); pw = f.getlength(val); out.append((kind, val, dict(st, f=f), pw)); w += pw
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
       record["paras"] = 문단마다 지운 한국어 줄 상자, record["words"] = 써넣은 영어 단어마다 글자별 가로 범위."""
    orig = img.copy(); out = img.copy(); report = []
    pidx = {id(p): k for k, p in enumerate(spec)}
    if record is not None: record["paras"], record["words"] = [], []
    def find(y):
        c = [l for l in lines_json if l["y0"] - 2 <= y <= l["y1"] + 2]
        if not c: return None
        return min(c, key=lambda l: (abs((l["y0"] + l["y1"]) / 2 - y) > 4, -(l["x1"] - l["x0"])))   # 같은 높이면 가장 긴 줄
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
    for p, ls in paras:
        for l in ls:
            x0, y0, x1, y1 = l["x0"] - 2, l["y0"] - 2, l["x1"] + 2, l["y1"] + 4
            bg, var = bg_color(orig, x0, y0, x1, y1); l["bg"] = bg
            if var < 12: out[y0:y1, x0:x1] = bg
            else:
                m = np.zeros(out.shape[:2], np.uint8)
                m[y0:y1, x0:x1] = cv2.dilate(text_mask(orig[y0:y1, x0:x1], bg, 45).astype(np.uint8) * 255, np.ones((3, 3), np.uint8))
                out[:] = cv2.inpaint(out, m, 4, cv2.INPAINT_TELEA)
    # 2) 글자 크기 정하기: 줄 수 안에 들어갈 때까지 줄이고, 같은 수준의 문단끼리는 가장 작은 크기로 통일
    pil = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB)); draw = ImageDraw.Draw(pil)
    plans = []
    for p, ls in paras:
        if not p.get("en"): continue
        body = float(np.median([l["bot"] - l["top"] for l in ls]))
        em0 = p.get("s") or body * EM_PER_BODY
        right = p.get("right", right_default); align = p.get("align", "left")
        slots = [{"x": l["x0"], "w": (right - l["x0"]) if align == "left" else p.get("w", l["x1"] - l["x0"] + 40), "l": l} for l in ls]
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
    # 묶음(g)이 지정되지 않은 문단은 들여쓰기(시작 x)가 같은 것끼리 묶는다
    auto = sorted((pl for pl in plans if pl["g"] is None), key=lambda q: q["ls"][0]["x0"])
    cid, prev = 0, None
    for pl in auto:
        x0 = pl["ls"][0]["x0"]
        if prev is not None and x0 - prev > 5: cid += 1
        pl["g"] = ("auto", cid, pl["align"], bool(pl["p"].get("b"))); prev = x0
    for key in {pl["g"] for pl in plans}:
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
        if record is not None:
            record["paras"].append({"para": pidx[id(p)], "em": round(float(em), 2),
                                    "lines": [{k: int(l[k]) for k in ("x0", "y0", "x1", "y1", "top", "bot")} for l in ls]})
        color = tuple(p["color"]) if p.get("color") else text_color(orig, ls[0], ls[0]["bg"])
        report.append({"y": ls[0]["y0"], "em0": round(em0, 1), "em": round(em, 1), "fits": fits, "lines": f"{len(lines)}/{len(slots)}"})
        for i, ln in enumerate(lines):
            sl = slots[min(i, len(slots) - 1)]; l = sl["l"]; base = l["bot"] - BASE_UP * em0 + (i - min(i, len(slots) - 1)) * em0 * 1.2
            off = 0 if align == "left" else ((l["x0"] + l["x1"]) / 2 - widths[i] / 2 - l["x0"])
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
                        k, a, b = val; s = ls[k]; h0, h1 = s["y0"] - 3, s["y1"] + 3
                        patch = orig[h0:h1, a:b]; dy = l["bot"] - s["bot"]
                        arr = np.array(pil); X = int(round(cx)); arr[h0 + dy:h1 + dy, X:X + (b - a)] = cv2.cvtColor(patch, cv2.COLOR_BGR2RGB)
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
    outdir.mkdir(exist_ok=True); spec = json.load(open(specfile, encoding="utf-8"))
    only = sys.argv[5:]
    for name, sp in spec.items():
        if only and name not in only: continue
        img = clean_ink(cv2.imread(str(pages / f"{name}.png"))); lj = json.load(open(work / f"{name}.json", encoding="utf-8"))
        kodir = outdir.parent / "pages_ko"; kodir.mkdir(exist_ok=True); cv2.imwrite(str(kodir / f"{name}.png"), img)
        res, rep = render_page(img, lj, sp["paras"], sp.get("right", 765))
        cv2.imwrite(str(outdir / f"{name}.png"), res)
        bad = [r for r in rep if not r["fits"]]
        print(name, f"{len(rep)}문단", "넘침:", bad if bad else "없음", "| 줄인 문단:", [(r["y"], r["em0"], r["em"]) for r in rep if r["em"] < r["em0"] - 0.1])
