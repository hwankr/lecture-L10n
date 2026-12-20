"""번역본 PPTX 레이아웃 보정: 단어 끊김, 글상자 넘침, 슬라이드 밖으로 나간 본문, 겹침을 고친다.

PowerPoint 없이 글꼴 폭 표로 줄바꿈과 높이를 추정한다. 원본에서 PowerPoint가 저장한 글상자 높이로
추정치를 보정하고, 번역 전후의 차이만 반영해 수식 높이 같은 오차를 줄인다.

Colab 노트북 pptx_translate_and_fix.ipynb의 "3. 레이아웃 보정 코드" 셀을 그대로 옮긴 것이다 (2026-11-12 판).
실행은 scripts\\translate_slides.py로 한다.
"""
import copy, csv, posixpath, re, statistics, unicodedata, zipfile
from lxml import etree

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "a14": "http://schemas.microsoft.com/office/drawing/2010/main",
}
A, P, M = ("{%s}" % NS[k] for k in ("a", "p", "m"))
EMU_PT, EMU_IN = 12700, 914400
LINE_FACTOR = 1.215        # 글자 크기 대비 한 줄 높이 (PowerPoint가 원본에 저장한 글상자 높이로 맞춘 값)
HANGUL = re.compile(r"[가-힣ㄱ-ㆎ]")
LOWER_BOUND_FONT_PT = 12.0  # 본문을 이보다 작게 줄이지 않는다
LOWER_BOUND_LABEL_PT = 11.0 # 라벨·캡션을 이보다 작게 줄이지 않는다
SLIDE_MARGIN_IN = 0.12      # 슬라이드 가장자리에서 띄울 최소 여백
WIDTH_SAFETY = 1.03         # 폭 추정 오차를 감안한 여유

ARIAL = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
TIMES = [250, 333, 408, 500, 500, 833, 778, 180, 333, 333, 500, 564, 250, 333, 250, 278, 500, 500, 500, 500, 500, 500, 500, 500, 500, 500, 278, 278, 564, 564, 564, 444, 921, 722, 667, 667, 722, 611, 556, 722, 722, 333, 389, 722, 611, 889, 722, 722, 556, 722, 667, 556, 611, 722, 722, 944, 722, 722, 611, 333, 278, 333, 469, 500, 333, 444, 500, 444, 500, 444, 333, 500, 500, 278, 278, 500, 278, 778, 500, 500, 500, 500, 333, 389, 278, 500, 500, 722, 500, 500, 444, 480, 200, 480, 541]
# 맑은 고딕의 라틴 글자 폭 근사 (PowerPoint 화면과 저장된 글상자 폭으로 확인한 값)
MALGUN_LETTERS = dict(zip(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    [509, 588, 462, 588, 523, 313, 588, 565, 242, 242, 497, 242, 861, 565, 586, 588, 588, 348, 424, 339, 565, 479, 723, 462, 483, 470,
     646, 575, 619, 705, 506, 488, 686, 721, 267, 367, 580, 471, 897, 748, 755, 560, 755, 591, 532, 523, 686, 619, 933, 593, 546, 570]))
MALGUN_OTHERS = {" ": 274, ".": 217, ",": 217, ":": 217, ";": 217, "-": 400, "(": 302, ")": 302, "[": 302, "]": 302, "{": 302, "}": 302,
                 "=": 686, "+": 686, "%": 822, "/": 387, "~": 686, "_": 414, "*": 424, "'": 237, '"': 383, "!": 274, "?": 450,
                 "<": 686, ">": 686, "&": 800, "|": 236, "\\": 387, "^": 686, "#": 539, "@": 958, "$": 539, "`": 272}
MALGUN_SCALE = 1.04


def local(el):
    return etree.QName(el).localname


def family_of(name):
    n = (name or "").lower()
    if any(k in n for k in ("times", "serif", "cambria", "batang", "바탕", "명조", "georgia", "palatino")):
        return "times"
    if any(k in n for k in ("arial", "helvetica", "gulim", "굴림", "돋움", "dotum", "+mn-ea", "+mj-ea")):
        return "arial"
    if any(k in n for k in ("mono", "courier", "consol")):
        return "mono"
    return "malgun"


def char_em(ch, family="malgun", bold=False):
    code = ord(ch)
    if ch == " ":
        ch, code = " ", 32
    if ch in "​‌‍⁠⁡⁢⁣⁤﻿":
        return 0.0
    if 32 <= code <= 126:
        if family == "arial":
            em = ARIAL[code - 32] / 1000
        elif family == "times":
            em = TIMES[code - 32] / 1000
        elif family == "mono":
            em = 0.6
        else:
            value = MALGUN_LETTERS.get(ch, MALGUN_OTHERS.get(ch, 539))
            em = value / 1000 * MALGUN_SCALE
        return em * (1.06 if bold else 1.0)
    if HANGUL.match(ch) or 0x3000 <= code <= 0x9fff or 0xf900 <= code <= 0xfaff or 0xff00 <= code <= 0xffef:
        return 0.92
    plain = unicodedata.normalize("NFKC", ch)
    if plain != ch and len(plain) == 1 and 32 <= ord(plain) <= 126:
        return TIMES[ord(plain) - 32] / 1000
    if 0x0370 <= code <= 0x03ff:
        return 0.58
    if 0xe000 <= code <= 0xf8ff:
        return 1.0
    if ch == "…":
        return 0.9
    return 0.65


def math_box(el, size, display=False):
    """수식 요소의 (폭, 높이)를 pt로 어림한다. 번역 전후 같은 값이 쓰이므로 차이만 중요하다."""
    name = local(el)
    def part(tag, ratio=1.0):
        child = el.find(M + tag)
        if child is None or not "".join(child.itertext()).strip():
            return (0.0, 0.0)
        return math_box(child, size * ratio, display)
    if name == "r":
        text = "".join(t.text or "" for t in el.findall(M + "t"))
        return (sum(char_em(c, "times") for c in text) * size * 1.05, 0.95 * size)
    if name in ("sSub", "sSup", "sSubSup", "sPre"):
        base, sub, sup = part("e"), part("sub", 0.7), part("sup", 0.7)
        return (base[0] + max(sub[0], sup[0]), base[1] + 0.35 * sub[1] + 0.35 * sup[1])
    if name == "f":
        pr = el.find(M + "fPr")
        kind = pr.find(M + "type") if pr is not None else None
        kind = kind.get(M + "val") if kind is not None else "bar"
        if kind in ("lin", "skw"):
            num, den = part("num"), part("den")
            return (num[0] + den[0] + 0.35 * size, max(num[1], den[1]))
        ratio = 1.0 if display else 0.75
        num, den = part("num", ratio), part("den", ratio)
        return (max(num[0], den[0]) + 0.15 * size, num[1] + den[1] + 0.15 * size)
    if name == "nary":
        pr = el.find(M + "naryPr")
        loc = pr.find(M + "limLoc") if pr is not None else None
        loc = loc.get(M + "val") if loc is not None else "subSup"
        op_w, op_h = (1.05 * size, 1.6 * size) if display else (0.75 * size, 1.15 * size)
        sub, sup, body = part("sub", 0.7), part("sup", 0.7), part("e")
        if loc == "undOvr":
            return (max(op_w, sub[0], sup[0]) + body[0] + 0.1 * size, max(op_h + sub[1] + sup[1], body[1]))
        return (op_w + max(sub[0], sup[0]) + body[0] + 0.1 * size, max(op_h + 0.2 * size, body[1]))
    if name == "rad":
        body = part("e")
        return (body[0] + 0.55 * size, body[1] + 0.15 * size)
    if name == "d":
        boxes = [math_box(c, size, display) for c in el.findall(M + "e")]
        width = sum(b[0] for b in boxes) + 0.7 * size + 0.3 * size * max(len(boxes) - 1, 0)
        return (width, max([b[1] for b in boxes] or [size]) + 0.1 * size)
    if name in ("limLow", "limUpp"):
        body, lim = part("e"), part("lim", 0.7)
        return (max(body[0], lim[0]), body[1] + lim[1])
    if name == "func":
        fname, body = part("fName"), part("e")
        return (fname[0] + body[0] + 0.15 * size, max(fname[1], body[1]))
    if name in ("eqArr",):
        boxes = [math_box(c, size, display) for c in el.findall(M + "e")]
        return (max([b[0] for b in boxes] or [0]), sum(b[1] + 0.1 * size for b in boxes))
    if name == "m":
        rows = [[math_box(c, size, display) for c in row.findall(M + "e")] for row in el.findall(M + "mr")]
        if not rows:
            return (0.0, 0.0)
        cols = max(len(r) for r in rows)
        widths = [max((r[i][0] for r in rows if i < len(r)), default=0) for i in range(cols)]
        return (sum(widths) + 0.5 * size * max(cols - 1, 0), sum(max((b[1] for b in r), default=size) + 0.1 * size for r in rows))
    width, height = 0.0, 0.0
    for child in el:
        if not isinstance(child.tag, str) or local(child).endswith("Pr"):
            continue
        w, h = math_box(child, size, display)
        width += w
        height = max(height, h)
    return (width, height)


