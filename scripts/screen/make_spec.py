"""
화면 번역 사양 만들기: 영문 강의자료(PPTX)의 문장을 영상 화면의 줄 자리에 맞춰 screen_spec.json을 만든다.
(2번 과제의 화면 번역(realtime_sim.py의 claude 방식)에 "영문 강의자료의 문장을 그대로 쓴다"는 조건을 더한 것.
 강의자료와 영상 화면의 영어 문장이 서로 같아지고, 영문 강의자료를 사람이 고치면 화면에도 그 문장이 들어간다.)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\screen\\make_spec.py                    screen_spec.json에 아직 없는 페이지 전부
    python ..\\..\\scripts\\screen\\make_spec.py page_07 page_08    특정 페이지만 다시 (다른 페이지는 그대로 둔다)
    python ..\\..\\scripts\\screen\\make_spec.py --redo             모든 페이지를 다시 (영문 강의자료를 고친 뒤)
    python ..\\..\\scripts\\screen\\make_spec.py --screen-only      강의자료 없이, 화면에 보이는 글만 읽어 번역한다 (영상만 있을 때)
    python ..\\..\\scripts\\screen\\make_spec.py --show-prompt      API를 부르지 않고, 보낼 그림과 요청문만 work\\spec에 저장
    python ..\\..\\scripts\\screen\\make_spec.py --from-response work\\spec    저장된 응답으로 다시 만든다 (API 호출 없음)

필요한 것: pages\\, work\\lines\\ (extract_pages.py, detect_lines.py 결과)
           slides_ko.pptx, slides_en.pptx (translate_slides.py의 입력과 결과). 페이지 번호 = 슬라이드 번호로 본다. --screen-only면 필요 없다
           pip install anthropic, API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
결과: screen_spec.json   render_en.py가 읽는 번역 사양. 이미 있던 파일은 work\\spec\\screen_spec_before_날짜.json으로 남겨 둔다
      work\\spec\\        페이지별 응답과 기록(page_XX.json), 써넣어 본 화면(page_XX_en.png), 확인할 것 목록(report.txt)

확인할 것 목록(report.txt)에 남는 것:
    [다름]   화면의 글이 강의자료와 다른 문단 (자료와 영상의 판이 다른 경우. 화면에 보이는 대로 번역한다)
    [화면만] 강의자료에 없는 화면 문단 (모델이 직접 번역한다)
    [자료만] 화면에서 찾지 못한 강의자료 문단
    [넘침]   영어가 길어 원래 줄 수에 들어가지 않은 문단 (글자를 줄여도 넘친 경우)
    [빠짐]   응답이 화면과 맞지 않아 넣지 못한 문단 (그 줄은 한국어로 남는다)

페이지끼리는 서로 상관이 없으므로 여러 페이지를 동시에 요청한다.
--screen-only에서는 문단마다 화면의 한국어도 함께 받아 적는다 ("ko". 영상만으로 강의자료를 만들 때 쓴다: build_deck.py).
글머리표가 하나씩 나타나는 슬라이드는 다 나타난 페이지만 번역한다 (덜 나타난 페이지에 옮겨 쓰는 것은 render_en.py가 한다: builds.py).
"""
import argparse
import base64
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import builds           # noqa: E402
import render_en        # noqa: E402
import realtime_sim as rs   # noqa: E402  요청문, 조각 그림, 응답 해석을 그대로 쓴다
import run_all          # noqa: E402
import view             # noqa: E402
from view import px     # noqa: E402

AT_ONCE = 8   # 동시에 요청하는 페이지 수

