"""
짝 목록 만들기: 한국어 화면과 영문 화면의 문장을 Claude에 보내, 어느 한국어 구가 어느 영어 구인지 받아 align_spec.json에 적는다.
(대응표의 재료. 수업 전에 페이지마다 한 번 만들어 두고, 사람이 검토한 뒤 align_phrases.py로 위치를 붙인다.)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\screen\\make_pairs.py                    align_spec.json에 아직 없는 페이지 전부
    python ..\\..\\scripts\\screen\\make_pairs.py page_07 page_08    특정 페이지만
    python ..\\..\\scripts\\screen\\make_pairs.py --show-prompt      API를 부르지 않고, 보낼 그림과 요청문만 저장

필요한 것: pages\\, work\\lines\\, screen_spec.json (render_en.py와 같은 입력), pip install anthropic
           API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
결과: align_spec.json (페이지마다 문단별 한국어 줄 글자와 짝 목록), work\\pairs\\ (보낸 그림, 모델 응답, 확인할 점)

모델에게 받는 것: 문단마다 (1) 화면의 한국어를 줄마다 그대로 적은 것, (2) [한국어 구, 영어 구] 짝 목록.
받은 뒤 확인하는 것: 줄 수와 단어 수가 화면과 맞는지, 짝의 글자가 화면 글자에 실제로 있는지. 안 맞는 것이 있으면 한 번 다시 요청하고,
그래도 안 맞는 짝은 빼고 적는다 (work\\pairs\\page_XX.json의 problems에 남는다).
페이지끼리는 서로 상관이 없으므로 여러 페이지를 동시에 요청한다.
"""
import argparse
import base64
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import align_phrases as ap_   # noqa: E402
import view                   # noqa: E402  (align_phrases가 scripts 폴더를 sys.path에 더해 둔다)
from view import px           # noqa: E402

AT_ONCE = 8            # 동시에 요청하는 페이지 수

PROMPT = """These images show one slide of a Korean university lecture.
Image 1: the whole slide, enlarged {scale}x.
Image 2: every Korean text line that is replaced by English on the English version of the slide, enlarged, one line per row.
Each row is labeled on the left: "P3 L1" means paragraph 3, line 1. A gray box labeled F1, F2, ... covers a formula that is
carried over to the English slide unchanged.

The English version of each paragraph reads:
{paras}

For every paragraph, return (1) the Korean text of each line and (2) which Korean phrase corresponds to which English phrase.
Return JSON only, in this form:
{{"paras": [{{"p": 3, "ko": ["text of line 1", "text of line 2"], "pairs": [["Korean phrase", "English phrase"]]}}]}}

Rules for "ko":
1. One string per row of image 2, in order. Transcribe exactly what the row shows, left to right. Do not correct or complete it.
2. Put one space wherever the row shows a gap between words, and no space where it does not (Korean particles stay attached).
3. A word may be cut at the end of a line and continue on the next line. Keep it cut at the same place.
4. Write a gray formula box as {{F1}}, {{F2}}, ... in its position. Write all other letters and symbols (X, Y, =, σ) as plain
   characters, with subscripts and superscripts as plain characters in reading order (mX, X2).
5. Ignore bullet marks at the left edge.

Rules for "pairs":
6. Copy the Korean phrase from this paragraph's "ko" text and the English phrase from this paragraph's English text above, character
   for character. Spaces are ignored when matching; case and punctuation are not. A Korean phrase may run across a line break.
7. Use short units, usually one to three words, so that an underline under a single Korean word can be moved to the matching
   English words. Split a long clause into several pairs instead of pairing it whole.
8. Cover as much of the Korean text as you can. Leave out particles and function words that have no counterpart ("의", "of", "and").
9. Phrases must not overlap each other, and each must occur exactly once in its paragraph. If the same words occur more than once,
   lengthen the phrase with a neighbouring word until it is unique.
10. Do not put {{F1}}-style boxes in pairs. They are matched automatically.
"""

RETRY = """Some entries do not match the slide or the text:
{problems}

Check the spacing in "ko" against image 2 (one space per visible gap, no extra spaces) and copy the phrases exactly.
Return the full corrected JSON for all paragraphs."""


def b64(img):
    return base64.standard_b64encode(cv2.imencode(".png", img)[1].tobytes()).decode()