class Deck:
    """PPTX 파트를 읽고 슬라이드, 레이아웃, 마스터, 테마의 서식을 찾아 준다."""

    def __init__(self, path):
        self.path = path
        with zipfile.ZipFile(path) as z:
            self.infos = z.infolist()
            self.data = {i.filename: z.read(i.filename) for i in self.infos}
        self.trees = {}
        pres = self.tree("ppt/presentation.xml")
        size = pres.find(P + "sldSz")
        self.slide_w, self.slide_h = int(size.get("cx")), int(size.get("cy"))
        self.default_text = pres.find(P + "defaultTextStyle")
        rels = self.rels("ppt/presentation.xml")
        self.slides = []
        for sld in pres.findall(P + "sldIdLst/" + P + "sldId"):
            self.slides.append(rels[sld.get("{%s}id" % NS["r"])])
        self.theme_fonts = {}
        for name in self.data:
            if re.fullmatch(r"ppt/theme/theme\d+\.xml", name):
                theme = self.tree(name)
                for key, tag in (("+mj-lt", "majorFont"), ("+mn-lt", "minorFont")):
                    found = theme.find(".//" + A + tag + "/" + A + "latin")
                    if found is not None:
                        self.theme_fonts[key] = found.get("typeface")
                break

    def tree(self, name):
        if name not in self.trees:
            self.trees[name] = etree.fromstring(self.data[name])
        return self.trees[name]

    def rels(self, part):
        folder, base = posixpath.split(part)
        rel_path = "%s/_rels/%s.rels" % (folder, base)
        out = {}
        if rel_path in self.data:
            for rel in etree.fromstring(self.data[rel_path]):
                target = rel.get("Target")
                if rel.get("TargetMode") == "External":
                    continue
                out[rel.get("Id")] = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
        return out

    def layout_of(self, slide):
        return next((t for t in self.rels(slide).values() if "slideLayouts/" in t), None)

    def master_of(self, layout):
        return next((t for t in self.rels(layout).values() if "slideMasters/" in t), None)

    @staticmethod
    def find_ph(tree, ph, by_type_only=False):
        kind, idx = ph.get("type"), ph.get("idx")
        for sp in tree.iter(P + "sp"):
            other = sp.find(P + "nvSpPr/" + P + "nvPr/" + P + "ph")
            if other is None:
                continue
            if not by_type_only and idx is not None and other.get("idx") == idx:
                return sp
            if (by_type_only or idx is None) and (other.get("type") or "body") == (kind or "body"):
                return sp
        return None

    def ph_sources(self, slide, ph):
        """자리표시자의 레이아웃, 마스터 도형과 적용될 마스터 스타일을 돌려준다."""
        layout = self.layout_of(slide)
        layout_sp, master_sp, style = None, None, None
        kind = ph.get("type") or "body"
        if layout:
            layout_sp = self.find_ph(self.tree(layout), ph)
            master = self.master_of(layout)
            if master:
                tree = self.tree(master)
                mapped = {"ctrTitle": "title", "subTitle": "body", "obj": "body"}.get(kind, kind)
                probe = etree.Element(P + "ph", type=mapped)
                master_sp = self.find_ph(tree, probe, by_type_only=True)
                styles = tree.find(P + "txStyles")
                if styles is not None:
                    style = styles.find(P + ("titleStyle" if mapped == "title" else "bodyStyle" if mapped == "body" else "otherStyle"))
        return layout_sp, master_sp, style

    def other_style(self, slide):
        layout = self.layout_of(slide)
        master = self.master_of(layout) if layout else None
        styles = self.tree(master).find(P + "txStyles") if master else None
        return styles.find(P + "otherStyle") if styles is not None else None


class Item:
    __slots__ = ("kind", "ch", "width", "height", "size")

    def __init__(self, kind, ch="", width=0.0, height=0.0, size=0.0):
        self.kind, self.ch, self.width, self.height, self.size = kind, ch, width, height, size


class Para:
    __slots__ = ("top", "bottom", "lines", "blank", "max_width", "height", "before", "after", "broken_words")

    def __init__(self):
        self.top = self.bottom = self.height = self.before = self.after = self.max_width = 0.0
        self.lines = self.broken_words = 0
        self.blank = True


class TextLayout:
    __slots__ = ("paras", "height", "lines", "max_width", "broken_words")

    def __init__(self, paras, height):
        self.paras, self.height = paras, height
        self.lines = sum(p.lines for p in paras)
        self.max_width = max([p.max_width for p in paras] or [0.0])
        self.broken_words = sum(p.broken_words for p in paras)

    def last_text_bottom(self):
        tops = [p.bottom for p in self.paras if not p.blank]
        return tops[-1] if tops else 0.0