EXTRA = """
The lecturer's slide file has already been translated into English and reviewed by a person. Below are the paragraphs of
that file for this slide, in file order, as "S<number>: Korean source => English translation". Formulas appear there as
plain characters and may look garbled; ignore that.

{pairs}

Additional rules (they take priority over rule 3 where they conflict):
7. For each paragraph you return, find the S entry with the same Korean text. If there is one, use the wording of its
   English translation as it is: do not rephrase, reorder or shorten it. Only add the markup of rule 4 and drop a
   duplicated gloss. Add "src": <number> to the entry.
8. The screen may come from a different edition of the slide file. If the Korean on the screen differs from the S entry
   (different words, numbers, names, or parts missing), translate what the screen actually shows, reusing the S wording
   where it still applies, and add "diff": "<what differs, in a few words>" together with "src".
9. If no S entry matches a paragraph, translate it yourself and set "src": null.
The form becomes: {{"paras": [{{"lines": [3, 4], "en": "English text", "bold": false, "align": "left", "src": 5}}]}}
"""

EXTRA_SCREEN = """
There is no slide file for this lecture. The slide was captured from the lecture video, so it may be slightly blurred.

Additional rules:
7. Add "ko" to each entry: the Korean paragraph exactly as it is written on the slide, as one string. Read it from the
   image and correct the OCR errors. Use the same markup as in "en" (rule 4) for formulas, symbols and red text. It is used
   to rebuild the original slide as an editable file, so do not summarize it, and do not correct what the slide says.
8. The slides of this lecture start with these lines (OCR, may contain errors). They show the topic; use the standard
   English term of the field, the same one for the same concept on every slide:
{titles}
9. The OCR misreads some Korean lines as Latin letters and does not mark them "ko". The marks are only a hint: check every
   listed line against the first image, and include each line that shows Korean there, marked or not.
10. "bold" (this replaces rule 5 for it): true only if the original text is visibly heavier than the body text of this
   slide. A heading in the same weight as the body is not bold.
The form becomes: {{"paras": [{{"lines": [3, 4], "ko": "한국어 원문", "en": "English text", "bold": false, "align": "left"}}]}}
"""


