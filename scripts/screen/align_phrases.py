"""
대응표 만들기: 한국어 화면의 구(단어 묶음)와 영문 화면의 구를 짝짓고, 양쪽 화면에서의 위치를 기록한다.
(4/4 미팅 2번의 둘째 단계. 한글 단어에 친 필기를 영문 화면의 맞는 단어 자리로 옮기기 위한 표)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\screen\\align_phrases.py
    python ..\\..\\scripts\\screen\\align_phrases.py page_02          특정 페이지만

필요한 것: pages\\, work\\lines\\, screen_spec.json (render_en.py와 같은 입력), align_spec.json (짝 목록. make_pairs.py로 만들거나 직접 적는다)
    있으면 함께 쓰는 것: prepared_en\\ (기록한 위치가 이 화면과 같은지 확인), ink\\events.json (필기가 어느 짝 위에 있는지 확인)

align_spec.json 형식: 페이지마다 문단 목록. 문단 하나는
    lines  screen_spec.json의 그 문단과 같은 값 (어느 문단인지 가리킨다)
    ko     화면에 보이는 한국어를 줄마다 그대로 적은 것 (띄어쓰기 포함. 단어 중간에서 줄이 바뀌면 거기서 끊어 적는다)
           영문 화면으로 그대로 옮겨 간 수식 조각(screen_spec.json의 {@k:a-b})은 왼쪽부터 {F1}, {F2}, ... 로 적는다
    pairs  [한국어 구, 영어 구] 목록. 띄어쓰기는 무시하고 찾는다. 같은 글자가 여러 번 나오면 앞에서부터, 아직 안 쓴 곳을 쓴다
           수식 조각 {F1}은 적지 않아도 양쪽 위치를 자동으로 짝짓는다

결과 (align\\ 폴더):
    page_XX.json         짝마다 한국어 화면에서의 상자와 영문 화면에서의 상자 [x0, y0, x1, y1] (줄이 바뀌면 상자가 여러 개)
    page_XX.csv          같은 내용을 표로
    page_XX_strokes.csv  필기 획마다 그 아래의 한국어 구와 옮겨 갈 영어 구 (ink\\events.json이 있을 때)
    check\\page_XX.jpg    확인용 그림: 위는 한국어 화면, 아래는 영문 화면. 같은 번호·같은 색이 한 짝

위치를 얻는 방법:
    영어    render_en.py가 써넣으면서 글자마다 기록한 가로 범위 (그려진 위치 그대로)
    한국어  줄의 글자 덩어리들을 단어 수만큼 묶는다. 묶음의 폭이 글꼴로 잰 단어 폭과 잘 맞고 넓은 빈틈에서 끊기는 나눔을 고른다.
            단어 안에서는 글꼴의 글자 폭 비율로 나눈다
            수식 조각은 screen_spec.json에 적힌 가로 구간을 그대로 쓰고, 그 사이의 글자들만 위 방법으로 나눈다
"""
import argparse
import base64
import csv
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
import builds         # noqa: E402
import render_en      # noqa: E402
import view           # noqa: E402
from view import px   # noqa: E402

MOVE_KINDS = ("ko", "mixed")   # ink_events.py의 분류 중 영문 화면에서 옮길 대상
FIT_WARN = 0.5                 # 단어 폭이 글꼴로 잰 폭과 이 비율 넘게 다르면 단어 나누기를 확인하라고 알린다
GAP_BONUS = 0.3                # 단어를 나눌 때 넓은 빈틈에서 끊는 쪽을 얼마나 쳐 줄지 (단어 폭이 맞는 정도와 견주는 값)
FAR_PX, FAR_FRAC = px(20), 0.6     # 획의 이 비율 넘게가 짝의 한국어 글자에서 FAR_PX보다 멀면, 글자에 한 표시가 아니라 그 위를 지나간 그림·글씨로 본다 (밑줄은 빼고)
BIG_CIRCLE = 5                     # 감싼 줄들의 높이보다 이만큼 넘게 큰 동그라미는 글자를 감싼 것으로 보지 않는다
BARELY = 0.3                       # 구의 이만큼도 감싸지 못했으면 그 구에 친 동그라미인지 알 수 없다
TORN = 12                          # 겹친 필기 때문에 이보다 많은 조각으로 끊긴 (가장 큰 조각이 절반도 안 되는) 획은 옮기지 않는다 (시험한 다섯 강의에서 밑줄이 아닌 획 가운데 잘 옮겨진 것은 많아야 10조각)
PALETTE = [(40, 40, 220), (0, 140, 255), (0, 170, 0), (200, 120, 0), (170, 0, 170), (0, 150, 150),
           (90, 60, 200), (30, 110, 200), (60, 160, 90), (200, 80, 80), (150, 60, 120), (100, 130, 30)]   # BGR
PH = re.compile(r"\{F(\d+)\}")


class AlignError(Exception):
    """짝 목록이 화면과 맞지 않는다."""