class TextBody:
    """글상자나 표 칸의 문단 서식을 상속 순서대로 풀어 줄바꿈과 높이를 계산한다."""

    def __init__(self, deck, slide, body, sources=()):
        self.deck, self.slide, self.body = deck, slide, body
        self.sources = list(sources)

    def level_sources(self, lvl):
        name = A + "lvl%dpPr" % (lvl + 1)
        out = []
        for holder in [self.body.find(A + "lstStyle")] + self.sources:
            if holder is None:
                continue
            found = holder.find(name)
            if found is not None:
                out.append(found)
        return out

    def para_style(self, p):
        ppr = p.find(A + "pPr")
        lvl = int(ppr.get("lvl", 0)) if ppr is not None else 0
        chain = ([ppr] if ppr is not None else []) + self.level_sources(lvl)
        def attr(key, default=None):
            for src in chain:
                if src.get(key) is not None:
                    return src.get(key)
            return default
        def spacing(tag, default):
            for src in chain:
                node = src.find(A + tag)
                if node is not None and len(node):
                    kind = local(node[0])
                    return ("pct", int(node[0].get("val")) / 100000) if kind == "spcPct" else ("pts", int(node[0].get("val")) / 100)
            return default
        bullet = False
        for src in chain:
            if src.find(A + "buNone") is not None:
                break
            if any(src.find(A + t) is not None for t in ("buChar", "buAutoNum", "buBlip")):
                bullet = True
                break
        defaults = [src.find(A + "defRPr") for src in chain if src.find(A + "defRPr") is not None]
        return {
            "marL": int(attr("marL", 0)), "indent": int(attr("indent", 0)), "algn": attr("algn", "l"),
            "tab": int(attr("defTabSz", 914400)), "bullet": bullet, "latin_break": attr("latinLnBrk", "0") == "1",
            "line": spacing("lnSpc", ("pct", 1.0)), "before": spacing("spcBef", ("pts", 0.0)), "after": spacing("spcAft", ("pts", 0.0)),
            "defaults": defaults,
        }

    def run_style(self, rpr, style):
        def pick(getter, fallback):
            for src in ([rpr] if rpr is not None else []) + style["defaults"]:
                value = getter(src)
                if value is not None:
                    return value
            return fallback
        size = pick(lambda s: s.get("sz"), "1800")
        latin = pick(lambda s: s.find(A + "latin").get("typeface") if s.find(A + "latin") is not None else None, "+mn-lt")
        latin = self.deck.theme_fonts.get(latin, latin)
        bold = pick(lambda s: s.get("b"), "0") == "1"
        baseline = rpr.get("baseline") if rpr is not None else None
        return int(size) / 100, family_of(latin), bold or "extrabold" in (latin or "").lower(), baseline not in (None, "0")

    def para_items(self, p, style, scale):
        items = []
        for el in p:
            name = local(el)
            if name in ("r", "fld"):
                size, family, bold, shifted = self.run_style(el.find(A + "rPr"), style)
                size *= scale
                ratio = 0.667 if shifted else 1.0
                for ch in el.findtext(A + "t") or "":
                    items.append(Item("tab" if ch == "\t" else "char", ch, char_em(ch, family, bold) * size * ratio, 0.0, size))
            elif name == "br":
                items.append(Item("br"))
            elif name == "m":
                math_size = style_size_of_math(el, style, self) * scale
                display = el.find(".//" + M + "oMathPara") is not None
                width, height = 0.0, 0.0
                for zone in el.iter(M + "oMath"):
                    w, h = math_box(zone, math_size, display)
                    width += w
                    height = max(height, h)
                items.append(Item("box", "", width, height, math_size))
        return items

    def layout_para(self, p, avail, scale, reduction, word_wrap=None):
        style = self.para_style(p)
        if word_wrap is None:
            word_wrap = not style["latin_break"]
        para = Para()
        items = self.para_items(p, style, scale)
        left_rest = style["marL"] / EMU_PT
        left_first = left_rest if style["bullet"] else left_rest + style["indent"] / EMU_PT
        para.blank = not any(i.kind == "box" or (i.kind == "char" and i.ch.strip("  \t")) for i in items)
        end = p.find(A + "endParaRPr")
        empty_size = self.run_style(end, style)[0] * scale
        lines = []          # (높이 기준 글자 크기, 수식 높이, 폭)
        x, line_size, line_box, line_w = 0.0, 0.0, 0.0, 0.0
        width_now = max(avail - left_first, 1.0)
        tab = style["tab"] / EMU_PT

        def finish():
            nonlocal x, line_size, line_box, line_w, width_now
            lines.append((line_size or empty_size, line_box, line_w))
            x, line_size, line_box, line_w = 0.0, 0.0, 0.0, 0.0
            width_now = max(avail - left_rest, 1.0)

        i, n = 0, len(items)
        while i < n:
            item = items[i]
            if item.kind == "br":
                finish()
                i += 1
                continue
            if item.kind == "tab":
                x = (int((x + left_first) / tab) + 1) * tab - left_first if tab > 0 else x
                i += 1
                continue
            j = i
            word, trailing = [], 0.0
            if item.kind == "char" and item.ch in "  ":
                j = i + 1
                trailing = item.width
            else:
                while j < n and items[j].kind in ("char", "box"):
                    cur = items[j]
                    if cur.kind == "char" and cur.ch in "  ":
                        break
                    word.append(cur)
                    j += 1
                    if not word_wrap:
                        break
                    if cur.kind == "char" and (cur.ch == "-" or HANGUL.match(cur.ch)):
                        break
                    if j < n and items[j].kind == "char" and HANGUL.match(items[j].ch):
                        break
            width = sum(w.width for w in word)
            if word and x > 0 and x + width > width_now:
                if not word_wrap and items[i - 1].kind == "char" and items[i].kind == "char" and items[i - 1].ch.isascii() and items[i - 1].ch.isalpha() and items[i].ch.isascii() and items[i].ch.isalpha():
                    para.broken_words += 1
                finish()
            if word and width > width_now and x == 0:
                remaining = width
                for w in word:
                    line_size = max(line_size, w.size)
                    line_box = max(line_box, w.height)
                while remaining > width_now:
                    line_w = width_now
                    size_now, box_now = line_size, line_box
                    finish()
                    line_size, line_box = size_now, box_now
                    remaining -= width_now
                x = remaining
                line_w = x
            else:
                for w in word:
                    line_size = max(line_size, w.size)
                    line_box = max(line_box, w.height)
                x += width
                if word:
                    line_w = x
            x += trailing
            i = j
        finish()
        para.lines = len(lines)
        para.max_width = max((l[2] + (left_first if k == 0 else left_rest)) for k, l in enumerate(lines))
        kind, value = style["line"]
        height = 0.0
        for size, box, _ in lines:
            if kind == "pct":
                factor = max(value - reduction, 0.5)
                height += max(LINE_FACTOR * size, box + 0.15 * size) * factor
            else:
                height += max(value, box)
        para.height = height
        ref = max((l[0] for l in lines), default=empty_size)
        def space(spec):
            return spec[1] * LINE_FACTOR * ref if spec[0] == "pct" else spec[1]
        para.before = space(style["before"])
        para.after = space(style["after"])
        return para

    def layout(self, avail, scale=1.0, reduction=0.0, word_wrap=None):
        paras, y = [], 0.0
        pending = 0.0
        for index, p in enumerate(self.body.findall(A + "p")):
            para = self.layout_para(p, avail, scale, reduction, word_wrap)
            y += pending
            if index:
                y += para.before
            para.top = y
            y += para.height
            para.bottom = y
            pending = para.after
            paras.append(para)
        return TextLayout(paras, y)


def style_size_of_math(el, style, body):
    for rpr in el.iter(A + "rPr"):
        if rpr.get("sz"):
            return int(rpr.get("sz")) / 100
    return body.run_style(None, style)[0]


