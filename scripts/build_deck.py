"""
강의자료 파일 없이 영상만 있을 때, 영상 화면에서 강의자료(PPTX)를 만든다. 강의자료가 있으면 translate_slides.py가 그 파일을 번역한다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\build_deck.py

필요한 것: pages\\, work\\lines\\, screen_spec.json (extract_pages.py, detect_lines.py, make_spec.py --screen-only 결과), view.json
결과: slides_en.pptx        영문 강의자료
      slides_ko_video.pptx  영상에서 되살린 한국어 강의자료 (번역 사양에 화면의 한국어 "ko"가 있을 때)

슬라이드 한 장을 만드는 방법:
    - 바탕: 필기를 지운 화면에서 한국어 문단까지 지운 그림. 도형, 사진, 수식, 원래 영어인 글은 이 그림에 들어 있다.
    - 그 위에 문단마다 글상자를 원래 자리, 원래 크기로 놓는다. PowerPoint에서 고칠 수 있다.
    - 문장 속 수식은 화면에서 잘라 온 작은 그림이다. 글상자와 한 묶음이라 함께 움직인다.
    글머리표가 하나씩 나타나는 슬라이드는 다 나타난 것 한 장만 넣는다. 슬라이드 순서는 영상에 처음 나온 순서다.

영상 화면을 잘라 만든 것이라 바탕 그림은 영상만큼만 선명하다.
"""
import argparse
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import cv2

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "screen"))
import builds           # noqa: E402
import realtime_sim as rs   # noqa: E402
import render_en        # noqa: E402
from view import RECT, px   # noqa: E402

CX = 12192000                          # 슬라이드 너비 (EMU). 높이는 화면 비율대로
EMU = CX / RECT[2]                     # 화면 1픽셀
PT = EMU / 12700                       # 화면 1픽셀이 몇 포인트인지
ASCENT = 1.0                           # PowerPoint에서 맑은 고딕 글상자의 맨 위에서 첫 줄 기준선까지 (글자 크기에 대한 비율. 내보낸 그림에서 잰 값)
LINE = 1.3301                          # 맑은 고딕의 줄 높이
NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
emu = lambda v: int(round(v * EMU))


# ---------- 글상자 ----------

def run_xml(text, em, st, color, lang, math=False, spc=None):
    """같은 모양의 글자 한 토막."""
    lvl = st.get("lvl", 0) if math else 0
    face = "Cambria Math" if math else "맑은 고딕"
    slant = math and any("A" <= c <= "z" or "Ͱ" <= c <= "Ͽ" for c in text) and text not in render_en.UPRIGHT
    rgb = "FF0000" if st.get("r") else "%02X%02X%02X" % tuple(color)
    attrs = f'lang="{lang}" sz="{max(100, int(round(em * PT * 100)))}" b="{int(bool(st.get("b")))}" i="{int(slant)}"'
    if lvl: attrs += f' baseline="{30000 if lvl > 0 else -25000}"'
    if spc is not None: attrs += f' spc="{int(round(spc * PT * 100))}"'
    return (f'<a:r><a:rPr {attrs} dirty="0"><a:solidFill><a:srgbClr val="{rgb}"/></a:solidFill><a:latin typeface="{face}"/><a:ea typeface="맑은 고딕"/></a:rPr>'
            f'<a:t>{escape(text)}</a:t></a:r>')


ALGN = {0.0: "l", 0.5: "ctr", 1.0: "r"}