def imread_any(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def imwrite_any(path, img):
    cv2.imencode(Path(path).suffix, img)[1].tofile(str(path))


def b64(img):
    return base64.standard_b64encode(cv2.imencode(".png", img)[1].tobytes()).decode()


def slide_pairs(ko_pptx, en_pptx):
    """슬라이드 번호별 [한국어, 영어] 문단 짝. (translate_slides.py와 같은 방식으로 짝짓는다)"""
    import translate_slides as ts
    pairs, problems = ts.paragraph_pairs(ko_pptx, en_pptx)
    return pairs, problems


def load_skipped(work):
    try:
        return json.load(open(Path(work) / "skipped.json", encoding="utf-8"))
    except (OSError, ValueError):
        return []


def page_number(name):
    return int(re.findall(r"\d+", name)[-1])


def first_lines(folder, names):
    """페이지마다 맨 위 줄 (제목). 강의자료가 없을 때 무엇에 대한 강의인지 알려 주는 데 쓴다."""
    out = []
    for name in names:
        try: lines = json.load(open(Path(folder) / f"{name}.json", encoding="utf-8"))
        except (OSError, ValueError): continue
        text = next((l["text"] for l in lines if len(l["text"]) > 3), "")
        if text and text not in out: out.append(text)
    return "\n".join("   - " + t[:80] for t in out[:80]) or "   (none)"


def prompt_parts(img, lines, pairs, scale, titles=None):
    """한 페이지에 대해 모델에 보낼 것: 확대한 화면, 줄별 조각 그림, 요청문, 조각 위치. titles를 주면 강의자료 없이 화면만 보고 번역하는 요청문이다."""
    scale = round(scale / view.K, 2)   # 슬라이드가 크게 나오는 영상은 그만큼 덜 키운다
    up = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    pieces = rs.line_pieces(img, lines)
    marks = rs.pieces_image(img, pieces)
    listing = "\n".join(f'S{k}: {json.dumps(r["ko"], ensure_ascii=False)} => {json.dumps(r["en"], ensure_ascii=False)}'
                        for k, r in enumerate(pairs, 1)) or "(this slide has no translated paragraphs in the file)"
    prompt = rs.PROMPT.format(scale=f"{scale:g}", lines=rs.lines_for_prompt(lines)) + (EXTRA.format(pairs=listing) if titles is None else EXTRA_SCREEN.format(titles=titles))
    return up, marks, prompt, pieces


BULLET = re.compile(r"\s*[-–—•·▪■□○●▶➢✓✔❖]\s+")


def read_response(text, lines, pieces, right):
    """응답을 render_en이 읽는 문단 목록으로 바꾼다. 문단마다 realtime_sim.parse_spec으로 확인하고, src와 diff를 따로 챙긴다."""
    data = json.JSONDecoder().raw_decode(text[text.index("{"):])[0]
    paras, notes, dropped = [], [], []
    for p in data.get("paras", []):
        try:
            got, _ = rs.parse_spec(json.dumps({"paras": [p]}, ensure_ascii=False), lines, right, pieces)
        except Exception:   # noqa: BLE001
            got = []
        if not got:
            dropped.append(p)
            continue
        first = lines[p["lines"][0]]["text"]
        if BULLET.match(got[0]["en"]) and not BULLET.match(first):      # 글머리 기호가 줄 상자 밖에 그대로 남아 있으면 한 번 더 쓰지 않는다
            got[0]["en"] = BULLET.sub("", got[0]["en"], count=1)
            if p.get("ko"): p = dict(p, ko=BULLET.sub("", p["ko"], count=1))
        if p.get("ko"):   # 화면의 한국어도 영어와 같은 표시(수식 조각, 빨간 글자)를 쓰므로 같은 방법으로 확인한다. 맞지 않으면 한국어만 뺀다
            try: ko, _ = rs.parse_spec(json.dumps({"paras": [dict(p, en=p["ko"])]}, ensure_ascii=False), lines, right, pieces)
            except Exception: ko = []   # noqa: BLE001
            if ko: got[0]["ko"] = ko[0]["en"]
        paras.append(got[0])
        src = p.get("src")
        notes.append({"src": src if isinstance(src, int) else None, "diff": (p.get("diff") or "").strip(), "lines": p.get("lines")})
    return paras, notes, dropped


def group_sizes(paras, tol=px(6)):
    """들여쓰기가 같은 문단끼리 묶는다 (render_en의 g). 묶인 문단은 영어를 같은 크기로 쓴다.
    문단마다 따로 줄이면 같은 수준의 글머리표인데도 글자 크기가 제각각이 되기 때문이다.
    왼쪽 끝(x0)이 tol픽셀 안에 있는 문단을 같은 수준으로 본다. 제목(굵게)과 가운데 정렬 문단은 묶지 않는다."""
    body = sorted((p for p in paras if not p.get("b") and p.get("align", "left") == "left"), key=lambda p: p["lines"][0][0])
    level, last = 0, None
    for p in body:
        x0 = p["lines"][0][0]
        if last is not None and x0 - last > tol:
            level += 1
        p["g"] = "abcdefghijklmnopqrstuvwxyz"[min(level, 25)]
        last = x0
    return paras


def ask_dropped(send, text, lines, pieces, right):
    """줄이나 조각 번호를 잘못 적어 버려지는 문단이 있으면, 쓸 수 있는 번호를 알려 주고 그 문단만 다시 받아 합친 응답을 돌려준다. 다시 받을 것이 없거나 또 틀리면 처음 응답 그대로."""
    try: dropped = [p for p in read_response(text, lines, pieces, right)[2] if p.get("lines") and p.get("en")]
    except Exception: return text   # noqa: BLE001
    if not dropped: return text
    ids = sorted({i for p in dropped for i in p["lines"] if isinstance(i, int)})
    have = "; ".join(f"L{i} has pieces 0-{len(pieces[i]['runs']) - 1}" if i in pieces else f"L{i} " + ("has no numbered pieces" if 0 <= i < len(lines) else "does not exist") for i in ids)
    try:
        again = send(text, "These paragraphs could not be used because a line number or a {@...} piece number in them does not exist (" + have
                     + "). Send only these paragraphs again with the numbers corrected, in the same JSON form:\n" + json.dumps({"paras": dropped}, ensure_ascii=False))
        fixed, data = (json.JSONDecoder().raw_decode(t[t.index("{"):])[0] for t in (again, text))
        if read_response(again, lines, pieces, right)[2]: return text
    except Exception: return text   # noqa: BLE001  다시 받지 못해도 나머지 문단은 쓴다
    data["paras"] = [p for p in data["paras"] if p not in dropped] + fixed["paras"]
    return json.dumps(data, ensure_ascii=False)


def right_edges(img, paras, tol=px(4)):
    """왼쪽 끝은 서로 다른데 오른쪽 끝이 맞고, 바로 오른쪽에 무엇인가가 붙어 있는 한 줄짜리 문단들은 오른쪽 정렬이다 (그림이나 숫자 왼쪽에 붙인 이름 등)."""
    def named(line):
        t = render_en.tighten(img, dict(zip(("x0", "y0", "x1", "y1"), line))); bg = render_en.bg_color(img, t["x0"], t["y0"], t["x1"], t["y1"])[0]
        lo, hi = render_en.room(img, t, bg); high = t["y1"] - t["y0"]
        return hi - t["x1"] < 1.5 * high < t["x0"] - lo
    one = [p for p in paras if len(p["lines"]) == 1 and p.get("align", "left") == "left" and not p.get("b") and named(p["lines"][0])]
    for p in one:
        x0, _, x1, _ = p["lines"][0]
        if any(abs(q["lines"][0][2] - x1) <= tol and abs(q["lines"][0][0] - x0) > 3 * tol for q in one) and not any(
                q is not p and abs(q["lines"][0][0] - x0) <= tol for q in paras): p["align"] = "right"
    return paras


def check_page(img, lines, paras, right):
    """써넣어 보고, 줄 수에 들어가지 않은 문단을 찾는다. (써넣은 화면, 넘친 문단 번호들)"""
    try:
        res, rep = render_en.render_page(img, lines, paras, right)
    except (Exception, SystemExit) as e:   # noqa: BLE001
        return None, [f"써넣기 실패: {e}"]
    # render_page의 기록은 써넣은 순서라 문단 순서와 다를 수 있어, 줄의 y로 찾는다
    over = [f"y={r['y']} ({r['lines']}줄)" for r in rep if not r["fits"]]
    return res, over


def same_words(spec, targets):
    """--screen-only: 여러 페이지에 똑같이 나오는 글(발표자 이름, 바닥글, 이어지는 제목)의 번역을 하나로 맞춘다. 페이지마다 따로 요청해 조금씩 다르게 나오기 때문이다.
    이번에 만들지 않은 페이지의 번역이 있으면 그것을, 없으면 가장 많이 나온 것을 쓴다."""
    said = {}
    for n in sorted(spec):
        for p in spec[n]["paras"]:
            if p.get("ko") and "{" not in p["ko"] + p["en"]: said.setdefault(p["ko"].strip(), []).append((n, p))
    for same in said.values():
        kept = [p["en"] for n, p in same if n not in targets]
        best = Counter(kept or [p["en"] for _, p in same]).most_common(1)[0][0]
        for n, p in same:
            if n in targets: p["en"] = best


def save_spec(path, spec, before, work, kept=[]):   # noqa: B006
    """번역 사양을 쓴다. 이전 것은 work에 남기고 (한 번 실행할 때 한 번), 번역이 달라진 페이지의 짝 목록은 지워 다시 받게 한다."""
    if path.exists() and not kept:
        kept.append(work / f"screen_spec_before_{datetime.now():%Y%m%d_%H%M%S}.json")
        kept[0].write_bytes(path.read_bytes())
        print(f"이전 {path} → {kept[0]}")
    kept.append(path)
    part = path.with_name(path.name + ".part")           # 쓰는 도중에 멈춰도 이전 것이 깨지지 않게
    part.write_text(json.dumps({n: spec[n] for n in sorted(spec)}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    part.replace(path)
    pairs, said = Path("align_spec.json"), lambda s, n: [(p["lines"], p["en"]) for p in s[n]["paras"]] if n in s else None     # noqa: E731
    align = run_all.load_json(pairs)
    stale = [n for n in align or {} if n in before and said(before, n) != said(spec, n)]
    if stale:
        from make_pairs import dump_spec
        pairs.write_text(dump_spec({n: v for n, v in align.items() if n not in stale}), encoding="utf-8")
        print(f"번역이 달라져 짝 목록을 다시 받을 페이지: {', '.join(stale)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("only", nargs="*", help="처리할 페이지 이름 (예: page_07). 빼면 screen_spec.json에 아직 없는 페이지 전부")
    ap.add_argument("--redo", action="store_true", help="screen_spec.json에 이미 있는 페이지도 다시 만든다")
    ap.add_argument("--pages", default="pages"); ap.add_argument("--lines", default="work/lines")
    ap.add_argument("--ko", default="slides_ko.pptx", help="한국어 강의자료")
    ap.add_argument("--en", default="slides_en.pptx", help="영문 강의자료 (translate_slides.py 결과. 사람이 고친 것도 된다)")
    ap.add_argument("--screen-only", action="store_true", help="강의자료 없이 화면에 보이는 글만 읽어 번역한다")
    ap.add_argument("--spec", default="screen_spec.json", help="결과 파일")
    ap.add_argument("--model", default="claude-opus-5-5", help="claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5(기본)")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=None, help="모델이 생각하는 양 (기본: 모델 기본값)")
    ap.add_argument("--image-scale", type=int, default=2, help="모델에 보낼 화면 확대 배율")
    ap.add_argument("--at-once", type=int, default=AT_ONCE, help=f"동시에 요청할 페이지 수 (기본 {AT_ONCE})")
    ap.add_argument("--show-prompt", action="store_true", help="API를 부르지 않고 보낼 그림과 요청문만 저장")
    ap.add_argument("--from-response", default=None, metavar="폴더", help="API를 부르지 않고, 이 폴더의 page_XX.json에 저장된 응답으로 다시 만든다")
    ap.add_argument("--work", default="work/spec", help="응답과 기록을 남기는 폴더")
    args = ap.parse_args()

    partial = builds.load(args.pages)
    names = sorted(p.stem for p in Path(args.pages).glob("page_*.png") if p.stem not in partial)
    if not names:
        raise SystemExit(f"화면 그림이 없습니다: {args.pages} (extract_pages.py를 먼저 실행)")
    for n in args.only:
        if n not in names:
            raise SystemExit(f"없는 페이지: {n}" + (f" ({partial[n]}가 덜 나타난 화면이라 따로 번역하지 않는다)" if n in partial else ""))
    spec_path = Path(args.spec)
    spec = json.load(open(spec_path, encoding="utf-8")) if spec_path.exists() else {}
    work = Path(args.work); work.mkdir(parents=True, exist_ok=True)
    skipped = set(load_skipped(work))   # 지난번에 "영어로 바꿀 문단 없음"으로 끝난 페이지
    boxes = run_all.load_json(work / "lines.json") or {}     # 페이지마다 번역을 받을 때의 줄 자리
    before = dict(spec)
    if not args.only and not args.show_prompt:               # 페이지가 다르게 나뉘어 없어진 것은 뺀다
        spec = {n: v for n, v in spec.items() if n in names}
    if args.only:
        targets = [n for n in names if n in args.only]
    elif args.redo or args.show_prompt:
        targets = names
    else:
        moved = set(run_all.moved_lines(Path(".")))          # 줄 자리가 달라졌으면 받아 둔 번역의 줄 번호가 맞지 않는다
        targets = [n for n in names if n not in spec and n not in skipped or n in moved]
    if not targets:
        if spec != before: save_spec(spec_path, spec, before, work)
        print("만들 페이지가 없습니다. 이미 있는 페이지를 다시 만들려면 --redo 또는 페이지 이름을 주세요."); return
    for f in () if args.screen_only else (args.ko, args.en):
        if not Path(f).is_file():
            raise SystemExit(f"강의자료가 없습니다: {f} (영상만으로 번역하려면 --screen-only)")
    pairs_all, problems = ({}, []) if args.screen_only else slide_pairs(args.ko, args.en)
    titles = first_lines(args.lines, names) if args.screen_only else None
    for q in problems:
        print("[확인] " + q)
    client = None
    if not args.show_prompt and not args.from_response:
        import anthropic
        from apikey import require_key
        client = anthropic.Anthropic(api_key=require_key(), max_retries=8)   # 요청이 몰려 거절되면 API가 알려 준 만큼 기다렸다가 다시 보낸다
    extra = {"output_config": {"effort": args.effort}} if args.effort else {}

    def ask(name):
        """한 페이지를 준비하고 모델에 요청한다. 돌려주는 값: (화면, 줄, 강의자료 문단, 조각, 응답, 기록). --show-prompt면 응답이 None."""
        img = render_en.clean_ink(imread_any(Path(args.pages) / f"{name}.png"))
        lines = json.load(open(Path(args.lines) / f"{name}.json", encoding="utf-8"))
        pairs = pairs_all.get(page_number(name), [])
        if args.screen_only and not args.from_response and not lines:   # 글이 없는 화면은 요청하지 않는다
            return img, lines, pairs, [], '{"paras": []}', {"model": None, "seconds": 0.0, "input_tokens": 0, "output_tokens": 0}
        up, marks, prompt, pieces = prompt_parts(img, lines, pairs, args.image_scale, titles)
        if marks is not None:
            imwrite_any(work / f"{name}_lines.png", marks)
        if args.show_prompt:
            imwrite_any(work / f"{name}_page.png", up)
            (work / f"{name}_prompt.txt").write_text(prompt, encoding="utf-8")
            print(f"{name}: 줄 {len(lines)}개, 강의자료 문단 {len(pairs)}개 → {work / (name + '_prompt.txt')}")
            return img, lines, pairs, pieces, None, None

        log = {"model": args.model, "effort": args.effort, "seconds": 0.0, "input_tokens": 0, "output_tokens": 0}
        if args.from_response:
            saved = json.load(open(Path(args.from_response) / f"{name}.json", encoding="utf-8"))
            text = saved["response"]
            log.update({k: saved[k] for k in ("model", "effort", "seconds", "input_tokens", "output_tokens") if k in saved})
        else:
            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64(up)}}]
            if marks is not None:
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64(marks)}})
            content.append({"type": "text", "text": prompt})
            tic = time.time()

            def send(*more):       # more: 앞서 받은 응답과 이어서 물을 말
                turns = [{"role": "user", "content": content}] + [{"role": r, "content": m} for r, m in zip(("assistant", "user"), more)]
                msg = client.messages.create(model=args.model, max_tokens=8000, messages=turns, **extra)
                log["input_tokens"] += msg.usage.input_tokens; log["output_tokens"] += msg.usage.output_tokens
                return "".join(b.text for b in msg.content if b.type == "text")
            text = ask_dropped(send, send(), lines, pieces, rs.page_right(lines))
            log["seconds"] = round(time.time() - tic, 1)
        return img, lines, pairs, pieces, text, log

    def save():
        (work / "skipped.json").write_text(json.dumps(sorted(skipped)), encoding="utf-8")
        (work / "lines.json").write_text(json.dumps(boxes), encoding="utf-8")
        if spec != before or not spec_path.exists(): save_spec(spec_path, spec, before, work)

    # 요청은 여러 페이지를 동시에 보내고, 받은 것은 페이지 순서대로 정리한다
    report, total_in, total_out = [], 0, 0
    pool = ThreadPoolExecutor(args.at_once)
    jobs = [pool.submit(ask, name) for name in targets]
    for name, job in zip(targets, jobs):
        try:
            img, lines, pairs, pieces, text, log = job.result()
        except BaseException:
            pool.shutdown(cancel_futures=True)   # 오류로 멈추면 아직 보내지 않은 페이지는 요청하지 않는다
            raise
        if text is None:
            continue
        if client:
            total_in += log["input_tokens"]; total_out += log["output_tokens"]

        right = rs.page_right(lines)
        try:
            paras, notes, dropped = read_response(text, lines, pieces, right)
        except Exception as e:   # noqa: BLE001
            json.dump(dict(log, response=text, error=f"{type(e).__name__}: {e}"), open(work / f"{name}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print(f"{name}: 응답을 해석하지 못해 건너뜀 ({type(e).__name__}: {e}). 이 페이지는 이전 내용을 그대로 둔다")
            report.append(f"[빠짐] {name}: 응답을 해석하지 못함")
            continue
        group_sizes(right_edges(img, paras))
        preview, over = check_page(img, lines, paras, right) if paras else (None, [])
        if paras and preview is None:           # 써넣을 수 없는 문단이 있으면 그것만 뺀다 (남겨 두면 영문 화면을 만들 때마다 멈춘다)
            bad = [p for p in paras if check_page(img, lines, [p], right)[0] is None]
            dropped = [*dropped, *({"en": p["en"], "error": over[0]} for p in bad)]
            paras = [p for p in paras if p not in bad]
            preview, over = check_page(img, lines, paras, right) if paras else (None, [])
        if preview is not None:
            imwrite_any(work / f"{name}_en.png", preview)

        used = {n["src"] for n in notes if n["src"]}
        items = []
        for p, n in zip(paras, notes):
            if n["diff"]:
                items.append(f"[다름] {name} S{n['src']}: {n['diff']} → {p['en']}")
            elif n["src"] is None and not args.screen_only:
                items.append(f"[화면만] {name}: {p['en']}")
            elif n["src"] is not None and not (1 <= n["src"] <= len(pairs)):
                items.append(f"[확인] {name}: 없는 문단 번호 S{n['src']} → {p['en']}")
        items += [f"[자료만] {name} S{k}: {r['ko']}" for k, r in enumerate(pairs, 1) if k not in used]
        items += [f"[넘침] {name} {o}" for o in over]
        items += [f"[빠짐] {name}: {json.dumps(d, ensure_ascii=False)}" for d in dropped]
        report += items

        json.dump(dict(log, response=text, notes=notes, dropped=dropped, right=right), open(work / f"{name}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if paras:
            spec[name] = {"right": right, "paras": paras}; skipped.discard(name)
        else:   # 영어로 바꿀 문단이 없는 페이지 (다음 실행에서 다시 요청하지 않도록 적어 둔다)
            spec.pop(name, None); skipped.add(name)
        boxes[name] = run_all.line_boxes(Path("."), name)
        save()                                  # 도중에 멈춰도 받은 페이지는 다시 요청하지 않게 페이지마다 적는다
        print(f"{name}: 문단 {len(paras)}개" + ("" if args.screen_only else f" (강의자료 문장 {len(used)}/{len(pairs)}개 사용)")
              + (f", {log['seconds']:.0f}초" if client else "") + (f", 확인할 것 {len(items)}건" if items else ""))
        for q in items:
            print("  " + q)

    if args.show_prompt:
        return
    if args.screen_only: same_words(spec, targets)
    save()
    with open(work / "report.txt", "a", encoding="utf-8") as f:   # 페이지를 나눠 실행해도 기록이 이어지게 덧붙인다
        f.write(f"# {datetime.now():%Y-%m-%d %H:%M} {' '.join(targets)}\n" + "".join(q + "\n" for q in report))
    if client:
        print(f"\n입력 {total_in:,} 토큰, 출력 {total_out:,} 토큰")
    print(f"결과: {spec_path} (페이지 {len(spec)}개), 확인할 것 {len(report)}건 → {work / 'report.txt'}")
    print("써넣어 본 화면은 work/spec/page_XX_en.png. 문장을 고치려면 screen_spec.json을 직접 고치거나 영문 강의자료를 고친 뒤 다시 실행한다.")


if __name__ == "__main__":
    main()