class Shape:
    """슬라이드의 도형 하나. 위치와 크기, 글자 영역, 자동 맞춤 설정을 다룬다."""

    def __init__(self, deck, slide, el):
        self.deck, self.slide, self.el = deck, slide, el
        self.kind = local(el)
        self.name = (el.xpath("./*/p:cNvPr/@name", namespaces=NS) or [""])[0]
        self.sid = (el.xpath("./*/p:cNvPr/@id", namespaces=NS) or [""])[0]
        self.in_group = bool(el.xpath("ancestor::p:grpSp", namespaces=NS))
        self.ph = el.find(P + "nvSpPr/" + P + "nvPr/" + P + "ph") if self.kind == "sp" else None
        self.text_body = None
        self.body_el = el.find(P + "txBody") if self.kind == "sp" else None
        sources = []
        layout_sp, master_sp = None, None
        if self.ph is not None:
            layout_sp, master_sp, style = deck.ph_sources(slide, self.ph)
            for holder in (layout_sp, master_sp):
                if holder is not None and holder.find(P + "txBody") is not None:
                    sources.append(holder.find(P + "txBody/" + A + "lstStyle"))
            sources.append(style)
        else:
            sources.append(deck.default_text)
            sources.append(deck.other_style(slide))
        if self.body_el is not None:
            self.text_body = TextBody(deck, slide, self.body_el, [s for s in sources if s is not None])
        self.xfrm = el.find(P + "spPr/" + A + "xfrm") if self.kind in ("sp", "pic") else el.find(P + "xfrm")
        if self.kind == "grpSp":
            self.xfrm = el.find(P + "grpSpPr/" + A + "xfrm")
        geom = self.xfrm
        if geom is None:
            for holder in (layout_sp, master_sp):
                if holder is not None and holder.find(P + "spPr/" + A + "xfrm") is not None:
                    geom = holder.find(P + "spPr/" + A + "xfrm")
                    break
        self.has_geom = geom is not None
        if geom is not None:
            off, ext = geom.find(A + "off"), geom.find(A + "ext")
            self.x, self.y, self.w, self.h = int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))
        else:
            self.x = self.y = self.w = self.h = 0
        self.bp = self.body_el.find(A + "bodyPr") if self.body_el is not None else None
        chain = [self.bp]
        for holder in (layout_sp, master_sp):
            if holder is not None and holder.find(P + "txBody/" + A + "bodyPr") is not None:
                chain.append(holder.find(P + "txBody/" + A + "bodyPr"))
        chain = [c for c in chain if c is not None]
        def body_attr(key, default):
            for c in chain:
                if c.get(key) is not None:
                    return c.get(key)
            return default
        self.wrap = body_attr("wrap", "square")
        self.anchor = body_attr("anchor", "t")
        self.ins = tuple(int(body_attr(k, d)) for k, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720)))
        self.fit = None
        for c in chain:
            found = next((x for x in c if local(x) in ("normAutofit", "spAutoFit", "noAutofit")), None)
            if found is not None:
                self.fit = local(found)
                break
        norm = self.bp.find(A + "normAutofit") if self.bp is not None else None
        self.font_scale = int(norm.get("fontScale", 100000)) / 100000 if norm is not None else 1.0
        self.reduction = int(norm.get("lnSpcReduction", 0)) / 100000 if norm is not None else 0.0
        self.tbl = el.find(".//" + A + "tbl") if self.kind == "graphicFrame" else None

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    def visible(self):
        if self.kind in ("pic", "graphicFrame", "grpSp"):
            return True
        if self.text():
            return True
        sppr = self.el.find(P + "spPr")
        if sppr is None:
            return False
        if sppr.find(A + "noFill") is not None and (sppr.find(A + "ln") is None or sppr.find(A + "ln/" + A + "noFill") is not None):
            return False
        if any(sppr.find(A + t) is not None for t in ("solidFill", "gradFill", "blipFill", "pattFill")):
            return True
        line = sppr.find(A + "ln")
        if line is not None and line.find(A + "noFill") is None and len(line):
            return True
        return self.el.find(P + "style") is not None

    def text(self):
        if self.body_el is None:
            return ""
        nodes = self.body_el.xpath(".//a:t/text()|.//m:t/text()", namespaces=NS)
        return re.sub(r"[\s ]+", " ", "".join(nodes)).strip()

    def text_width(self, w=None):
        return ((self.w if w is None else w) - self.ins[0] - self.ins[2]) / EMU_PT

    def layout(self, w=None, scale=None, reduction=None, word_wrap=None):
        avail = self.text_width(w) if self.wrap != "none" else 1e7
        return self.text_body.layout(
            avail, self.font_scale if scale is None else scale,
            self.reduction if reduction is None else reduction, word_wrap)

    def set_geometry(self, x=None, y=None, w=None, h=None):
        if self.xfrm is None:
            if not self.has_geom:
                return
            sppr = self.el.find(P + "spPr")
            self.xfrm = etree.Element(A + "xfrm")
            etree.SubElement(self.xfrm, A + "off", x=str(self.x), y=str(self.y))
            etree.SubElement(self.xfrm, A + "ext", cx=str(self.w), cy=str(self.h))
            sppr.insert(0, self.xfrm)
        self.x = self.x if x is None else int(round(x))
        self.y = self.y if y is None else int(round(y))
        self.w = self.w if w is None else int(round(w))
        self.h = self.h if h is None else int(round(h))
        off, ext = self.xfrm.find(A + "off"), self.xfrm.find(A + "ext")
        off.set("x", str(self.x)); off.set("y", str(self.y))
        ext.set("cx", str(self.w)); ext.set("cy", str(self.h))

    def resolved_sizes(self):
        sizes = []
        for p in self.body_el.findall(A + "p"):
            style = self.text_body.para_style(p)
            for el in p:
                if local(el) in ("r", "fld") and (el.findtext(A + "t") or "").strip():
                    sizes.append(self.text_body.run_style(el.find(A + "rPr"), style)[0])
                elif local(el) == "m":
                    sizes.append(style_size_of_math(el, style, self.text_body))
        return sizes

    def scale_fonts(self, factor):
        """글자 크기를 직접 줄인다. 수식과 빈 문단의 크기도 함께 줄인다."""
        for p in self.body_el.findall(A + "p"):
            scale_paragraph_fonts(p, self.text_body, factor)


def scale_paragraph_fonts(p, text_body, factor):
    style = text_body.para_style(p)
    def apply(rpr, size):
        rpr.set("sz", str(max(int(round(size * factor * 100 / 50)) * 50, 100)))
    for el in p:
        name = local(el)
        if name in ("r", "fld"):
            rpr = el.find(A + "rPr")
            size = text_body.run_style(rpr, style)[0]
            if rpr is None:
                rpr = etree.Element(A + "rPr")
                el.insert(0, rpr)
            apply(rpr, size)
        elif name == "m":
            size = style_size_of_math(el, style, text_body)
            for run in el.iter(M + "r"):
                if run.find(A + "rPr") is None:
                    run.insert(1 if run.find(M + "rPr") is not None else 0, etree.Element(A + "rPr"))
            for rpr in el.iter(A + "rPr"):
                apply(rpr, size)
        elif name == "br":
            rpr = el.find(A + "rPr")
            if rpr is not None:
                apply(rpr, text_body.run_style(rpr, style)[0])
    end = p.find(A + "endParaRPr")
    if end is not None or not [c for c in p if local(c) not in ("pPr",)]:
        if end is None:
            end = etree.SubElement(p, A + "endParaRPr")
        apply(end, text_body.run_style(end, style)[0])


def collect_shapes(deck, slide):
    root = deck.tree(slide)
    shapes = []
    query = "//p:sp[not(ancestor::mc:Fallback)]|//p:pic[not(ancestor::mc:Fallback)]|//p:graphicFrame[not(ancestor::mc:Fallback)]|//p:grpSp[not(ancestor::mc:Fallback)]"
    for el in root.xpath(query, namespaces=NS):
        shapes.append(Shape(deck, slide, el))
    return shapes


def pair_shapes(src_shapes, tr_shapes):
    if len(src_shapes) == len(tr_shapes):
        return list(zip(src_shapes, tr_shapes))
    by_id = {s.sid: s for s in src_shapes}
    return [(by_id.get(t.sid), t) for t in tr_shapes]


def calibrate(src_pairs):
    """PowerPoint가 저장한 원본 글상자 높이와 추정 높이의 비를 구한다."""
    ratios = []
    for src, _ in src_pairs:
        if src is None or src.text_body is None or src.fit != "spAutoFit" or src.wrap == "none" or not src.text():
            continue
        lay = src.layout()
        usable = (src.h - src.ins[1] - src.ins[3]) / EMU_PT
        if lay.height > 0 and usable > 0:
            ratios.append(usable / lay.height)
    return ratios


