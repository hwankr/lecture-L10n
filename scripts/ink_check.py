"""
잘못 옮겼을 수 있는 필기를 골라 "확인할 곳"으로 적어 둔다. 사람은 이것만 보고, 틀린 것은 웹에서 바로 고친다 (고친 것은 fixes.json: fixes.py).
필기 옮기기(move_ink.py)가 전체 영상을 만들 때마다 out\\ink_check.json에 적는다. 직접 실행하는 것은 그림 하나를 볼 때뿐이다.

    python ..\\..\\scripts\\ink_check.py --page 7 --at 2160.5 --out a.jpg     그 순간의 원본(위)과 결과(아래). 지금의 fixes.json대로 그린다

신호 (한 획에 여러 개일 수 있다):
    stay       글자가 영어로 바뀐 자리에 필기가 그대로 남아 있다
    part       옮긴 필기가 한국어 구의 일부만 가리키는데, 영어에서는 구 전체로 옮겼다
    two_lines  동그라미가 감쌀 영어 구가 두 줄로 나뉘었다
    many       필기 하나가 구를 셋 넘게 가리킨다
    lost       옮기면서 필기의 많은 부분이 사라졌다
    hand       사람이 고쳤다
같은 때에 가까이 그린 획은 한 곳(place)으로 묶는다.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixes      # noqa: E402
import move_ink   # noqa: E402
import view       # noqa: E402
from view import px   # noqa: E402

FILE = "ink_check.json"
GAP = 3.0       # 획 사이가 이보다 뜸하면(초) 다른 곳으로 센다
LETTERS = view.area(30)     # 필기가 지나간 자리에서 글자가 이만큼(픽셀) 바뀌었으면 제자리에 둔 것이 의심스럽다


def changed_letters(ko, en):
    """한국어 화면과 영문 화면에서 글자가 서로 다른 픽셀 (0/1)."""
    diff = cv2.absdiff(ko, en).max(axis=2) > 40
    ink = lambda im: cv2.absdiff(im, cv2.medianBlur(im, view.odd(21))) > 40   # noqa: E731
    gray = [cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) for im in (ko, en)]
    return ((ink(gray[0]) | ink(gray[1])) & diff).astype(np.uint8)


def on_changed(e, hot):
    """제자리에 둔 획이 가리키는 자리에서 바뀐 글자의 픽셀 수. 밑줄은 바로 위의 줄, 동그라미는 안쪽을 본다."""
    x0, y0, x1, y1 = e["mask_box"]
    m = np.zeros(hot.shape, np.uint8)
    m[y0:y1, x0:x1] = 1 if e["shape"] == "circle" else move_ink.mask_of(e)
    if e["shape"] != "circle":
        m = cv2.dilate(m, view.box(7))
        if e["shape"] == "underline": m[:-px(16)] |= m[px(16):].copy()
    return int((hot & m).sum())


def signs(e, plan, row, pair_by_id, hot):
    """획 하나의 신호들. plan: 옮기는 계획 (제자리면 None), row: 그 아래의 짝 (align_phrases.strokes_on_pairs)"""
    if plan is None: return ["stay"] if on_changed(e, hot) >= LETTERS else []
    if plan.get("hand"): return ["hand"]
    if plan.get("link") or row is None: return []
    out, pairs, b = [], [pair_by_id[i] for i in row["pairs"]], e["bbox"]
    if e["shape"] != "underline":
        for p in pairs:
            whole = sum(k[2] - k[0] for k in p["ko_boxes"])
            over = sum(max(0, min(k[2], b[2]) - max(k[0], b[0])) for k in p["ko_boxes"] if k[1] < b[3] and b[1] < k[3])
            if re.sub(r"\s", "", p["ko"]) != re.sub(r"\s", "", p["en"]) and over < 0.65 * whole: out.append("part"); break
        if e["shape"] == "circle" and any(len(move_ink.line_hulls(p["en_boxes"])) > 1 for p in pairs): out.append("two_lines")
        if len(pairs) >= 3: out.append("many")
    drawn = sum(int(s["part"].sum()) * (s["dx1"] - s["dx0"]) / max(1, s["sx1"] - s["sx0"]) for s in plan["segs"])
    if drawn < 0.6 * plan["kept"]: out.append("lost")
    return out


def near(a, b, far):
    return a[0] - far < b[2] and b[0] - far < a[2] and a[1] - far < b[3] and b[1] - far < a[3]


def visit_at(visits, page, t):
    return next((n for n, v in enumerate(visits) if v["page"] == page and v["start"] <= t < (v["end"] or 1e9)), None)


def places_of(marks, visits):
    """신호가 있는 획들을 곳으로 묶는다. 돌려주는 값: [{"page", "t": 다 그려져 있는 시각, "marks": [획 번호]}]"""
    groups = []
    for m in sorted((m for m in marks if m["signs"]), key=lambda m: m["t0"]):
        visit = visit_at(visits, m["page"], m["t0"])
        for g in reversed(groups[-6:]):
            if g["visit"] != visit or g["page"] != m["page"] or m["t0"] - g["last"] > GAP or m["t1"] > g["gone"]: continue
            if any(near(a, b, px(24)) for q in g["marks"] for a, b in ((q["box"], m["box"]), (q["now"] or q["box"], m["now"] or m["box"]))): break
        else:
            g = {"page": m["page"], "visit": visit, "marks": [], "last": 0.0, "gone": 1e9}
            groups.append(g)
        g["marks"].append(m); g["last"] = max(g["last"], m["t1"]); g["gone"] = min(g["gone"], m["erased"] or 1e9)
    out = []
    for g in groups:
        end = 1e9 if g["visit"] is None else visits[g["visit"]]["end"] or 1e9
        t = min(max(m["ready"] for m in g["marks"]) + 0.3, g["gone"] - 0.1, end - 0.2)
        out.append({"page": g["page"], "t": round(max(t, g["marks"][0]["t0"]), 2), "marks": [m["id"] for m in g["marks"]]})
    return sorted(out, key=lambda p: p["t"])


def save(pages, aligns, screens, events, visits, colors, under, path):
    """확인할 곳과, 웹에서 고치는 데 필요한 것(모든 획의 자리, 영문 화면의 낱말 자리)을 적는다. 돌려주는 값: 확인할 곳들
    screens: 페이지 번호 → (한국어 화면, 영문 화면)을 읽는 함수"""
    marks, words = [], {}
    for no, pg in sorted(pages.items()):
        here = [e for e in events if e["page"] == no]
        if not here: continue
        align = aligns.get(no) or {}
        pair_by_id = {p["id"]: p for pa in align.get("paras", []) for p in pa["pairs"]}
        words[str(no)] = [[w["text"], n, w["line"], w["box"]] for n, pa in enumerate(align.get("paras", [])) for w in pa.get("en_words", [])]
        plans, hot = {p["id"]: p for p in pg.plans}, changed_letters(*screens(no))
        for e in here:
            p = plans.get(e["id"]); box = move_ink.drawn_box(p) if p else e["bbox"]
            found = signs(e, p, pg.on.get(e["id"]), pair_by_id, hot)
            if pg.fixed.get(e["id"], {"do": "ok"})["do"] != "ok" and "hand" not in found: found.append("hand")      # "그대로 맞음"은 영상을 바꾸지 않는다
            row, en = pg.on.get(e["id"]), pg.targets.get(e["id"], {}).get("en", "")
            if row and p and not p.get("hand") and not p.get("link"): en = " + ".join(dict.fromkeys(pair_by_id[i]["en"] for i in row["pairs"]))      # 괄호 안에 원어를 적은 말은 짝 두 개가 같은 영어를 가리킨다
            marks.append({"id": e["id"], "page": no, "t0": round(e["t0"], 2), "t1": round(e["t1"], 2), "ready": round(max(e["t1"], e["decided"]), 2),
                          "erased": None if e["erased"] is None else round(e["erased"], 2), "shape": e["shape"], "box": [int(v) for v in e["bbox"]],
                          "now": None if box is None else [int(round(v)) for v in box], "moved": p is not None, "en": en, "signs": found})
    places = places_of(marks, visits)
    data = {"slide": list(view.RECT), "under": list(under), "colors": {str(n): list(c) for n, (_, c) in colors.items()},
            "visits": [[v["page"], round(v["start"], 2), None if v["end"] is None else round(v["end"], 2)] for v in visits], "places": places, "marks": marks, "words": words, "source": fixes.source()}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return places


def picture(args):
    """한 순간의 원본과 결과를 위아래로 붙인 그림. 결과는 고친 것(--fixes)대로 새로 그린다."""
    data = json.load(open(args.events, encoding="utf-8"))
    made = json.loads(sys.stdin.buffer.read().decode("utf-8")) if args.fixes == "-" else fixes.load(file=args.fixes)
    seen = json.load(open(Path("out") / FILE, encoding="utf-8")) if (Path("out") / FILE).is_file() else {}
    for n, c in seen.get("colors", {}).items(): move_ink.COLORS[int(n)] = tuple(c)
    if len(seen.get("under", [])) == len(move_ink.UNDER): move_ink.UNDER[:] = seen["under"]
    name, x, y, w, h = f"page_{args.page:02d}", *view.RECT
    ko, en = (move_ink.imread_any(Path(d) / f"{name}.png") for d in ("pages_ko", "prepared_en"))
    af = Path("align") / f"{name}.json"
    pg = move_ink.PageInk(args.page, ko, en, json.load(open(af, encoding="utf-8")) if af.exists() else None, data["events"], fixed=fixes.of_strokes(made["ink"], data["events"]))
    frame = move_ink.frame_at(move_ink.open_video(args.video), args.at)
    if frame is None: raise SystemExit("영상에서 이 시각의 장면을 읽지 못했습니다.")
    crop = frame[y:y + h, x:x + w].copy()
    return np.vstack([crop, pg.compose(crop, pg.alpha(crop), args.at, args.delay)])


def main():
    ap = argparse.ArgumentParser(description="한 순간의 원본(위)과 필기를 옮긴 결과(아래)를 그림으로 만든다.")
    ap.add_argument("--page", type=int, required=True); ap.add_argument("--at", type=float, required=True, help="시각(초)")
    ap.add_argument("--video", default="lecture01.mp4"); ap.add_argument("--events", default="ink/events.json")
    ap.add_argument("--delay", type=float, default=4.0, help="move_ink.py의 --delay와 같은 값")
    ap.add_argument("--fixes", default=fixes.FILE, help="사람이 고친 것 (fixes.py). -이면 표준 입력에서 읽는다 (웹이 쓴다)")
    ap.add_argument("--out", default="-", help="그림 파일. -이면 표준 출력으로 내보낸다 (웹이 쓴다)")
    args = ap.parse_args()
    ok, buf = cv2.imencode(".jpg", picture(args), [cv2.IMWRITE_JPEG_QUALITY, 92])
    if args.out == "-": sys.stdout.buffer.write(buf.tobytes())
    else: Path(args.out).write_bytes(buf.tobytes())


if __name__ == "__main__":
    main()