def lines_image(img, infos, zoom=max(1, round(3 / view.K))):
    """문단의 한국어 줄을 한 줄씩 잘라 확대하고, 왼쪽에 "P3 L1" 이름표를 붙인 그림. 수식 조각은 회색 상자로 덮고 F1, F2로 표시한다."""
    font, rows = cv2.FONT_HERSHEY_SIMPLEX, []
    for info in infos:
        for li, l in enumerate(info["ko_lines"]):
            x0, x1 = max(0, l["x0"] - px(6)), min(img.shape[1], l["x1"] + px(6))
            y0, y1 = max(0, l["y0"] - px(2)), min(img.shape[0], l["y1"] + px(2))
            crop = cv2.resize(img[y0:y1, x0:x1], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
            for n, k, a, b in info["patches"]:
                if k != li: continue
                A, B = (a - x0) * zoom, (b - x0) * zoom
                crop[:, A:B] = (crop[:, A:B] * 0.25 + 150).astype(np.uint8)
                cv2.rectangle(crop, (A, 1), (B - 1, crop.shape[0] - 2), (90, 90, 90), 2)
                cv2.putText(crop, f"F{n}", (A + 6, crop.shape[0] // 2 + 9), font, 0.8, (0, 0, 0), 2, cv2.LINE_AA)
            left = np.full((crop.shape[0], 110, 3), 255, np.uint8)
            cv2.putText(left, f"P{info['para']} L{li + 1}", (4, crop.shape[0] // 2 + 8), font, 0.65, (0, 0, 160), 2, cv2.LINE_AA)
            rows.append(np.hstack([left, crop]))
            rows.append(np.full((10, 1, 3), 255, np.uint8))
    width = max(r.shape[1] for r in rows)
    return np.vstack([cv2.copyMakeBorder(r, 0, 0, 0, width - r.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for r in rows])


def parse(text):
    """모델 응답에서 문단 번호 → (ko 줄 목록, 짝 목록)."""
    a, b = text.find("{"), text.rfind("}")
    data = json.loads(text[a:b + 1])
    return {int(p["p"]): (list(p.get("ko") or []), list(p.get("pairs") or [])) for p in data["paras"]}


def check(img, infos, answer):
    """응답을 화면과 맞춰 본다. 돌려주는 값: 문단별 결과(쓸 수 있는 ko와 짝), 다시 물어볼 문제 목록."""
    entries, problems = [], []
    for info in infos:
        pi = info["para"]
        if pi not in answer:
            problems.append(f"P{pi}: missing from the answer"); continue
        ko, pairs = answer[pi]
        try:
            pa = ap_.align_para(img, info, ko, pairs)
        except ap_.AlignError as e:
            problems.append(f"P{pi}: {e}"); continue
        notes = [f"P{pi} {q}" for q in pa["problems"]]
        if pa["word_fit"] > ap_.FIT_WARN:
            notes.append(f"P{pi}: the spacing in \"ko\" does not match the gaps on the slide (word widths are off)")
        problems += notes
        entries.append({"lines": info["lines"], "ko": ko, "pairs": [[p["ko"], p["en"]] for p in pa["pairs"] if not p.get("auto")],
                        "cover": pa["ko_cover"], "margin": pa["word_split_margin"], "fit": pa["word_fit"]})
    return entries, problems


def no_ink_page(img, pens=None):
    """필기를 가려내지 않는 페이지인지: 바탕이 펜과 같은 색이거나 (표지 등), 필기가 없는 영상이다. 짝도 만들 필요가 없다."""
    return not view.usable_pens(img, pens)


def prompt_parts(img, infos, image_scale=2):
    """한 페이지에 대해 모델에 보낼 것: 확대한 화면, 줄별 그림, 요청문."""
    image_scale = round(image_scale / view.K, 2)
    page_img = cv2.resize(img, None, fx=image_scale, fy=image_scale, interpolation=cv2.INTER_CUBIC)
    rows_img = lines_image(img, infos)
    paras = "\n".join(f"P{q['para']} ({len(q['ko_lines'])} line{'s' if len(q['ko_lines']) > 1 else ''}): {q['en']}" for q in infos)
    return page_img, rows_img, PROMPT.format(scale=f"{image_scale:g}", paras=paras)


def ask(client, model, extra, img, infos, page_img, rows_img, prompt, log):
    """모델에 요청하고 응답을 화면과 맞춰 본다. 안 맞는 것이 있으면 한 번만 다시 요청한다.
    돌려주는 값: 문단별 결과, 남은 문제. 걸린 시간·토큰·응답은 log에 더한다."""
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64(page_img)}},
               {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64(rows_img)}},
               {"type": "text", "text": prompt}]
    messages = [{"role": "user", "content": content}]
    best = None
    for attempt in range(2):
        tic = time.time()
        msg = client.messages.create(model=model, max_tokens=8000, messages=messages, **extra)
        text = "".join(b.text for b in msg.content if b.type == "text")
        log["seconds"] += time.time() - tic
        log["input_tokens"] += msg.usage.input_tokens; log["output_tokens"] += msg.usage.output_tokens
        log["responses"].append(text)
        try:
            entries, problems = check(img, infos, parse(text))
        except Exception as e:
            entries, problems = [], [f"the answer could not be read as JSON ({type(e).__name__}: {e})"]
        if best is None or len(problems) < len(best[1]) or len(entries) > len(best[0]):
            best = (entries, problems)
        if not problems: break
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": RETRY.format(problems="\n".join("- " + q for q in problems))}]
    return best


def make_client():
    """API 키는 프로젝트 폴더의 .env에서 읽는다 (scripts 폴더의 apikey.py)."""
    import anthropic
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from apikey import require_key
    return anthropic.Anthropic(api_key=require_key(), max_retries=8)   # 요청이 몰려 거절되면 API가 알려 준 만큼 기다렸다가 다시 보낸다


def dump_spec(align):
    """align_spec.json을 사람이 고치기 쉬운 모양으로 쓴다 (짝 하나가 한 줄)."""
    j = lambda v: json.dumps(v, ensure_ascii=False)
    out = ["{"]
    for pn, (name, entries) in enumerate(align.items()):
        out.append(f" {j(name)}: [")
        for en, e in enumerate(entries):
            out += ["  {", f"   \"lines\": {j(e['lines'])},", f"   \"ko\": {j(e['ko'])},", "   \"pairs\": ["]
            out += [f"    {j(p)}{',' if k < len(e['pairs']) - 1 else ''}" for k, p in enumerate(e["pairs"])]
            out += ["   ]", "  }" + ("," if en < len(entries) - 1 else "")]
        out.append(" ]" + ("," if pn < len(align) - 1 else ""))
    out.append("}")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("only", nargs="*", help="처리할 페이지 이름 (예: page_07). 빼면 align_spec.json에 아직 없는 페이지 전부")
    ap.add_argument("--pages", default="pages"); ap.add_argument("--lines", default="work/lines")
    ap.add_argument("--spec", default="screen_spec.json"); ap.add_argument("--align", default="align_spec.json")
    ap.add_argument("--model", default="claude-opus-5-5", help="claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5(기본)")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=None, help="모델이 생각하는 양 (기본: 모델 기본값)")
    ap.add_argument("--image-scale", type=int, default=2, help="모델에 보낼 화면 확대 배율")
    ap.add_argument("--redo", action="store_true", help="align_spec.json에 이미 있는 페이지도 다시 만든다")
    ap.add_argument("--at-once", type=int, default=AT_ONCE, help=f"동시에 요청할 페이지 수 (기본 {AT_ONCE})")
    ap.add_argument("--show-prompt", action="store_true", help="API를 부르지 않고 보낼 그림과 요청문만 work/pairs에 저장")
    ap.add_argument("--from-response", default=None, metavar="폴더", help="API를 부르지 않고, 이 폴더의 page_XX.json에 저장된 응답으로 다시 확인한다")
    ap.add_argument("--work", default="work/pairs", help="보낸 그림과 응답을 남기는 폴더")
    args = ap.parse_args()

    spec = json.load(open(args.spec, encoding="utf-8"))
    align = json.load(open(args.align, encoding="utf-8")) if Path(args.align).exists() else {}
    work = Path(args.work); work.mkdir(parents=True, exist_ok=True)
    if not Path(args.align).exists() and not args.show_prompt:   # 받을 페이지가 하나도 없는 차시에도 빈 목록은 남긴다 (뒤 단계가 끝난 줄 안다)
        Path(args.align).write_text(dump_spec(align), encoding="utf-8")
    if not args.show_prompt and any(n not in spec for n in align):      # 페이지가 다르게 나뉘어 없어진 페이지
        align = {n: v for n, v in align.items() if n in spec}
        Path(args.align).write_text(dump_spec(align), encoding="utf-8")
    names = [n for n in spec if (n in args.only if args.only else (args.redo or n not in align))]
    if not names:
        print("만들 페이지가 없습니다. 이미 있는 페이지를 다시 만들려면 --redo 또는 페이지 이름을 주세요."); return
    client = make_client() if not args.show_prompt and not args.from_response else None
    extra = {"output_config": {"effort": args.effort}} if args.effort else {}
    total_in = total_out = 0

    def make(name):
        """한 페이지의 짝 목록. 돌려주는 값: (화면에 적을 말, 기록, 문단별 결과). 건너뛰는 페이지면 기록이 None."""
        img, _, infos = ap_.load_page(name, args.pages, args.lines, spec)
        if no_ink_page(img):
            return [f"{name}: " + ("바탕이 펜과 같은 색인 페이지라" if view.PENS else "필기가 없는 영상이라") + " 건너뜀 (필기를 가려내지 않는 페이지)"], None, None
        if not infos:
            return [f"{name}: 영어로 바꾼 문단이 없어 건너뜀"], None, None
        page_img, rows_img, prompt = prompt_parts(img, infos, args.image_scale)
        cv2.imencode(".png", rows_img)[1].tofile(str(work / f"{name}_lines.png"))
        if args.show_prompt:
            cv2.imencode(".png", page_img)[1].tofile(str(work / f"{name}_page.png"))
            (work / f"{name}_prompt.txt").write_text(prompt, encoding="utf-8")
            return [f"{name}: 문단 {len(infos)}개 → {work / (name + '_prompt.txt')}, {name}_page.png, {name}_lines.png"], None, None

        log = {"model": args.model, "effort": args.effort, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0, "responses": []}
        if args.from_response:
            saved = json.load(open(Path(args.from_response) / f"{name}.json", encoding="utf-8"))
            texts = saved.get("responses") or [saved["response"]]
            entries, problems = check(img, infos, parse(texts[-1]))
            log["responses"] = texts
        else:
            entries, problems = ask(client, args.model, extra, img, infos, page_img, rows_img, prompt, log)

        missing = [q["lines"] for q in infos if q["lines"] not in [e["lines"] for e in entries]]
        log.update(seconds=round(log["seconds"], 1), problems=problems, dropped_paras=missing,
                   paras=[{k: e[k] for k in ("lines", "cover", "margin", "fit")} for e in entries])
        said = [f"{name}: 문단 {len(entries)}/{len(infos)}개, 짝 {sum(len(e['pairs']) for e in entries)}개"
                + (f", 요청 {len(log['responses'])}번, {log['seconds']:.0f}초" if client else "")]
        said += ["  [확인] " + q for q in problems]
        said += [f"  [빠짐] 문단 {ln}: 화면과 맞지 않아 넣지 않음" for ln in missing]
        return said, log, [{k: e[k] for k in ("lines", "ko", "pairs")} for e in entries]

    pool = ThreadPoolExecutor(args.at_once)
    try:
        jobs = {pool.submit(make, name): name for name in names}
        for job in as_completed(jobs):
            name = jobs[job]
            said, log, entries = job.result()
            if log is not None:
                total_in += log["input_tokens"]; total_out += log["output_tokens"]
                json.dump(log, open(work / f"{name}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                align[name] = entries
                align = {n: align[n] for n in sorted(align)}     # 응답이 온 순서가 아니라 페이지 순서대로 적는다
                Path(args.align).write_text(dump_spec(align), encoding="utf-8")
            print("\n".join(said), flush=True)
    finally:
        pool.shutdown(cancel_futures=True)   # 오류로 멈추면 아직 보내지 않은 페이지는 요청하지 않는다
    if client:
        print(f"토큰 합계: 입력 {total_in}, 출력 {total_out}")
    if not args.show_prompt:
        print(f"완료 → {args.align}  (다음: align_phrases.py로 위치를 붙이고 align\\check 그림으로 확인)")


if __name__ == "__main__":
    main()