def shape_ratio(src, deck_ratio):
    """이 글상자에 쓸 높이 보정값. 원본에 근거가 있으면 그 값을 쓴다."""
    lay = src.layout()
    usable = (src.h - src.ins[1] - src.ins[3]) / EMU_PT
    if lay.height <= 0:
        return deck_ratio
    if src.fit == "spAutoFit" and src.wrap != "none":
        return min(max(usable / lay.height, 0.85), 1.2)
    if src.fit == "normAutofit" and (src.font_scale < 1 or src.reduction > 0):
        return min(max(usable / lay.height, 0.9), 1.15)
    return deck_ratio


def kind_of(t):
    """고칠 방법을 정하는 글상자 종류. 회전, 세로쓰기, 다단, 그룹은 건드리지 않는다."""
    if t.tbl is not None:
        return "table"
    if t.text_body is None or t.in_group or not t.text():
        return None
    if (t.xfrm is not None and t.xfrm.get("rot") not in (None, "0")) or t.bp.get("vert") not in (None, "horz") or int(t.bp.get("numCol", 1)) > 1:
        return None
    if t.wrap == "none":
        return "nowrap"
    paragraphs = len(t.body_el.findall(A + "p"))
    if t.fit == "spAutoFit" or (t.fit is None and t.ph is None and paragraphs <= 2):
        return "small"
    return "body"


def overlap(a0, a1, b0, b1):
    return max(0, min(a1, b1) - max(a0, b0))