def para_shapes(q, img, lang, media, new_id):
    """문단 하나: 글상자와, 문장 속 수식 그림들. q는 render_page의 기록 (record["paras"]의 한 항목)."""
    em, em0, box, lines = q["em"], q["em0"], q["lines"], q["text"]
    bases = [box[min(i, len(box) - 1)]["bot"] - render_en.BASE_UP * em0 + max(0, i - len(box) + 1) * em0 * 1.2 for i in range(len(lines))]
    at, gap = {"center": 0.5, "right": 1.0}.get(q["align"], 0.0), render_en.font("sans", em).getlength("\u00a0")   # at: 정렬 기준이 줄의 어디인지 (왼쪽 0, 가운데 0.5, 오른쪽 1)
    anchor = lambda l: l["x0"] + (l["x1"] - l["x0"]) * at     # noqa: E731
    body, pics = "", []
    for i, line in enumerate(lines):
        slot = min(i, len(box) - 1)
        left = q["x"][slot] if not at else anchor(box[slot]) - q["widths"][i] * at
        if i: body += "<a:br/>"
        for n, (x, runs) in enumerate(line):
            if n: body += run_xml(" ", em, runs[0][2], q["color"], lang)
            cx = left + x
            for kind, val, st, w in runs:
                if kind == "patch":              # 수식 그림이 들어갈 만큼 글을 띄운다
                    k, a, b = val
                    y0, y1 = max(0, box[k]["y0"] - px(3)), min(img.shape[0], box[k]["y1"] + px(3))
                    pics.append((img[y0:y1, a:b], cx, y0 + box[slot]["bot"] - box[k]["bot"], b - a, y1 - y0))
                    many = max(1, round(w / gap))
                    body += run_xml("\u00a0" * many, em, st, q["color"], lang, spc=w / many - gap)
                else: body += run_xml(val, em, st, q["color"], lang, math=kind == "math")
                cx += w
    # 줄 간격은 원래 줄들의 간격. 한 줄이면 글꼴의 줄 높이 그대로
    pitch = max((bases[-1] - bases[0]) / (len(bases) - 1), 0.8 * em) if len(bases) > 1 else LINE * em       # 한 행의 두 조각을 묶은 문단이어도 글이 겹치지 않게
    space = f'<a:lnSpc><a:spcPct val="{int(round(pitch / (LINE * em) * 100000))}"/></a:lnSpc>'
    top, high = bases[0] - ASCENT * em - (pitch - LINE * em if len(bases) > 1 else 0), pitch * len(lines)
    width = max(q["w"][0], max(q["widths"])) + 0.5 * em
    x = anchor(box[0]) - width * at if at else q["x"][0]
    sid, name = new_id(), escape("".join(v if k != "patch" else "□" for _, rs_ in lines[0] for k, v, _, _ in rs_)[:30])
    shape = (f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="글 {sid}: {name.replace(chr(34), "")}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>'
             f'<a:xfrm><a:off x="{emu(x)}" y="{emu(top)}"/><a:ext cx="{emu(width)}" cy="{emu(high)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
             f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle/>'
             f'<a:p><a:pPr algn="{ALGN[at]}">{space}<a:spcBef><a:spcPts val="0"/></a:spcBef></a:pPr>{body}</a:p></p:txBody></p:sp>')
    if not pics: return shape
    x0, y0 = min([x] + [p[1] for p in pics]), min([top] + [p[2] for p in pics])
    x1, y1 = max([x + width] + [p[1] + p[3] for p in pics]), max([top + high] + [p[2] + p[4] for p in pics])
    for part, a, b, w, h in pics:
        pid = new_id()
        shape += (f'<p:pic><p:nvPicPr><p:cNvPr id="{pid}" name="수식 {pid}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="{media(part)}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                  f'<p:spPr><a:xfrm><a:off x="{emu(a)}" y="{emu(b)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    gid, at = new_id(), f'x="{emu(x0)}" y="{emu(y0)}"/>'
    ext = f'cx="{emu(x1 - x0)}" cy="{emu(y1 - y0)}"/>'
    return (f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{gid}" name="글과 수식 {gid}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off {at}<a:ext {ext}<a:chOff {at}<a:chExt {ext}</a:xfrm></p:grpSpPr>'
            f'{shape}</p:grpSp>')


# ---------- 파일 ----------

THEME = """<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Lecture"><a:themeElements><a:clrScheme name="Office"><a:dk1><a:srgbClr val="000000"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="44546A"/></a:dk2><a:lt2><a:srgbClr val="E7E6E6"/></a:lt2><a:accent1><a:srgbClr val="4472C4"/></a:accent1><a:accent2><a:srgbClr val="ED7D31"/></a:accent2><a:accent3><a:srgbClr val="A5A5A5"/></a:accent3><a:accent4><a:srgbClr val="FFC000"/></a:accent4><a:accent5><a:srgbClr val="5B9BD5"/></a:accent5><a:accent6><a:srgbClr val="70AD47"/></a:accent6><a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink></a:clrScheme><a:fontScheme name="Lecture"><a:majorFont><a:latin typeface="맑은 고딕"/><a:ea typeface="맑은 고딕"/><a:cs typeface=""/></a:majorFont><a:minorFont><a:latin typeface="맑은 고딕"/><a:ea typeface="맑은 고딕"/><a:cs typeface=""/></a:minorFont></a:fontScheme><a:fmtScheme name="Office"><a:fillStyleLst>{fill}</a:fillStyleLst><a:lnStyleLst>{line}</a:lnStyleLst><a:effectStyleLst>{effect}</a:effectStyleLst><a:bgFillStyleLst>{fill}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>""".format(
    fill='<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3, line='<a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>' * 3,
    effect="<a:effectStyle><a:effectLst/></a:effectStyle>" * 3)
TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'


def rels(items):
    return HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="{i}" Type="{REL}/{kind}" Target="{target}"/>' for i, kind, target in items) + "</Relationships>"


def write_pptx(path, slides, high):
    """slides: [(바탕 그림, [(render_page의 문단 기록), ...], 원래 화면), ...]의 XML과 그림을 파일 하나로 묶는다."""
    n, kinds = len(slides), "application/vnd.openxmlformats-officedocument.presentationml."
    with zipfile.ZipFile(path, "w") as z:
        def add(name, data, how=zipfile.ZIP_DEFLATED):   # 만든 시각을 적지 않아, 내용이 같으면 파일도 같다 (run_all.py가 바뀌었는지 본다)
            z.writestr(zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0)), data, how)

        over = [("/ppt/presentation.xml", kinds + "presentation.main+xml"), ("/ppt/slideMasters/slideMaster1.xml", kinds + "slideMaster+xml"),
                ("/ppt/slideLayouts/slideLayout1.xml", kinds + "slideLayout+xml"), ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml")]
        over += [(f"/ppt/slides/slide{i}.xml", kinds + "slide+xml") for i in range(1, n + 1)]
        add("[Content_Types].xml", HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>' + "".join(f'<Override PartName="{a}" ContentType="{b}"/>' for a, b in over) + "</Types>")
        add("_rels/.rels", rels([("rId1", "officeDocument", "ppt/presentation.xml")]))
        add("ppt/presentation.xml", HEAD + f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>'
                   + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 1}"/>' for i in range(1, n + 1)) + f'</p:sldIdLst><p:sldSz cx="{CX}" cy="{high}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        add("ppt/_rels/presentation.xml.rels", rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml")] + [(f"rId{i + 1}", "slide", f"slides/slide{i}.xml") for i in range(1, n + 1)]
                                                          + [(f"rId{n + 2}", "theme", "theme/theme1.xml")]))
        add("ppt/theme/theme1.xml", HEAD + THEME)
        add("ppt/slideMasters/slideMaster1.xml", HEAD + f'<p:sldMaster {NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{TREE}</p:spTree></p:cSld>'
                   '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
                   '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
        add("ppt/slideMasters/_rels/slideMaster1.xml.rels", rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]))
        add("ppt/slideLayouts/slideLayout1.xml", HEAD + f'<p:sldLayout {NS} type="blank" preserve="1"><p:cSld name="빈 화면"><p:spTree>{TREE}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
        add("ppt/slideLayouts/_rels/slideLayout1.xml.rels", rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]))
        for i, (back, paras, img, lang) in enumerate(slides, 1):
            links, count = [("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")], [1]

            def media(part):
                rid, name = f"rId{len(links) + 1}", f"image{i}_{len(links)}.png"
                add(f"ppt/media/{name}", cv2.imencode(".png", part)[1].tobytes(), zipfile.ZIP_STORED)
                links.append((rid, "image", f"../media/{name}"))
                return rid

            def new_id():
                count[0] += 1
                return count[0]
            rid = media(back)
            shapes = "".join(para_shapes(q, img, lang, media, new_id) for q in paras)
            add(f"ppt/slides/slide{i}.xml", HEAD + f'<p:sld {NS}><p:cSld><p:bg><p:bgPr><a:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></a:blipFill><a:effectLst/></p:bgPr></p:bg>'
                       f'<p:spTree>{TREE}{shapes}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
            add(f"ppt/slides/_rels/slide{i}.xml.rels", rels(links))


def make(names, args, spec, key, lang, path):
    """key("en" 또는 "ko")의 글을 써넣은 강의자료를 만든다. 돌려주는 값: 글상자 수"""
    slides, count = [], 0
    for name in names:
        img = render_en.clean_ink(builds.imread_any(Path(args.pages) / f"{name}.png"))
        paras = [dict(p, en=p[key]) for p in spec.get(name, {}).get("paras", []) if p.get(key)]
        record = {"blank": img, "paras": []}
        if paras:
            lines = json.loads((Path(args.lines) / f"{name}.json").read_text(encoding="utf-8"))
            render_en.render_page(img, lines, paras, spec[name].get("right", rs.page_right(lines)), record)
        slides.append((record["blank"], [q for q in record["paras"] if q["text"] and q["text"][0]], img, lang)); count += len(slides[-1][1])
    write_pptx(path, slides, emu(RECT[3]))
    return count


def main():
    ap = argparse.ArgumentParser(description="영상 화면에서 강의자료(PPTX) 만들기")
    ap.add_argument("--pages", default="pages"); ap.add_argument("--lines", default="work/lines")
    ap.add_argument("--spec", default="screen_spec.json")
    ap.add_argument("--out", default="slides_en.pptx"); ap.add_argument("--out-ko", default="slides_ko_video.pptx")
    args = ap.parse_args()
    spec, partial = json.loads(Path(args.spec).read_text(encoding="utf-8")), builds.load(args.pages)
    names = sorted((p.stem for p in Path(args.pages).glob("page_*.png") if p.stem not in partial), key=lambda n: int(n.split("_")[1]))
    if not names: raise SystemExit(f"화면 그림이 없습니다: {args.pages}")
    count = make(names, args, spec, "en", "en-US", args.out)
    print(f"{args.out}: 슬라이드 {len(names)}장, 고칠 수 있는 글상자 {count}개")
    if any(p.get("ko") for s in spec.values() for p in s["paras"]):
        count = make(names, args, spec, "ko", "ko-KR", args.out_ko)
        print(f"{args.out_ko}: 슬라이드 {len(names)}장, 고칠 수 있는 글상자 {count}개")


if __name__ == "__main__":
    main()
