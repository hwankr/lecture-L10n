"""
글머리표가 하나씩 나타나는 슬라이드 다루기. (extract_pages.py, detect_lines.py, render_en.py 등이 함께 쓴다)

영상만 보고 페이지를 나누면 글머리표가 하나 나타날 때마다 새 페이지가 된다. 이런 페이지들을 저마다 번역하면 요금이 여러 번 들고 문장도 달라진다.
그래서 다 나타난 페이지(full) 하나만 번역하고, 덜 나타난 페이지(part)에는 그 가운데 화면에 이미 보이는 문단만 같은 자리, 같은 크기로 써넣는다.

pages\\builds.json: {"page_03": "page_05", "page_04": "page_05"}   덜 나타난 페이지 → 다 나타난 페이지
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

import view

DIFF = 50        # 색이 이만큼 넘게 다르면 다른 픽셀


def imread_any(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


# ---------- 찾기 ----------

def grows_into(part, full):
    """part에 무엇인가가 더 나타나면 full이 되는지: 달라진 곳은 모두 part에서 비어 있던 자리여야 한다."""
    small = view.box(3)
    diff = cv2.morphologyEx((cv2.absdiff(part, full).max(axis=2) > DIFF).astype(np.uint8), cv2.MORPH_CLOSE, small) > 0
    if diff.sum() < view.area(4 * view.NEW_PX): return False
    gray, size = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY), view.box(5)
    empty = (cv2.dilate(gray, size).astype(np.int16) - cv2.erode(gray, size)) < 25
    if (diff & ~empty).sum() > view.area(40): return False       # 있던 글자가 바뀌었으면 (1단계 → 2단계) 다른 슬라이드다
    left = ~empty & ~(cv2.dilate(diff.astype(np.uint8), view.box(9)) > 0)       # part에 있던 글자와 그림은 그대로 남아 있어야 한다
    return bool(left.sum() >= view.area(4 * view.NEW_PX))


def looks_same(a, b):
    """마우스 커서나 슬라이드 쇼의 옅은 단추만 다른, 사실상 같은 슬라이드인지. (실측: 같은 슬라이드 20픽셀 이하, 글머리표 한 줄이 더 나타나면 200픽셀 이상)"""
    a, b = (cv2.resize(p, view.SMALL, interpolation=cv2.INTER_AREA) for p in (a, b))
    return int((cv2.absdiff(a, b).max(axis=2) > DIFF).sum()) < 40


def find_builds(pages, order):
    """이어서 나온 페이지들 가운데 앞의 것에 무엇인가가 더 나타나 뒤의 것이 된 짝을 찾는다: {덜 나타난 페이지: 다 나타난 페이지}
    사실상 같은 슬라이드가 두 페이지로 나뉜 것도 한쪽만 번역하도록 짝으로 친다.
    pages: {번호: 화면}, order: 영상에 나온 순서대로의 번호 (같은 페이지가 여러 번 나올 수 있다)"""
    into = {}
    for a, b in dict.fromkeys(zip(order, order[1:])):
        if a != b and looks_same(pages[a], pages[b]):
            if a not in into and into.get(b) != a: into[a] = b
            continue
        for part, full in ((a, b), (b, a)):      # 앞으로 돌아가며 하나씩 사라지는 경우도 있다
            if part != full and part not in into and grows_into(pages[part], pages[full]): into[part] = full
    last = {}
    for no in into:
        full, seen = into[no], {no}
        while full in into and full not in seen:
            seen.add(full); full = into[full]
        if full != no: last[no] = full
    return last


# ---------- 쓰기 ----------

def load(folder="pages"):
    """{덜 나타난 페이지: 다 나타난 페이지}. 없으면 빈 것."""
    try:
        return json.loads((Path(folder) / "builds.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def shown(part, full, l):
    """다 나타난 화면(full)의 이 줄이 덜 나타난 화면(part)에도 있는지."""
    x0, y0 = max(0, l["x0"]), max(0, l["y0"])
    a, b = part[y0:l["y1"], x0:l["x1"]].astype(np.int16), full[y0:l["y1"], x0:l["x1"]].astype(np.int16)
    if not b.size: return False
    ink = np.abs(b - np.median(b.reshape(-1, 3), axis=0)).max(axis=2) > DIFF
    if not ink.any(): return False
    fits = (np.abs(a - b).max(axis=2) < DIFF) & ink
    if fits.sum() <= 0.7 * ink.sum(): return False
    cols, kept = ink.sum(axis=0), fits.sum(axis=0)       # 한 글자만 다른 줄(1단계와 2단계)도 가려내게, 떨어져 있는 글자마다 본다
    edge = np.flatnonzero(np.diff(np.r_[0, cols > 0, 0].astype(int)))
    return all(kept[s:e].sum() > 0.5 * cols[s:e].sum() for s, e in zip(edge[::2], edge[1::2]) if cols[s:e].sum() >= view.area(12))


def shown_lines(part, full, lines):
    return [l for l in lines if shown(part, full, l)]


def expand(spec, pages="pages", lines="work/lines"):
    """번역 사양에 덜 나타난 페이지들을 더한다: 다 나타난 페이지의 문단 가운데 줄이 모두 보이는 것. 글자 크기도 다 나타난 페이지의 것을 쓴다.
    돌려주는 값: (더한 사양, {덜 나타난 페이지: 다 나타난 페이지})"""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "screen"))
    import render_en
    out, used, made = dict(spec), {}, {}
    for name, full in sorted(load(pages).items()):
        if name in spec or full not in spec or not (Path(pages) / f"{name}.png").exists(): continue
        whole = imread_any(Path(pages) / f"{full}.png")
        if full not in made:
            made[full] = {}
            render_en.render_page(whole, json.loads((Path(lines) / f"{full}.json").read_text(encoding="utf-8")),
                                  spec[full]["paras"], spec[full].get("right", 765), made[full])
        size, part, paras = {q["para"]: q for q in made[full]["paras"]}, imread_any(Path(pages) / f"{name}.png"), []
        for k, p in enumerate(spec[full]["paras"]):
            if k not in size: continue
            if all(shown(part, whole, l) for l in size[k]["lines"]):
                paras.append(dict(p, s=size[k]["em0"], em=size[k]["em"]))
        out[name], used[name] = dict(spec[full], paras=paras), full
    return {n: out[n] for n in sorted(out)}, used