class SlideFixer:
    """슬라이드 하나의 글상자를 번역 전후로 비교해 고친다. 원본에서 괜찮던 상태를 기준으로 삼는다."""

    TOL = int(0.03 * EMU_IN)

    def __init__(self, src_deck, deck, index, deck_ratio, label_floor=LOWER_BOUND_LABEL_PT, body_floor=LOWER_BOUND_FONT_PT):
        self.deck, self.index, self.deck_ratio = deck, index, deck_ratio
        self.label_floor, self.body_floor = label_floor, body_floor
        self.src_shapes = collect_shapes(src_deck, src_deck.slides[index])
        self.shapes = collect_shapes(deck, deck.slides[index])
        self.pairs = pair_shapes(self.src_shapes, self.shapes)
        self.src_of = {id(t): s for s, t in self.pairs}
        self.limit_y = deck.slide_h - int(SLIDE_MARGIN_IN * EMU_IN)
        self.limit_x = deck.slide_w - int(SLIDE_MARGIN_IN * EMU_IN)
        self.rows = []

    def record(self, shape, action, detail="", status="보정"):
        self.rows.append({"slide": self.index + 1, "shape": shape.name, "action": action, "detail": detail, "status": status})

    def changed(self, src, t):
        return src is not None and src.text() != t.text()

    def containers(self, t):
        """t를 감싸는 글자 없는 틀. 작은 것부터."""
        out = [o for o in self.shapes if o is not t and not o.in_group and o.kind == "sp" and not o.text() and o.visible()
               and o.x <= t.x + self.TOL and o.y <= t.y + self.TOL and o.right >= t.right - self.TOL and o.bottom >= t.bottom - self.TOL]
        return sorted(out, key=lambda o: o.w * o.h)

    def twins(self, t):
        """같은 자리에 겹쳐 놓은 배경 도형 (라벨의 색 상자 등)."""
        return [o for o in self.shapes if o is not t and not o.in_group and o.kind == "sp" and not o.text()
                and abs(o.x - t.x) < int(0.2 * EMU_IN) and abs(o.right - t.right) < int(0.2 * EMU_IN)
                and overlap(o.y, o.bottom, t.y, t.bottom) > 0.5 * min(o.h, t.h) and o.visible()]

    def row_siblings(self, t, twins, frames):
        return [o for o in self.shapes if o is not t and o not in twins and o not in frames and not o.in_group
                and o.x >= t.right - self.TOL and overlap(o.y, o.bottom, t.y, t.bottom) > 0.3 * min(o.h, t.h) and o.visible()]

    # ---------- 줄바꿈 없는 글상자 (제목 등)
    def fix_nowrap(self, src, t):
        lay = t.layout()
        need = lay.max_width * EMU_PT + t.ins[0] + t.ins[2]
        limit = self.limit_x - t.x
        factor = 1.0
        if need > limit:
            factor = max((limit - t.ins[0] - t.ins[2]) / (lay.max_width * EMU_PT), self.label_floor / max(t.resolved_sizes() or [18]))
            t.scale_fonts(factor)
            need = t.layout().max_width * EMU_PT + t.ins[0] + t.ins[2]
            self.record(t, "글자 축소", "%d%%" % round(factor * 100))
        if abs(need - t.w) > self.TOL:
            algn = t.text_body.para_style(t.body_el.find(A + "p"))["algn"]
            x = t.x if algn == "l" else t.x + (t.w - need) / 2 if algn == "ctr" else t.x + t.w - need
            before = t.w
            t.set_geometry(x=x, w=need)
            self.record(t, "글상자 폭 맞춤", "%.2f → %.2fin" % (before / EMU_IN, need / EMU_IN))

    # ---------- 라벨·캡션처럼 작은 글상자
    def fix_small(self, src, t):
        ratio = shape_ratio(src, self.deck_ratio)
        target = max(src.layout().lines, 1)
        lay = t.layout()
        over_height = ratio * lay.height * EMU_PT + t.ins[1] + t.ins[3] > t.h + self.TOL and t.fit != "spAutoFit"
        if lay.lines <= target and not over_height:
            return
        twins = self.twins(t)
        frames = [f for f in self.containers(t) if f not in twins]
        siblings = self.row_siblings(t, twins, frames)
        limit = (frames[0].right - int(0.05 * EMU_IN)) if frames else self.limit_x
        used = max([s.right for s in siblings] + [t.right])
        room = max(limit - used, 0)
        chosen = None
        step = int(0.05 * EMU_IN)
        extra = step
        while extra <= room:
            if t.layout(w=(t.w + extra) / WIDTH_SAFETY).lines <= target:
                chosen = extra
                break
            extra += step
        factor = 1.0
        if chosen is None:
            chosen = room
            base = max(t.resolved_sizes() or [18])
            floor = min(self.label_floor / base, 1.0)
            factor = 1.0
            while factor > floor:
                factor = max(factor - 0.025, floor)
                if t.layout(w=(t.w + chosen) / WIDTH_SAFETY, scale=factor).lines <= target:
                    break
        if chosen > self.TOL:
            old = t.w
            for twin in twins:
                twin.set_geometry(w=twin.w + chosen)
            for sibling in siblings:
                sibling.set_geometry(x=sibling.x + chosen)
            t.set_geometry(w=t.w + chosen)
            self.record(t, "글상자 폭 넓힘", "%.2f → %.2fin" % (old / EMU_IN, t.w / EMU_IN))
        if factor < 1.0:
            t.scale_fonts(factor)
            self.record(t, "글자 축소", "%d%%" % round(factor * 100))
        final = t.layout(w=t.w / WIDTH_SAFETY)
        if t.fit == "spAutoFit":
            height = ratio * final.height * EMU_PT + t.ins[1] + t.ins[3]
            y = t.y + (t.h - height) / 2 if t.anchor == "ctr" else t.y - (height - t.h) if t.anchor == "b" else t.y
            t.set_geometry(y=y, h=height)
        if final.lines > target:
            self.record(t, "줄 수 초과", "%d줄 → %d줄" % (target, final.lines), "확인 필요")

    # ---------- 본문 글상자
    def overlays(self, src, t, src_lay, ratio):
        """본문 위나 아래에 놓인 도형을 묶는다. 문단 뒤 배경은 따로 둔다."""
        order = {id(s): i for i, s in enumerate(self.shapes)}
        top = src.y + src.ins[1]
        pos = [(top + ratio * p.top * EMU_PT, top + ratio * p.bottom * EMU_PT, p) for p in src_lay.paras]
        backgrounds, movable, frames = [], [], []
        for o in self.shapes:
            if o is t or o.in_group or not o.visible() or not o.has_geom:
                continue
            if overlap(o.x, o.right, t.x, t.right) <= 0.1 * min(o.w or 1, t.w or 1):
                continue
            if o.bottom <= t.y + self.TOL:
                continue
            if o.y < t.y - self.TOL:
                if not o.text():
                    frames.append(o)
                continue
            attached = None
            if not o.text() and order[id(o)] < order[id(t)]:
                for i, (a, b, p) in enumerate(pos):
                    if not p.blank and overlap(o.y, o.bottom, a, b) >= 0.4 * max(b - a, 1):
                        attached = i
                        break
            if attached is not None:
                backgrounds.append((o, attached))
            else:
                movable.append(o)
        clusters = []
        for o in sorted(movable, key=lambda s: s.y):
            if clusters and o.y < max(s.bottom for s in clusters[-1]) - self.TOL:
                clusters[-1].append(o)
            else:
                clusters.append([o])
        groups = []
        for members in clusters:
            bases = [self.src_of.get(id(s)) or s for s in members]
            y0, y1 = min(s.y for s in bases), max(s.bottom for s in bases)
            anchor = -1
            for i, (a, b, p) in enumerate(pos):
                if not p.blank and b <= (y0 + y1) / 2:
                    anchor = i
            groups.append({"members": members, "top": y0, "bottom": y1, "anchor": anchor})
        return groups, backgrounds, frames

    def simulate(self, src, t, src_lay, ratio, groups, frames, scale, reduction, w=None):
        lay = t.layout(w=(w or t.w) / WIDTH_SAFETY, scale=scale, reduction=reduction)
        top = t.y + t.ins[1]
        offset = 0.0
        moves, spacing = [], {}
        first_blocked = None
        for group in groups:
            prev = group["anchor"]
            if prev < 0:
                moves.append(0.0)
                continue
            delta = top + ratio * lay.paras[prev].bottom * EMU_PT + offset - (top + ratio * src_lay.paras[prev].bottom * EMU_PT)
            shift = max(delta, 0.0)
            moves.append(shift)
            nxt = next((j for j in range(prev + 1, len(lay.paras)) if not lay.paras[j].blank), None)
            if nxt is None:
                continue
            src_gap = top + ratio * src_lay.paras[nxt].top * EMU_PT - group["bottom"]
            required = group["bottom"] + shift + min(src_gap, int(0.02 * EMU_IN))
            new_top = top + ratio * lay.paras[nxt].top * EMU_PT + offset
            if new_top < required:
                extra = required - new_top
                offset += extra
                spacing[nxt] = spacing.get(nxt, 0.0) + extra
        text_bottom = top + ratio * lay.last_text_bottom() * EMU_PT + offset
        limit = self.limit_y
        for frame in frames:
            limit = min(limit, frame.bottom)
        worst = text_bottom
        cluster_limit = self.limit_y
        for group, shift in zip(groups, moves):
            worst = max(worst, group["bottom"] + shift)
        return {"lay": lay, "moves": moves, "spacing": spacing, "text_bottom": text_bottom, "bottom": worst, "limit": limit,
                "ok": worst <= limit + self.TOL}

    def fix_body(self, src, t):
        ratio = shape_ratio(src, self.deck_ratio)
        src_lay = src.layout()
        lay = t.layout()
        if not lay.paras:
            return
        groups, backgrounds, frames = self.overlays(src, t, src_lay, ratio)
        if len(src_lay.paras) != len(lay.paras):
            groups, backgrounds = [], []
            self.record(t, "문단 수가 원본과 다름", "주변 도형은 옮기지 않음", "확인 필요")
        sizes = t.resolved_sizes() or [18]
        main = max(set(sizes), key=sizes.count)
        floor = min(self.body_floor / main, 1.0)
        norm = t.fit == "normAutofit"
        base_scale = t.font_scale if norm else 1.0
        base_red = t.reduction if norm else 0.0
        candidates = [(base_scale, base_red)]
        if norm:
            lines = [t.text_body.para_style(p)["line"] for p in t.body_el.findall(A + "p")]
            lowest = min([v for k, v in lines if k == "pct"] or [1.0])
            max_red = max(base_red, min(0.2, max(lowest - 0.9, 0.0)))
            for r in (0.1, 0.2):
                if base_red < r <= max_red:
                    candidates.append((base_scale, r))
            red = max_red
        else:
            red = 0.0
        s = base_scale
        while s - 0.025 >= floor - 1e-6:
            s = round(s - 0.025, 4)
            candidates.append((s, red))
        chosen, result = None, None
        for scale, reduction in candidates:
            result = self.simulate(src, t, src_lay, ratio, groups, frames, scale, reduction)
            if result["ok"]:
                chosen = (scale, reduction)
                break
        status_flag = chosen is None
        if chosen is None:
            chosen = candidates[-1]
        scale, reduction = chosen
        if norm:
            if (scale, reduction) != (base_scale, base_red):
                node = ensure_norm_autofit(t.bp)
                for key, value in (("fontScale", scale), ("lnSpcReduction", reduction)):
                    if key == "fontScale" and value >= 0.999 or key == "lnSpcReduction" and value <= 0.001:
                        node.attrib.pop(key, None)
                    else:
                        node.set(key, str(int(round(value * 100000))))
                t.font_scale, t.reduction = scale, reduction
                self.record(t, "자동 맞춤 비율 조정", "글자 %d%% → %d%%, 줄 간격 감소 %d%% → %d%%" % (
                    round(base_scale * 100), round(scale * 100), round(base_red * 100), round(reduction * 100)))
        elif scale < 1.0:
            t.scale_fonts(scale)
            self.record(t, "글자 축소", "%d%%" % round(scale * 100))
        final = self.simulate(src, t, src_lay, ratio, groups, frames, scale if norm else 1.0, reduction)
        moved = 0
        for group, shift in zip(groups, final["moves"]):
            if shift > self.TOL:
                for member in group["members"]:
                    base = self.src_of.get(id(member)) or member
                    member.set_geometry(y=base.y + shift)
                moved += 1
        if moved:
            self.record(t, "아래 도형 이동", "%d묶음, 최대 %.2fin" % (moved, max(final["moves"]) / EMU_IN))
        paragraphs = t.body_el.findall(A + "p")
        for j, extra in final["spacing"].items():
            add_space_before(paragraphs[j], t.text_body, extra / EMU_PT)
        for background, i in backgrounds:
            a = src_lay.paras[i]
            b = final["lay"].paras[i]
            dy = ratio * (b.top - a.top) * EMU_PT
            dh = ratio * (b.height - a.height) * EMU_PT
            if abs(dy) > self.TOL or abs(dh) > self.TOL:
                background.set_geometry(y=background.y + dy, h=max(background.h + dh, 1))
                self.record(background, "문단 배경 맞춤", "높이 %+.2fin" % (dh / EMU_IN))
        needed = final["text_bottom"] + t.ins[3]
        if t.fit == "normAutofit" and needed > t.bottom and needed <= self.limit_y + self.TOL:
            old = t.h
            t.set_geometry(h=needed - t.y)
            self.record(t, "글상자 높이 늘림", "%.2f → %.2fin" % (old / EMU_IN, t.h / EMU_IN))
        if status_flag:
            self.record(t, "자리가 모자람", "최소 글자 크기에서도 %.2fin 넘침" % ((final["bottom"] - final["limit"]) / EMU_IN), "확인 필요")

    # ---------- 표
    def table_rows(self, tbl, deck, slide, scale, word_wrap=None):
        cols = [int(g.get("w")) for g in tbl.find(A + "tblGrid")]
        heights, lines = [], []
        for tr in tbl.findall(A + "tr"):
            tallest, most, c = 0.0, 0, 0
            for tc in tr.findall(A + "tc"):
                span = int(tc.get("gridSpan", 1))
                if tc.get("hMerge") != "1" and tc.get("vMerge") != "1":
                    width = sum(cols[c:c + span])
                    pr = tc.find(A + "tcPr")
                    get = (lambda k, d: int(pr.get(k, d)) if pr is not None else d)
                    body = tc.find(A + "txBody")
                    if body is not None:
                        tb = TextBody(deck, slide, body, [s for s in (deck.default_text, deck.other_style(slide)) if s is not None])
                        lay = tb.layout((width - get("marL", 91440) - get("marR", 91440)) / EMU_PT, scale, 0.0, word_wrap)
                        tallest = max(tallest, lay.height * EMU_PT + get("marT", 45720) + get("marB", 45720))
                        most = max(most, lay.lines)
                c += 1
            heights.append(tallest)
            lines.append(most)
        return heights, lines

    def fix_table(self, src, t):
        rows = t.tbl.findall(A + "tr")
        saved = [int(r.get("h")) for r in rows]
        est_src, src_lines = self.table_rows(src.tbl, src.deck, src.slide, 1.0)
        touched = ["".join(a.itertext()) != "".join(b.itertext()) for a, b in zip(src.tbl.findall(A + "tr"), rows)]
        def too_long(lines):
            return any(c and a > b for a, b, c in zip(lines, src_lines, touched))
        _, lines = self.table_rows(t.tbl, t.deck, t.slide, WIDTH_SAFETY)
        if too_long(lines):
            sizes = [int(r.get("sz")) / 100 for tc in t.tbl.iter(A + "tc") for r in tc.iter(A + "rPr") if r.get("sz")]
            floor = min(self.label_floor / max(sizes or [18]), 1.0)
            factor = 1.0
            while factor > floor:
                factor = max(factor - 0.025, floor)
                _, trial = self.table_rows(t.tbl, t.deck, t.slide, factor * WIDTH_SAFETY)
                if not too_long(trial):
                    break
            sources = [x for x in (t.deck.default_text, t.deck.other_style(t.slide)) if x is not None]
            for old_tc, tc in zip(src.tbl.iter(A + "tc"), t.tbl.iter(A + "tc")):
                body = tc.find(A + "txBody")
                if body is None or "".join(old_tc.itertext()) == "".join(tc.itertext()):
                    continue
                for p in body.findall(A + "p"):
                    scale_paragraph_fonts(p, TextBody(t.deck, t.slide, body, sources), factor)
            self.record(t, "표 글자 축소", "%d%%" % round(factor * 100))
            _, lines = self.table_rows(t.tbl, t.deck, t.slide, WIDTH_SAFETY)
            if too_long(lines):
                self.record(t, "표 줄 수 초과", "일부 행이 원본보다 길어짐", "확인 필요")
        est_new, _ = self.table_rows(t.tbl, t.deck, t.slide, 1.0)
        old = [max(a, b) for a, b in zip(saved, est_src)]
        new = [max(a, b) for a, b in zip(saved, est_new)]
        if all(abs(a - b) <= self.TOL for a, b in zip(old, new)):
            return
        y_old, y_new, bands = src.y, src.y, []
        for old_h, new_h in zip(old, new):
            bands.append((y_old, y_old + old_h, y_new + new_h / 2 - (y_old + old_h / 2)))
            y_old += old_h
            y_new += new_h
        growth = sum(new) - sum(old)
        for o in self.shapes:
            base = self.src_of.get(id(o)) or o
            if o is t or o.in_group or not o.has_geom or overlap(base.x, base.right, src.x, src.right) <= 0 or base.y < src.y:
                continue
            center = base.y + base.h / 2
            shift = next((dy for a, b, dy in bands if a <= center < b), growth if center >= y_old else None)
            if shift is not None and abs(shift) > int(0.01 * EMU_IN):
                o.set_geometry(y=base.y + shift)
        t.set_geometry(h=src.h + growth)
        self.record(t, "표 위 도형 맞춤", "표 높이 %+.2fin" % (growth / EMU_IN))
        if t.bottom > self.limit_y:
            self.record(t, "표가 슬라이드 밖으로 나감", "", "확인 필요")

    def run(self):
        order = {"nowrap": 0, "small": 1, "table": 2, "body": 3}
        work = []
        for src, t in self.pairs:
            if src is None or not t.has_geom:
                continue
            if t.tbl is not None and src.tbl is not None:
                same = "".join(src.tbl.itertext()) == "".join(t.tbl.itertext())
                if not same:
                    work.append(("table", src, t))
                continue
            kind = kind_of(t)
            if kind and self.changed(src, t):
                work.append((kind, src, t))
            elif t.in_group and self.changed(src, t) and t.text_body is not None:
                self.record(t, "그룹 안 글상자", "자동 보정 대상에서 제외", "확인 필요")
        for kind, src, t in sorted(work, key=lambda w: order[w[0]]):
            {"nowrap": self.fix_nowrap, "small": self.fix_small, "table": self.fix_table, "body": self.fix_body}[kind](src, t)
        return self.rows