def imread_any(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def encode(text):
    """{F1} 같은 수식 조각 표시를 한 글자로 바꾼다 (글자 단위로 찾을 수 있게)."""
    return PH.sub(lambda m: chr(0xE000 + int(m.group(1))), text)


def decode(text):
    return re.sub("[-]", lambda m: "{F%d}" % (ord(m.group(0)) - 0xE000), text)


def split_words(img, line, tokens, xa=None, xb=None):
    """줄(또는 줄의 xa~xb 구간)을 단어 상자로 나눈다.
    글자 덩어리들을 단어 수만큼의 묶음으로 나누되, 묶음의 폭이 글꼴로 잰 단어 폭과 가장 잘 맞고 넓은 빈틈에서 끊기는 나눔을 고른다.
    (가장 넓은 빈틈만 고르면, 기울어진 수식 글자 옆의 좁은 띄어쓰기를 놓치고 한글 글자 사이의 넓은 틈에서 끊는다.)
    돌려주는 값: 단어마다 (x0, x1), 여유(끊은 곳의 가장 좁은 빈틈 - 안 끊은 곳의 가장 넓은 빈틈), 폭 어긋남(글꼴로 잰 폭 대비 가장 큰 차이)"""
    y0, y1 = line["y0"], line["y1"]
    x0, x1 = line["x0"] if xa is None else xa, line["x1"] if xb is None else xb
    bg, _ = render_en.bg_color(img, line["x0"], y0, line["x1"], y1)
    col = render_en.text_mask(img[y0:y1, x0:x1], bg).any(axis=0)
    runs, start = [], None
    for i, v in enumerate(col):
        if v and start is None: start = i
        if not v and start is not None:
            runs.append((start, i)); start = None
    if start is not None: runs.append((start, len(col)))
    n, m = len(tokens), len(runs)
    if m < n:
        raise AlignError(f"화면에서 글자 덩어리를 {m}개만 찾았는데 적어 둔 단어는 {n}개: {' '.join(tokens)}")
    f = render_en.font("sans", 20)
    exp = np.array([max(1.0, f.getlength(t)) for t in tokens])
    scale = (runs[-1][1] - runs[0][0]) / (exp.sum() + (n - 1) * f.getlength(" "))
    cuts = None
    for _ in range(2):                 # 두 번째는 첫 결과로 글자 크기 비율을 다시 재서 나눈다
        want = exp * scale
        best = np.full((n + 1, m + 1), np.inf); back = np.zeros((n + 1, m + 1), int)
        best[0, 0] = 0.0
        for j in range(1, n + 1):
            for b in range(j, m - (n - j) + 1):
                for a in range(j - 1, b):
                    if not np.isfinite(best[j - 1, a]): continue
                    width = runs[b - 1][1] - runs[a][0]
                    cost = best[j - 1, a] + ((width - want[j - 1]) / (want[j - 1] + px(6))) ** 2
                    if b < m:          # 넓은 빈틈에서 끊을수록 좋다
                        cost -= GAP_BONUS * min(runs[b][0] - runs[b - 1][1], px(12)) / px(12)
                    if cost < best[j, b]:
                        best[j, b], back[j, b] = cost, a
        cuts, b = [], m
        for j in range(n, 0, -1):
            cuts.append((back[j, b], b)); b = back[j, b]
        cuts.reverse()
        words = [(x0 + runs[a][0], x0 + runs[b - 1][1]) for a, b in cuts]
        act = np.array([q - p for p, q in words], float)
        scale = act.sum() / exp.sum()
    want = exp * scale
    fit = float(np.max(np.abs(act - want) / (want + px(6))))
    ends = {b for _, b in cuts[:-1]}
    cut_gaps = [runs[k][0] - runs[k - 1][1] for k in range(1, m) if k in ends]
    kept_gaps = [runs[k][0] - runs[k - 1][1] for k in range(1, m) if k not in ends]
    margin = (min(cut_gaps) if cut_gaps else 99) - (max(kept_gaps) if kept_gaps else 0)
    return words, margin, fit


def ko_chars(img, lines, texts, patches=()):
    """한국어 문단의 글자마다 위치: [{"ch", "x0", "x1", "line"}], 단어 상자 목록, 단어 나누기 여유(픽셀), 폭 어긋남.
    patches = [(번호, 줄, x0, x1)]: 수식 조각. 적힌 글에서는 {F번호}이고, 위치는 여기 적힌 구간을 그대로 쓴다."""
    f = render_en.font("sans", 20)
    chars, words, margin, fit = [], [], 99, 0.0
    for li, (line, text) in enumerate(zip(lines, texts)):
        here = sorted((a, b, n) for n, k, a, b in patches if k == li)
        parts = re.split(r"(\{F\d+\})", text)
        named = [int(PH.fullmatch(p).group(1)) for p in parts[1::2]]
        if named != [n for _, _, n in here]:
            raise AlignError(f"{li + 1}번째 줄의 수식 조각은 {['{F%d}' % n for _, _, n in here]}인데 적힌 것은 {['{F%d}' % n for n in named]}")
        edges = [line["x0"]] + [v for a, b, _ in here for v in (a, b)] + [line["x1"]]
        for s, stretch in enumerate(parts[0::2]):          # 수식 조각 사이의 글자들
            tokens = stretch.split()
            if tokens:
                boxes, m, ft = split_words(img, line, tokens, edges[2 * s], edges[2 * s + 1])
                margin, fit = min(margin, m), max(fit, ft)
                for tok, (a, b) in zip(tokens, boxes):
                    words.append({"text": tok, "line": li, "box": [a, line["y0"], b, line["y1"]]})
                    total = f.getlength(tok) or 1.0
                    for k, ch in enumerate(tok):
                        chars.append({"ch": ch, "line": li, "x0": a + (b - a) * f.getlength(tok[:k]) / total, "x1": a + (b - a) * f.getlength(tok[:k + 1]) / total})
            if s < len(here):
                a, b, n = here[s]
                words.append({"text": "{F%d}" % n, "line": li, "box": [a, line["y0"], b, line["y1"]]})
                chars.append({"ch": chr(0xE000 + n), "line": li, "x0": a, "x1": b})
    return chars, words, margin, fit


def page_paras(sp, record):
    """render_en.py의 기록에서 문단마다: 지운 한국어 줄 상자, 수식 조각, 써넣은 영어 글자의 위치, 영어 문장."""
    out = []
    for rp in record["paras"]:
        pi = rp["para"]; p = sp["paras"][pi]
        found = sorted({tuple(int(v) for v in m) for m in re.findall(r"\{@(\d+):(\d+)-(\d+)\}", p.get("en", ""))})
        patches = [(n + 1, k, a, b) for n, (k, a, b) in enumerate(found)]
        number = {(k, a, b): n for n, k, a, b in patches}
        chars, words, placed = [], [], []
        for w in record["words"]:
            if w["para"] != pi: continue
            text = ""
            for ent in w["chars"]:
                val, a, b = ent[0], ent[1], ent[2]
                if len(ent) > 3: val = chr(0xE000 + number[tuple(ent[3:6])])     # 원본에서 옮겨 온 수식 조각
                n = max(1, len(val))
                for k, ch in enumerate(val):   # 수식 조각처럼 한 덩어리로 기록된 것은 글자 수로 고르게 나눈다
                    chars.append({"ch": ch, "line": w["line"], "x0": a + (b - a) * k / n, "x1": a + (b - a) * (k + 1) / n, "y0": w["y0"], "y1": w["y1"]})
                text += val
            words.append(text)
            if text: placed.append({"text": decode(text), "line": w["line"], "box": boxes_of(chars[-len(text):], None)[0]})
        out.append({"para": pi, "lines": p["lines"], "ko_lines": rp["lines"], "patches": patches, "en_chars": chars, "en_words": placed, "en": decode(" ".join(words))})
    return out


def find(chars, used, phrase):
    """글자 목록에서 구를 찾는다(띄어쓰기 무시, 아직 안 쓴 첫 자리). 돌려주는 값: (시작, 길이, 쓸 수 있는 자리 수) 또는 None"""
    key = re.sub(r"\s+", "", encode(phrase))
    text, start, hits = "".join(c["ch"] for c in chars), 0, []
    while key:
        k = text.find(key, start)
        if k < 0: break
        if not any(used[k:k + len(key)]): hits.append(k)
        start = k + 1
    return (hits[0], len(key), len(hits)) if hits else None


def boxes_of(span, ys):
    """글자들을 줄마다 묶어 상자로. ys(줄 번호) → (y0, y1), 없으면 글자에 적힌 y를 쓴다."""
    out = []
    for li in sorted({c["line"] for c in span}):
        cs = [c for c in span if c["line"] == li]
        y0, y1 = ys[li] if ys else (min(c["y0"] for c in cs), max(c["y1"] for c in cs))
        out.append([int(round(min(c["x0"] for c in cs))), int(round(y0)), int(round(max(c["x1"] for c in cs))), int(round(y1))])
    return out


def leftovers(chars, used):
    """짝에 들어가지 않은 글자를 이어진 것끼리 묶어 돌려준다."""
    out, cur = [], ""
    for c, u in zip(chars, used):
        if u:
            if cur: out.append(cur); cur = ""
        else: cur += c["ch"]
    if cur: out.append(cur)
    return [decode(v) for v in out]


def add_originals(kc, ku, ec, spans, pairs, add, ko_text, en_text):
    """"응용 계층(application layer)"처럼 한국어 뒤 괄호에 적힌 원어는 영어 문장에서 한 번만 쓰이므로 짝 목록에 없다. 그 위의 필기도 옮길 수 있게 같은 영어 구에 짝짓는다.
    same_as: 같은 영어 자리를 쓰는 짝의 번호 (두 짝에 걸친 필기를 두 번 그리지 않도록)."""
    text, whole = "".join(c["ch"] for c in kc), "".join(c["ch"] for c in ec).lower()
    flat = encode(en_text); pos = [i for i, ch in enumerate(flat) if not ch.isspace()]      # 영어 글자 번호 → 띄어쓰기 있는 글에서의 자리
    if len(pos) != len(ec) or len(whole) != len(ec): return
    edge, taken = lambda i: not (0 <= i < len(flat) and flat[i].isalnum()), set()    # 낱말의 끝인지 / 이미 다른 괄호와 짝지은 자리
    for m in list(re.finditer(r"\(([A-Za-z][^()가-힣]{2,})\)", text)):
        k, word, hits = m.start(1), m.group(1), []
        if any(ku[k:m.end(1)]): continue
        for h in re.finditer("(?=" + re.escape(word.lower()) + ")", whole):      # 다른 낱말 속의 같은 글자는 빼고 (ROM과 from), 복수형은 넣는다
            z = pos[h.start() + len(word) - 1] + 1
            if edge(pos[h.start()] - 1) and (edge(z) or not word[-1].isalnum() or flat[z] in "sS" and edge(z + 1)): hits.append(h.start())
        if not hits: continue
        before = next((es for ks, es in spans if ks[0] + ks[1] == m.start()), None)      # 괄호 바로 앞 구의 영어에서 가까운 것
        far = lambda h: max(before[0] - h - len(word), h - before[0] - before[1], 0) if before else 0   # noqa: E731
        at = min(hits, key=lambda h: (far(h), h in taken, h)); taken.add(at)
        same = [p["id"] for p, (_, (e0, n)) in zip(pairs, spans) if e0 < at + len(word) and at < e0 + n]
        spaced = [re.search(r"\s*".join(map(re.escape, word)), t, re.I) for t in (ko_text, en_text)]     # 표에 적을 띄어쓰기 있는 글
        add(*(q.group(0) if q else word for q in spaced), (k, len(word), 1), (at, len(word), 1), auto=True)
        pairs[-1]["same_as"] = same


def align_para(img, info, ko_texts, pairs_in, next_id=1):
    """문단 하나의 짝 목록을 화면 위치로 바꾼다. 줄 수나 단어 수가 화면과 안 맞으면 AlignError.
    찾지 못한 짝은 건너뛰고 problems에 적는다."""
    lines = info["ko_lines"]
    if len(ko_texts) != len(lines):
        raise AlignError(f"화면의 줄은 {len(lines)}개인데 ko에 적은 줄은 {len(ko_texts)}개")
    kc, kwords, margin, fit = ko_chars(img, lines, ko_texts, info["patches"])
    ec = info["en_chars"]
    ku, eu = [False] * len(kc), [False] * len(ec)
    ys = {li: (l["y0"], l["y1"]) for li, l in enumerate(lines)}
    pairs, problems, given = [], [], []      # given: 받은 짝 가운데 화면에서 찾은 것 (나누기 전 그대로. make_pairs.py가 짝 목록에 적는다)

    spans = []          # 짝마다 (한국어 글자의 시작, 길이), (영어 글자의 시작, 길이)

    def add(ko, en, ks, es, auto=False):
        # 구 안에 양쪽이 똑같은 기호나 수식(X3, 4.2C, PDF)이 하나씩 있으면 그것끼리 먼저 짝짓는다. 그래야 X3에 친 동그라미가 "let X3 be"의 let이 아니라 X3로 간다
        k_text, e_text = ("".join(c["ch"] for c in cc[q[0]:q[0] + q[1]]) for cc, q in ((kc, ks), (ec, es)))
        if k_text == e_text and len(k_text) > 1:      # 똑같은 식인데 한쪽에서 줄이 바뀌면 (Z= / aX+bY) 줄이 바뀌는 자리에서 나눈다
            cut = next((n for n in range(1, len(k_text)) if kc[ks[0] + n]["line"] != kc[ks[0] + n - 1]["line"] or ec[es[0] + n]["line"] != ec[es[0] + n - 1]["line"]), None)
            if cut:
                for a, n in ((0, cut), (cut, len(k_text) - cut)): add(k_text[a:a + n], k_text[a:a + n], (ks[0] + a, n, 1), (es[0] + a, n, 1), auto=True)
                return
        else:
            toks = set()
            for t in re.findall(r"[A-Za-z0-9(\[|][A-Za-z0-9().,+=|\[\]]*", k_text):
                t = t.rstrip(".,"); toks |= {t, t.strip("()")}
            km, em, got = [False] * len(k_text), [False] * len(e_text), []
            for tok in sorted(toks, key=lambda t: (-len(t), t)):
                if not tok or tok.count("(") != tok.count(")") or not any(c.isalnum() for c in tok) or len(tok) >= len(k_text): continue
                i, j = k_text.find(tok), e_text.find(tok)
                if k_text.count(tok) != 1 or e_text.count(tok) != 1 or any(km[i:i + len(tok)]) or any(em[j:j + len(tok)]): continue
                if len(tok) == 1 and tok.islower() and any(q.isalpha() for q in (e_text[j - 1:j], e_text[j + 1:j + 2])): continue   # a 와 and
                km[i:i + len(tok)] = em[j:j + len(tok)] = [True] * len(tok); got.append((tok, i, j))
            # "서로 독립(independent)이면"처럼 괄호 안에 원어를 적은 것: 앞의 한국어도 그 영어를 뜻하므로, 나머지 한국어는 영어 구 전체와 짝짓는다
            gloss = [g for g in got if g[1] >= 2 and k_text[g[1] - 1] == "(" and "가" <= k_text[g[1] - 2] <= "힣" and k_text[g[1] + len(g[0]):][:1] == ")"]
            if got and all(m or not c.isalnum() for m, c in zip(em, e_text)): gloss = got      # "Uniform (균일)"처럼 영어 구가 똑같은 부분뿐이면 나머지 한국어도 그 영어를 뜻한다
            if got:
                at = len(pairs)
                for tok, i, j in got: add(tok, tok, (ks[0] + i, len(tok), 1), (es[0] + j, len(tok), 1), auto=True)
                def runs(mask, base, cc):       # 똑같은 부분을 뺀 나머지를 이어진 것끼리
                    out, cur = [], []
                    for n, m in enumerate(list(mask) + [True]):
                        if not m: cur.append(base + n); continue
                        if any(cc[c]["ch"].isalnum() for c in cur): out.append(cur)
                        cur = []
                    return out
                rk, rn = runs(km, ks[0], kc), [list(range(es[0], es[0] + es[1]))] if gloss else runs(em, es[0], ec)
                if rk and rn:
                    for used, r in ((ku, rk), (eu, rn)):
                        for q in r:
                            for c in q: used[c] = True
                    if gloss: rk = rk[:1] + [q for q in rk[1:] if sum(kc[c]["ch"].isalnum() for c in q) > 3]      # 괄호 뒤의 짧은 조사("이면")는 영어 구의 자리를 차지하지 않는다
                    spans.append(((rk[0][0], len(rk[0])), (rn[0][0], len(rn[0]))))
                    pairs.append({"id": next_id + len(pairs), "ko": ko, "en": en, "ko_boxes": [b for q in rk for b in boxes_of([kc[c] for c in q], ys)],
                                  "ko_box_lines": [li for q in rk for li in sorted({kc[c]["line"] for c in q})], "en_boxes": [b for q in rn for b in boxes_of([ec[c] for c in q], None)], "auto": True})
                    if gloss:
                        twin = [q for q in pairs[at:-1] if q["ko"] in [g[0] for g in gloss]]; pairs[-1]["same_as"] = [q["id"] for q in twin]
                        for q in twin: q["same_as"] = [pairs[-1]["id"]]
                return
        for used, (k, n, _) in ((ku, ks), (eu, es)):
            used[k:k + n] = [True] * n
        spans.append((ks[:2], es[:2]))
        kspan, espan = kc[ks[0]:ks[0] + ks[1]], ec[es[0]:es[0] + es[1]]
        pairs.append({"id": next_id + len(pairs), "ko": ko, "en": en, "ko_boxes": boxes_of(kspan, ys),
                      "ko_box_lines": sorted({c["line"] for c in kspan}), "en_boxes": boxes_of(espan, None), **({"auto": True} if auto else {})})

    for pair in pairs_in:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and all(isinstance(v, str) and v.strip() for v in pair)):
            problems.append(f"형식이 맞지 않는 짝: {pair!r}"); continue
        ko, en = pair
        ks, es = find(kc, ku, ko), find(ec, eu, en)
        if ks is None or es is None:
            side = "한국어 구" if ks is None else "영어 구"
            problems.append(f"[{ko} / {en}]: {side}를 화면 글자에서 찾지 못함 (없거나 다른 짝과 겹침)"); continue
        if ks[2] > 1 or es[2] > 1:
            problems.append(f"[{ko} / {en}]: 같은 글자가 여러 곳에 있어 첫 자리를 씀")
        add(ko, en, ks, es); given.append([ko, en])
    for n, _, _, _ in info["patches"]:            # 수식 조각은 양쪽 위치를 자동으로 짝짓는다
        tag = "{F%d}" % n
        ks, es = find(kc, ku, tag), find(ec, eu, tag)
        if ks is not None and es is not None:
            add(tag, tag, ks, es, auto=True)
    add_originals(kc, ku, ec, spans, pairs, add, " ".join(ko_texts), info["en"])
    return {"para": info["para"], "lines": info["lines"], "ko": list(ko_texts), "en": info["en"], "ko_lines": lines, "ko_words": kwords, "en_words": info.get("en_words", []),
            "word_split_margin": int(margin), "word_fit": round(fit, 2), "pairs": pairs, "given": given, "problems": problems,
            "ko_left": leftovers(kc, ku), "en_left": leftovers(ec, eu),
            "ko_cover": round(sum(ku) / max(1, len(ku)), 3), "en_cover": round(sum(eu) / max(1, len(eu)), 3)}