def ensure_norm_autofit(body_pr):
    node = body_pr.find(A + "normAutofit")
    if node is None:
        for child in list(body_pr):
            if local(child) in ("noAutofit", "spAutoFit"):
                body_pr.remove(child)
        node = etree.Element(A + "normAutofit")
        body_pr.insert(1 if body_pr.find(A + "prstTxWarp") is not None else 0, node)
    return node


def add_space_before(p, text_body, extra_pts):
    """문단 앞 간격을 늘린다. 기존 간격이 있으면 더한다. 스키마 순서를 지킨다."""
    style = text_body.para_style(p)
    kind, value = style["before"]
    lines = p.find(A + "pPr")
    if lines is None:
        lines = etree.Element(A + "pPr")
        p.insert(0, lines)
    current = value if kind == "pts" else value * LINE_FACTOR * 18
    node = lines.find(A + "spcBef")
    if node is None:
        node = etree.Element(A + "spcBef")
        pos = 1 if lines.find(A + "lnSpc") is not None else 0
        lines.insert(pos, node)
    for child in list(node):
        node.remove(child)
    etree.SubElement(node, A + "spcPts", val=str(int(round((current + extra_pts) * 100))))


def empty_arg(el):
    return el is None or not "".join(el.itertext()).strip()


def fix_empty_math(root):
    """원본 수식의 빈 칸(점선 상자)을 없앤다. 수식 글자와 뜻은 바뀌지 않는다."""
    count = 0
    names = {"sSubSup": ("sSubSupPr",), "sSub": ("sSubPr",), "sSup": ("sSupPr",)}
    for el in list(root.xpath("//m:sSubSup[not(ancestor::mc:Fallback)]|//m:sSub[not(ancestor::mc:Fallback)]|//m:sSup[not(ancestor::mc:Fallback)]", namespaces=NS)):
        name = local(el)
        sub, sup = el.find(M + "sub"), el.find(M + "sup")
        sub_empty, sup_empty = sub is not None and empty_arg(sub), sup is not None and empty_arg(sup)
        if name == "sSubSup" and sub_empty != sup_empty:
            kept = "sSup" if sub_empty else "sSub"
            el.remove(sub if sub_empty else sup)
            el.tag = M + kept
            pr = el.find(M + "sSubSupPr")
            if pr is not None:
                pr.tag = M + kept + "Pr"
                for child in pr.findall(M + "alnScr"):
                    pr.remove(child)
            count += 1
        elif (name == "sSubSup" and sub_empty and sup_empty) or (name == "sSub" and sub_empty) or (name == "sSup" and sup_empty):
            base = el.find(M + "e")
            parent = el.getparent()
            at = parent.index(el)
            for child in [c for c in base if not local(c).endswith("Pr")]:
                parent.insert(at, child)
                at += 1
            parent.remove(el)
            count += 1
    for el in list(root.xpath("//m:func[not(ancestor::mc:Fallback)]", namespaces=NS)):
        if empty_arg(el.find(M + "e")):
            fname = el.find(M + "fName")
            parent = el.getparent()
            at = parent.index(el)
            for child in [c for c in fname if not local(c).endswith("Pr")]:
                parent.insert(at, child)
                at += 1
            parent.remove(el)
            count += 1
    return count


def mark_no_proof(root):
    """변수 글자에 생기는 맞춤법 물결선을 끈다. 슬라이드쇼와 인쇄에는 영향이 없다."""
    count = 0
    for run in root.xpath("//a:r[not(ancestor::mc:Fallback)]", namespaces=NS):
        text = (run.findtext(A + "t") or "").strip()
        rpr = run.find(A + "rPr")
        if not text or rpr is None or re.search(r"[A-Za-z]{4,}", text) or HANGUL.search(text):
            continue
        if rpr.get("i") == "1" or rpr.get("baseline") not in (None, "0") or len(text) <= 3:
            if rpr.get("noProof") != "1":
                rpr.set("noProof", "1")
                count += 1
            rpr.attrib.pop("err", None)
    return count


def relax_latin_break(deck):
    """단어 중간 줄바꿈을 허용하는 한글 자료 설정(latinLnBrk)을 끈다."""
    count = 0
    for name in deck.data:
        if re.fullmatch(r"ppt/(presentation|slides/slide\d+|slideLayouts/slideLayout\d+|slideMasters/slideMaster\d+)\.xml", name):
            tree = deck.tree(name)
            for el in tree.iter():
                if isinstance(el.tag, str) and el.get("latinLnBrk") == "1":
                    el.set("latinLnBrk", "0")
                    count += 1
    return count


def audit(src_deck, deck, deck_ratio):
    """슬라이드별 예상 문제를 센다. 보정 전후를 같은 기준으로 비교한다."""
    issues = []
    tolerance = int(0.02 * EMU_IN)
    for index in range(len(deck.slides)):
        pairs = pair_shapes(collect_shapes(src_deck, src_deck.slides[index]), collect_shapes(deck, deck.slides[index]))
        for src, t in pairs:
            if src is None or t.text_body is None or t.in_group or not t.text() or src.text() == t.text() or not t.has_geom:
                continue
            ratio = shape_ratio(src, deck_ratio)
            lay = t.layout()
            if lay.broken_words:
                issues.append((index + 1, t.name, "단어 중간 끊김", "%d곳" % lay.broken_words))
            if t.wrap == "none":
                right = t.x + lay.max_width * EMU_PT + t.ins[0] + t.ins[2]
                if right > deck.slide_w:
                    issues.append((index + 1, t.name, "슬라이드 오른쪽 넘침", "%.2fin" % ((right - deck.slide_w) / EMU_IN)))
                continue
            kind = kind_of(t)
            top = t.y + t.ins[1]
            bottom = top + ratio * lay.last_text_bottom() * EMU_PT
            if kind == "small" and lay.lines > src.layout().lines and (bottom > t.bottom + tolerance or t.anchor == "ctr"):
                issues.append((index + 1, t.name, "글상자 넘침", "%d줄 → %d줄" % (src.layout().lines, lay.lines)))
            if bottom > deck.slide_h:
                issues.append((index + 1, t.name, "슬라이드 아래 넘침", "%.2fin" % ((bottom - deck.slide_h) / EMU_IN)))
            if kind != "body":
                continue
            src_lay = src.layout()
            src_top = src.y + src.ins[1]
            for src_o, o in pairs:
                if src_o is None or o is t or o.in_group or not o.visible() or not o.has_geom or o.y < t.y:
                    continue
                if overlap(o.x, o.right, t.x, t.right) <= 0.1 * min(o.w or 1, t.w or 1):
                    continue
                for k, para in enumerate(lay.paras):
                    if para.blank or k >= len(src_lay.paras):
                        continue
                    a, b = top + ratio * para.top * EMU_PT, top + ratio * para.bottom * EMU_PT
                    if overlap(a, b, o.y, o.bottom) <= 0.3 * (b - a):
                        continue
                    s0 = src_top + ratio * src_lay.paras[k].top * EMU_PT
                    s1 = src_top + ratio * src_lay.paras[k].bottom * EMU_PT
                    if overlap(s0, s1, src_o.y, src_o.bottom) <= 0.3 * (s1 - s0):
                        issues.append((index + 1, t.name, "도형과 겹침", o.name))
                        break
    return issues


def fix_layout(source_path, translated_path, output_path, csv_path=None, remove_empty_math=True, hide_proofing=True,
               min_body_pt=LOWER_BOUND_FONT_PT, min_label_pt=LOWER_BOUND_LABEL_PT):
    """번역본을 원본과 비교해 레이아웃을 고쳐 저장한다. 원문 글자, 수식 글자, 이미지는 바꾸지 않는다."""
    src_deck = Deck(source_path)
    deck = Deck(translated_path)
    if len(src_deck.slides) != len(deck.slides):
        raise ValueError("원본과 번역본의 슬라이드 수가 다릅니다: %d, %d" % (len(src_deck.slides), len(deck.slides)))
    ratios = []
    for index in range(len(src_deck.slides)):
        shapes = collect_shapes(src_deck, src_deck.slides[index])
        ratios += calibrate([(s, s) for s in shapes])
    deck_ratio = statistics.median(ratios) if ratios else 1.0
    before = audit(src_deck, deck, deck_ratio)
    math_before = {name: sorted(deck.tree(name).xpath("//m:t[not(ancestor::mc:Fallback)]/text()", namespaces=NS)) for name in deck.slides}
    rows = []
    breaks = relax_latin_break(deck)
    for index in range(len(deck.slides)):
        rows += SlideFixer(src_deck, deck, index, deck_ratio, min_label_pt, min_body_pt).run()
    empties = proofing = 0
    for name in deck.slides:
        root = deck.tree(name)
        if remove_empty_math:
            empties += fix_empty_math(root)
        if hide_proofing:
            proofing += mark_no_proof(root)
    for name in deck.slides:
        now = sorted(deck.tree(name).xpath("//m:t[not(ancestor::mc:Fallback)]/text()", namespaces=NS))
        if now != math_before[name]:
            raise RuntimeError("수식 글자가 달라졌습니다: %s" % name)
    after = audit(src_deck, deck, deck_ratio)
    with zipfile.ZipFile(translated_path) as zin, zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename in deck.trees and not info.filename.startswith("ppt/theme/"):
                data = etree.tostring(deck.trees[info.filename], xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=["slide", "shape", "action", "detail", "status"])
            writer.writeheader()
            writer.writerows(rows)
            for slide, shape, what, detail in after:
                writer.writerow({"slide": slide, "shape": shape, "action": what, "detail": detail, "status": "남은 문제 (추정)"})
    report = {
        "latin_break_settings_off": breaks, "empty_math_removed": empties, "proofing_off": proofing,
        "fixes": len(rows), "issues_before": len(before), "issues_after": len(after),
        "slides_with_issues_before": len({i[0] for i in before}), "slides_with_issues_after": len({i[0] for i in after}),
        "deck_ratio": round(deck_ratio, 3), "slides": len(deck.slides),
    }
    return report, rows, before, after