def draw_check(ko_img, en_img, pairs, title):
    Z = 2
    panels = []
    for img, key in ((ko_img, "ko_boxes"), (en_img, "en_boxes")):
        big = cv2.resize(img, None, fx=Z, fy=Z, interpolation=cv2.INTER_CUBIC)
        tint = big.copy()
        for p in pairs:
            for x0, y0, x1, y1 in p[key]:
                cv2.rectangle(tint, (x0 * Z, y0 * Z), (x1 * Z, y1 * Z), PALETTE[p["id"] % len(PALETTE)], -1)
        big = cv2.addWeighted(tint, 0.22, big, 0.78, 0)
        for p in pairs:
            col = PALETTE[p["id"] % len(PALETTE)]
            for n, (x0, y0, x1, y1) in enumerate(p[key]):
                cv2.rectangle(big, (x0 * Z, y0 * Z), (x1 * Z, y1 * Z), col, 1)
                if n == 0:
                    tag = str(p["id"]); (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
                    cv2.rectangle(big, (x0 * Z, y0 * Z - th - 5), (x0 * Z + tw + 4, y0 * Z - 1), col, -1)
                    cv2.putText(big, tag, (x0 * Z + 2, y0 * Z - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
        panels.append(big)
    bar = np.full((34, panels[0].shape[1], 3), 255, np.uint8)
    cv2.putText(bar, title, (8, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
    sep = np.full((6, panels[0].shape[1], 3), 60, np.uint8)
    return np.vstack([bar, panels[0], sep, panels[1]])


def far_fraction(e, m, boxes):
    """획의 픽셀 중 한국어 상자들에서 FAR_PX보다 먼 것의 비율. 큰 그림이나 빈 곳의 글씨가 글자를 스치기만 한 경우를 가려낸다."""
    x0, y0 = e["bbox"][:2]
    if e.get("mask"):   # 이벤트 표에 획의 실제 모양이 있으면 그것으로 잰다
        x0, y0 = e["mask_box"][:2]
        m = cv2.imdecode(np.frombuffer(base64.b64decode(e["mask"]), np.uint8), cv2.IMREAD_GRAYSCALE)
    ys, xs = np.nonzero(m)
    if not len(xs): return 0.0
    xs, ys = xs + x0, ys + y0
    near = np.zeros(len(xs), bool)
    for b in boxes:
        near |= (xs >= b[0] - FAR_PX) & (xs <= b[2] + FAR_PX) & (ys >= b[1] - FAR_PX) & (ys <= b[3] + FAR_PX)
    return float(1 - near.mean())


def beside(e, m, boxes):
    """글자에 한 표시가 아니라 그 옆이나 위에 따로 쓴 글씨·그림인지: 글자를 스치기만 한 글씨 (0.4 넘게가 그 줄의 위아래로 벗어남)와,
    감싼 줄들보다 훨씬 큰 동그라미 (줄 아래의 필기를 감싸다 글자에 걸친 것)."""
    top, bot = min(b[1] for b in boxes), max(b[3] for b in boxes)
    if e["shape"] == "circle": return (e["bbox"][3] - e["bbox"][1]) > BIG_CIRCLE * (bot - top)
    row = min(b[3] - b[1] for b in boxes)
    if e["shape"] != "freeform" or e["bbox"][2] - e["bbox"][0] < 2 * row: return False   # 글자 아래에 그린 작은 화살표나 체크 표시는 글자를 따라간다
    ys, pad = np.nonzero(m)[0] + e["bbox"][1], 0.25 * row
    return float(((ys < top - pad) | (ys > bot + pad)).mean()) > 0.4


def torn(e, m):
    """이미 있던 필기와 여러 번 겹쳐 잘게 끊긴 획인지. 겹친 곳의 픽셀은 먼저 그은 획의 것이라, 이런 획만 떼어 옮기면 점선처럼 끊긴 조각이 옮겨 가고 제자리에도 흠이 남는다."""
    if e["shape"] == "underline": return False      # 밑줄은 글자의 아래 끝을 지나며 끊긴 것이고, 조각이 한 줄로 늘어서 있어 옮겨도 모양이 남는다
    if e.get("mask"): m = cv2.imdecode(np.frombuffer(base64.b64decode(e["mask"]), np.uint8), cv2.IMREAD_GRAYSCALE)
    joined = cv2.morphologyEx((m > 0).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((view.odd(3),) * 2, np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    return n - 1 > TORN and stats[1:, 4].max() < 0.5 * stats[1:, 4].sum()   # 조각이 많아도 거의 다 한 덩어리면 나머지는 작은 점들이다


def unsure_circle(e, pairs, lines):
    """어느 구에 친 것인지 알 수 없는 동그라미인지. 옮기면 잘리거나 엉뚱한 말까지 덮으므로 제자리에 둔다.
    - 두 줄에 걸쳐 있는데, 고른 구 가운데 끝만 조금 걸친 것이 있다
    - 고른 구를 절반도 감싸지 못하면서 그 바깥으로 멀리 나가 있다
    - 고른 영어 구들이 서로 멀어, 한 번에 감싸려면 다른 말까지 크게 덮어야 한다"""
    if e["shape"] != "circle" or not pairs: return False
    x0, y0, x1, y1 = e["bbox"]
    wide = lambda boxes: sum(b[2] - b[0] for b in boxes)   # noqa: E731
    def share(p): return sum(max(0, min(b[2], x1) - max(b[0], x0)) for b in p["ko_boxes"] if b[1] < y1 and y0 < b[3]) / max(1, wide(p["ko_boxes"]))
    vague = [p for p in pairs if "".join(p["ko"].split()) != "".join(p["en"].split())]     # 식이나 기호는 양쪽이 같은 것이라 일부만 감싸도 옮긴다
    K, E = [b for p in pairs for b in p["ko_boxes"]], [b for p in pairs for b in p["en_boxes"]]
    k0, k1, by_row = min(b[0] for b in K), max(b[2] for b in K), {}
    several = max(b[1] for b in K) - min(b[1] for b in K) > px(6)         # 여러 줄을 감싼 동그라미는 영어도 줄마다 끊지 않고 한꺼번에 감싼다 (move_ink.circle_unit)
    for b in E:
        r = by_row.setdefault(0 if several else round(b[1] / px(6)), [b[0], b[2]]); r[0], r[1] = min(r[0], b[0]), max(r[1], b[2])
    spread = sum(b - a for a, b in by_row.values())
    rows = [l for l in lines if min(y1, l["y1"]) - max(y0, l["y0"]) >= 0.6 * (l["y1"] - l["y0"]) and min(x1, l["x1"]) - max(x0, l["x0"]) > px(10)]
    if len(rows) > 1 and any(share(p) < BARELY for p in vague): return True
    if vague and max(map(share, pairs)) < 0.5 and max(k0 - x0, x1 - k1) > px(30): return True
    return len(pairs) > 1 and spread > 2 * max(x1 - x0, k1 - k0) and wide(E) < 0.7 * spread


def strokes_on_pairs(events, page_no, paras):
    """필기 획마다 그 아래의 짝을 찾는다 (ink_events.py와 같은 규칙: 밑줄은 바로 위 줄, 둘러싸기는 안쪽, 그 밖은 겹친 곳)."""
    import ink_events
    lines, by_id = [], {}
    for pa in paras:
        for li, l in enumerate(pa["ko_lines"]):
            toks = sorted([b[0], b[2], str(p["id"])] for p in pa["pairs"] for b, bl in zip(p["ko_boxes"], p["ko_box_lines"]) if bl == li)
            lines.append({"x0": l["x0"], "x1": l["x1"], "y0": l["y0"], "y1": l["y1"], "toks": toks})
        by_id.update({str(p["id"]): p for p in pa["pairs"]})
    rows = []
    for e in events:
        if e["page"] != page_no: continue      # 들어올 때 이미 있던 필기(at_entry)도 본다: 글머리표가 하나 더 나타나 페이지 번호만 바뀐 것일 수 있다
        x0, y0, x1, y1 = e["bbox"]
        m = np.zeros((y1 - y0, x1 - x0), np.uint8)
        for c in e["contours"]:
            cv2.fillPoly(m, [np.array(c, np.int32) - [x0, y0]], 1)
        if not m.any(): m[:] = 1
        cy = y0 + float(np.nonzero(m)[0].mean())
        picked, _ = ink_events.find_targets(e["shape"], e["bbox"], cy, m > 0, lines)
        ids = sorted({int(t[2]) for _, toks in picked for t in toks})
        boxes = [b for i in ids for b in by_id[str(i)]["ko_boxes"]]
        far = far_fraction(e, m, boxes) if ids and e["shape"] != "underline" else 0.0
        rows.append({"stroke": e["id"], "start": ink_events.mmss(e["t0"]), "shape": ink_events.SHAPE_KO[e["shape"]], "kind": ink_events.KIND_KO[e["kind"]],
                     "move": e["kind"] in MOVE_KINDS, "pairs": ids, "far": round(far, 2), "drawing": far > FAR_FRAC or bool(ids) and (beside(e, m, boxes) or torn(e, m) or unsure_circle(e, [by_id[str(i)] for i in ids], lines)),
                     "ko": " + ".join(by_id[str(i)]["ko"] for i in ids), "en": " + ".join(by_id[str(i)]["en"] for i in ids),
                     "en_boxes": [b for i in ids for b in by_id[str(i)]["en_boxes"]], "speech_ko": e.get("speech_ko", "")})
    return rows


def build_table(img, infos, entries):
    """한 페이지의 짝 목록(align_spec.json의 한 페이지)에 위치를 붙여 대응표를 만든다. 돌려주는 값: 문단 목록, 확인할 점."""
    paras, next_id, notes = [], 1, []
    for ent in entries:
        info = next((q for q in infos if q["lines"] == ent["lines"]), None)
        if info is None:
            notes.append(f"문단 {ent['lines']}: screen_spec.json에서 lines가 같은 문단을 찾지 못해 건너뜀"); continue
        try:
            pa = align_para(img, info, ent["ko"], ent["pairs"], next_id)
        except AlignError as e:
            notes.append(f"문단 {ent['lines']}: {e}. 이 문단은 건너뜀"); continue
        next_id += len(pa["pairs"])
        notes += [f"문단 {ent['lines']} {q}" for q in pa["problems"]]
        if pa["word_fit"] > FIT_WARN:
            notes.append(f"문단 {ent['lines']}: 나눈 단어의 폭이 글자 수와 맞지 않음 (어긋남 {pa['word_fit']}). 띄어쓰기를 확인해야 함")
        paras.append(pa)
    return paras, notes


def load_page(name, args_pages, args_lines, spec):
    """페이지 하나: 한국어 화면, 다시 써넣은 영문 화면, 문단 정보."""
    img = render_en.clean_ink(imread_any(Path(args_pages) / f"{name}.png"))
    lj = json.load(open(Path(args_lines) / f"{name}.json", encoding="utf-8"))
    sp = spec[name]
    record = {}
    en_img, _ = render_en.render_page(img, lj, sp["paras"], sp.get("right", 765), record)
    return img, en_img, page_paras(sp, record)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("only", nargs="*", help="처리할 페이지 이름 (예: page_02). 빼면 align_spec.json에 있는 페이지 전부")
    ap.add_argument("--pages", default="pages"); ap.add_argument("--lines", default="work/lines")
    ap.add_argument("--spec", default="screen_spec.json"); ap.add_argument("--align", default="align_spec.json")
    ap.add_argument("--prepared", default="prepared_en", help="만들어 둔 영문 화면 폴더 (기록한 위치가 이 화면과 같은지 확인)")
    ap.add_argument("--events", default="ink/events.json", help="필기 이벤트 표 (있으면 획마다 어느 짝 위에 있는지 확인)")
    ap.add_argument("--out", default="align")
    args = ap.parse_args()

    spec = json.load(open(args.spec, encoding="utf-8"))
    align = json.load(open(args.align, encoding="utf-8"))
    spec, partial = builds.expand(spec, args.pages, args.lines)
    for name, full in partial.items():   # 하나씩 나타나는 슬라이드: 다 나타난 페이지의 짝 가운데 이 화면에 보이는 문단의 것
        here = [p["lines"] for p in spec[name]["paras"]]
        if full in align and name not in align: align[name] = [e for e in align[full] if e["lines"] in here]
    events = json.load(open(args.events, encoding="utf-8"))["events"] if Path(args.events).exists() else None
    said = any(e.get("speech_ko") for e in events or [])   # 필기 표에 그때의 말이 있을 때만 함께 적는다 (전체 실행에서는 ink\\events.csv에만 있다)
    out = Path(args.out); (out / "check").mkdir(parents=True, exist_ok=True)

    for name, entries in align.items():
        if args.only and name not in args.only: continue
        img, en_img, infos = load_page(name, args.pages, args.lines, spec)
        prep = Path(args.prepared) / f"{name}.png"
        was = imread_any(prep) if prep.exists() else None
        same = was is not None and was.shape == en_img.shape and int(cv2.absdiff(was, en_img).max()) <= 16   # 바탕을 메운 곳의 눈에 띄지 않는 차이는 같은 것으로 본다
        if prep.exists() and not same:
            print(f"  [주의] {name}: 지금 다시 써넣은 영문 화면이 {prep}와 다릅니다 (글꼴이 다른 컴퓨터에서 만든 화면일 수 있음). "
                  f"기록한 영어 위치는 지금 써넣은 화면 기준이므로, render_en.py로 {args.prepared}를 다시 만들어 맞추세요.")

        paras, notes = build_table(img, infos, entries)

        all_pairs = [p for pa in paras for p in pa["pairs"]]
        json.dump({"page": name, "size": [img.shape[1], img.shape[0]], "en_same_as_prepared": same, "paras": paras},
                  open(out / f"{name}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        with open(out / f"{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
            wr = csv.writer(f); wr.writerow(["id", "para", "ko", "en", "ko_boxes", "en_boxes"])
            for pa in paras:
                for p in pa["pairs"]:
                    wr.writerow([p["id"], pa["para"], p["ko"], p["en"], json.dumps(p["ko_boxes"]), json.dumps(p["en_boxes"])])
        size = lambda pa: len("".join(pa["ko"]).replace(" ", ""))
        ck = sum(pa["ko_cover"] * size(pa) for pa in paras) / max(1, sum(size(pa) for pa in paras))
        title = f"{name}  pairs {len(all_pairs)}  (top: Korean screen, bottom: English screen, same number = same pair)"
        cv2.imencode(".jpg", draw_check(img, en_img, all_pairs, title), [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tofile(str(out / "check" / f"{name}.jpg"))
        print(f"{name}: 문단 {len(paras)}개, 짝 {len(all_pairs)}개, 한국어 글자의 {100 * ck:.0f}%가 짝에 들어감"
              f"{'' if same else '  (영문 화면 확인 필요)'}")
        for pa in paras:
            if pa["ko_left"] or pa["en_left"]:
                print(f"  문단 {pa['lines']}: 짝 없는 한국어 {pa['ko_left']} / 영어 {pa['en_left']}")
        for note in notes:
            print("  [확인] " + note)

        if events is not None:
            no = int(re.findall(r"\d+", name)[-1])
            rows = strokes_on_pairs(events, no, paras)
            with open(out / f"{name}_strokes.csv", "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.writer(f); wr.writerow(["stroke", "start", "shape", "kind", "pairs", "ko", "en", "en_boxes"] + ["speech_ko"] * said + ["note"])
                for r in rows:
                    wr.writerow([r["stroke"], r["start"], r["shape"], r["kind"], " ".join(map(str, r["pairs"])), r["ko"], r["en"], json.dumps(r["en_boxes"])] + [r["speech_ko"]] * said + [
                                 "글자를 지나간 그림·글씨 (옮기지 않음)" if r["move"] and r["drawing"] else ""])
            mv = [r for r in rows if r["move"]]
            big = [r for r in mv if r["pairs"] and r["drawing"]]
            hit = [r for r in mv if r["pairs"] and not r["drawing"]]
            print(f"  필기: 이 페이지의 획 {len(rows)}개 중 옮길 대상 {len(mv)}개, 그중 영어 구를 찾은 것 {len(hit)}개"
                  + (f", 글자를 지나간 그림·글씨라 제자리에 두는 것 {len(big)}개 (획 {', '.join(str(r['stroke']) for r in big)})" if big else ""))
            for r in mv:
                if not r["pairs"]:
                    print(f"    짝을 못 찾은 획 {r['stroke']} ({r['start']}, {r['shape']})")
    none = out / "none.json"     # 옮길 짝이 있는 페이지가 하나도 없는 영상 (필기가 없는 강의 등): 이 단계가 끝났다는 표시만 남긴다
    if align: none.unlink(missing_ok=True)
    else: none.write_text("{}\n", encoding="utf-8"); print("짝이 있는 페이지가 없어 대응표를 만들지 않음")
    print(f"완료 → {out}")


if __name__ == "__main__":
    main()
