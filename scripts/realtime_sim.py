"""
실시간 시뮬레이션: 녹화 영상을 실제 강의처럼 앞에서부터 한 프레임씩 넣으면서,
강의자료 없이 화면만 보고 새 페이지를 감지하고, 그 화면을 번역해 영어로 바꿔 내보낸다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\realtime_sim.py --translator claude --model claude-haiku-5-5 --end 624
    python ..\\..\\scripts\\realtime_sim.py --translator spec --fake-llm-sec 5        (API 없이 동작만 확인)

필요한 것: lecture01.mp4, ffmpeg, Tesseract OCR(kor 포함)
    claude 방식: pip install anthropic, API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
    spec 방식:   pages\\, screen_spec.json (사람이 써 둔 번역을 대신 사용)

결과 (runs\\rt_<이름>\\ 폴더):
    out.mp4        번역이 준비되기 전에는 원본, 준비된 뒤에는 영어 화면 + 필기
    events.csv     페이지가 바뀔 때마다: 시각, 새 페이지/다시 본 페이지, 번역에 걸린 시간
    page_XX_*.png  페이지별 기준 화면(ko)과 번역 화면(en), page_XX.json(번역 응답)

실시간 규칙: 매 프레임에서 그 시각까지 들어온 화면만 쓴다. 번역은 새 페이지가 뜬 순간 시작하고,
걸린 시간만큼 지난 뒤부터 영어 화면을 쓴다. 이미 본 페이지로 돌아오면 만들어 둔 것을 바로 쓴다.
"""
import argparse
import base64
import csv
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "screen"))
import detect_lines   # noqa: E402
import render_en      # noqa: E402
import view           # noqa: E402
from frames import color_args   # noqa: E402
from view import RECT, SMALL, px   # noqa: E402  영상 안 슬라이드 사각형, 페이지 비교용 축소 크기, 슬라이드 크기에 맞춘 픽셀 값

SAME_PAGE = 0.95              # 기준 화면과의 상관계수가 이 이상이면 같은 페이지 (실측: 같은 페이지 0.996 이상, 다른 페이지 0.88 이하)
STABLE_FRAMES = 3             # 화면이 이만큼 연속으로 멈춰 있어야 새 페이지로 확정 (전환 중 프레임 제외)

PROMPT = """The first image is one slide of a Korean university lecture (shown at {scale}x scale).
Below is the list of text lines found by OCR. Coordinates are in ORIGINAL pixels (image pixels / {scale}).
Lines marked "ko" contain Korean and must be replaced by English written in the same place.

{lines}

Return JSON only, in this form:
{{"paras": [{{"lines": [3, 4], "en": "English text", "bold": false, "align": "left"}}]}}

Rules:
1. One entry per paragraph that contains Korean. Cover every "ko" line exactly once; do not skip any, even short ones
   such as "Uniform (균일)". If a sentence or bullet wraps over several lines, list all of its
   line numbers in order as one paragraph. Include a following line without Korean only when it is the wrapped
   continuation of the same sentence (for example the closing half of a parenthesis). Never merge a Korean line with a
   separate English line that merely follows it; leave such English lines untouched.
2. Do not include lines that need no change (formulas, lines already fully in English). Also leave out logos and
   any "line" whose box is not a real line of text (OCR noise over pictures or decorations).
3. Write natural, concise technical English. It must fit in the same number of lines as the original, so prefer short
   wording. If the Korean is followed by its own English gloss in parentheses, write the term once.
   If the line starts with a list number such as "1." or "3.", keep that number at the start of the English.
4. Markup inside "en":
   - $X$ : a simple math symbol in italics. Subscripts and superscripts: $m_X$, $x^2$. Write symbols directly
     (σ, ≤, ∞), not LaTeX commands.
   - {{@k:a-b}} : keep the original pixels of a formula. The SECOND image shows every "ko" line enlarged, labeled
     L<number> on the left. Under each line, every separate piece of ink is underlined and numbered 0, 1, 2, ...
     (the two colors only alternate for readability). k is the index (0-based) of the line within this paragraph's
     "lines"; a-b are the first and last piece numbers (inclusive) that cover the formula and nothing else: no Korean
     character may fall inside the range. Read the numbers from the second image, not from the OCR tokens.
     Use this for anything with integrals, Greek letters, or stacked sub/superscripts. No spaces inside the braces.
   - {{r}}...{{/r}} : text that is red in the original.
5. "bold": true for slide titles and headers. "align": "center" only when the original text is centered in a box.
6. OCR text is unreliable, especially for formulas. Trust the image for content and the list for positions.
"""


def blue_mask(bgr):
    return view.pen_mask(bgr)


def prep(bgr):
    return cv2.GaussianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32), (3, 3), 0)


def similarity(small, small_blue, page):
    """필기(파란 펜)를 뺀 부분으로 기준 화면과의 상관계수를 계산한다."""
    keep = cv2.dilate(small_blue & cv2.bitwise_not(page["blue_small"]), np.ones((3, 3), np.uint8)) == 0
    hidden = view.cover_mask(small=True)
    if hidden is not None: keep &= ~hidden
    a = prep(small)[keep]; b = page["gray_small"][keep]
    a = a - a.mean(); b = b - b.mean()
    return float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))


def off_by(small, small_blue, page):
    """필기를 빼고도 다른 픽셀 수. 상관계수로는 안 보이는, 글머리표 한 줄이 더 나타난 것을 찾는다 (ink_events.py와 같은 규칙)."""
    return view.residue(prep(small), page["gray_small"], small_blue & cv2.bitwise_not(page["blue_small"]), small_blue)


def closest(small, small_blue, pages):
    """(이 화면과 가장 비슷한 페이지, 상관계수). 비슷한 페이지가 여럿이면 다른 픽셀이 가장 적은 것."""
    scored = [(similarity(small, small_blue, p), p) for p in pages]
    if not scored: return None, 0.0
    alike = [(s, p) for s, p in scored if s >= SAME_PAGE]
    if not alike: s, p = max(scored, key=lambda q: q[0]); return p, s
    s, p = min(alike, key=lambda q: off_by(small, small_blue, q[1])); return p, s


# ---------- 번역기 ----------

def lines_for_prompt(lines):
    out = []
    for i, l in enumerate(lines):
        toks = ", ".join(f'{a}-{b} "{t}"' for a, b, t in l["toks"])
        out.append(f'L{i} {"ko" if l["ko"] else "  "} box=[{l["x0"]},{l["y0"]},{l["x1"]},{l["y1"]}] tokens: {toks}')
    return "\n".join(out)


def line_pieces(ref, lines):
    """한글이 있는 줄마다, 떨어져 있는 글자 조각들의 가로 범위를 구한다. (수식 구간을 조각 번호로 지정받기 위함)"""
    pieces = {}
    for i, l in enumerate(lines):
        if not l["ko"] or l["y1"] - l["y0"] > px(75): continue
        t = render_en.tighten(ref, l)
        y0, y1 = max(0, t["y0"] - px(3)), min(ref.shape[0], t["y1"] + px(3))
        bg, _ = render_en.bg_color(ref, t["x0"], t["y0"], t["x1"], t["y1"])
        ink = render_en.text_mask(ref[y0:y1, t["x0"]:t["x1"]], bg, 150).any(axis=0)   # 진한 획만 본다: 붙어 보이는 글자도 나뉘도록
        runs, start, gap = [], None, 0
        for x, v in enumerate(ink):
            if v:
                if start is None: start = x
                end, gap = x, 0
            elif start is not None:
                gap += 1
                runs.append((t["x0"] + start, t["x0"] + end + 1)); start = None
        if start is not None: runs.append((t["x0"] + start, t["x0"] + end + 1))
        if runs: pieces[i] = {"runs": runs, "box": (t["x0"], y0, t["x1"], y1)}
    return pieces


def pieces_image(ref, pieces, zoom=max(1, round(3 / view.K))):
    """줄마다 확대해서, 조각 밑에 밑줄과 번호를 그린 그림을 만든다. (모델에게 보내는 두 번째 그림)"""
    font, rows = cv2.FONT_HERSHEY_SIMPLEX, []
    for i, pc in pieces.items():
        x0, y0, x1, y1 = pc["box"]; x0, x1 = max(0, x0 - px(6)), min(ref.shape[1], x1 + px(6))
        crop = cv2.resize(ref[y0:y1, x0:x1], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
        lab = np.full((32, crop.shape[1], 3), 255, np.uint8)
        for j, (a, b) in enumerate(pc["runs"]):
            X0, X1 = (a - x0) * zoom, (b - x0) * zoom; col = (190, 0, 0) if j % 2 == 0 else (0, 110, 0)
            cv2.line(lab, (X0, 3), (max(X1 - 2, X0 + 1), 3), col, 2)
            cv2.putText(lab, str(j), (max(0, (X0 + X1) // 2 - 4 * len(str(j))), 17 if j % 2 == 0 else 29), font, 0.4, col, 1, cv2.LINE_AA)
        left = np.full((crop.shape[0] + 32, 64, 3), 255, np.uint8)
        cv2.putText(left, f"L{i}", (4, crop.shape[0] // 2 + 8), font, 0.65, (0, 0, 0), 2, cv2.LINE_AA)
        rows.append(np.hstack([left, np.vstack([crop, lab])]))
    if not rows: return None
    W = max(r.shape[1] for r in rows); out = []
    for r in rows:
        out.append(np.hstack([r, np.full((r.shape[0], W - r.shape[1], 3), 255, np.uint8)]))
        out.append(np.full((10, W, 3), 255, np.uint8))
    return np.vstack(out)


def parse_spec(text, lines, right=RECT[2] - px(20), pieces=None):
    """모델 응답에서 JSON을 꺼내 render_en이 읽는 형식으로 바꾼다. 잘못된 문단은 버린다(원본 유지)."""
    data = json.JSONDecoder().raw_decode(text[text.index("{"):])[0]   # 첫 JSON만 읽는다 (뒤에 다른 글이 붙어 있어도 무시)
    paras, dropped = [], 0
    for p in data.get("paras", []):
        ids = p.get("lines", [])
        if not ids or not all(isinstance(i, int) and 0 <= i < len(lines) for i in ids) or not p.get("en"):
            dropped += 1; continue
        ok, en = True, p["en"]
        def to_pixels(mo):   # 조각 번호 → 가로 픽셀 범위
            nonlocal ok
            k, a, b = int(mo.group(1)), int(mo.group(2)), int(mo.group(3))
            runs = pieces.get(ids[k], {}).get("runs") if k < len(ids) else None
            if not runs or not (0 <= a <= b < len(runs)):
                ok = False; return ""
            return "{@%d:%d-%d}" % (k, max(0, runs[a][0] - 1), min(RECT[2], runs[b][1] + 1))
        en = re.sub(r"\{@?(\d+):(\d+)-(\d+)\}", r"{@\1:\2-\3}", en)      # @를 빼먹거나, 조각이 하나뿐일 때 끝 번호를 빼고 답하는 경우가 있다
        en = re.sub(r"\{@?(\d+):(\d+)\}", r"{@\1:\2-\2}", en)
        if re.search(r"\{@(?!\d+:\d+-\d+\})", en): ok = False        # 그 밖의 잘못된 표시
        if pieces is not None:
            en = re.sub(r"\{@(\d+):(\d+)-(\d+)\}", to_pixels, en)
        for k, a, b in re.findall(r"\{@(\d+):(\d+)-(\d+)\}", en):
            if int(k) >= len(ids) or not (0 <= int(a) < int(b) <= RECT[2]):
                ok = False
        if not ok:
            dropped += 1; continue
        q = {"lines": [[lines[i]["x0"], lines[i]["y0"], lines[i]["x1"], lines[i]["y1"]] for i in ids], "en": en}
        if p.get("bold"): q["b"] = True
        if max(0 if lines[i].get("asked") else lines[i]["y1"] - lines[i]["y0"] for i in ids) > px(75):   # 줄 하나로 보기엔 너무 큰 상자: 그림을 글자로 잘못 읽은 것
            dropped += 1; continue
        if p.get("align") == "center":
            lw = max(lines[i]["x1"] - lines[i]["x0"] for i in ids); cx = (lines[ids[0]]["x0"] + lines[ids[0]]["x1"]) / 2
            q["align"] = "center"; q["w"] = int(max(lw + px(60), min(2.2 * lw, 2 * (right - cx), 2 * cx)))
        paras.append(q)
    return paras, dropped


def page_right(lines):
    """영어를 쓸 수 있는 오른쪽 한계: 이 화면에서 글자가 가장 오른쪽까지 간 곳. 짧은 글뿐인 화면에서도 슬라이드의 85%까지는 쓴다 (다른 글과 그림은 render_en.room이 피한다)."""
    return min(RECT[2] - px(20), max(max(l["x1"] for l in lines) + px(8), round(0.85 * RECT[2]))) if lines else RECT[2] - px(20)


class ClaudeTranslator:
    def __init__(self, model, scale, effort=None):
        import anthropic
        from apikey import require_key   # 같은 scripts 폴더
        self.client = anthropic.Anthropic(api_key=require_key())   # 키는 프로젝트 폴더의 .env에서 읽는다
        self.model, self.scale = model, scale
        # effort: 답하기 전에 생각하는 양. 낮추면 빨라지고 정확도는 떨어질 수 있다. 지정하지 않으면 모델 기본값
        self.extra = {"output_config": {"effort": effort}} if effort else {}

    def __call__(self, ref, lines):
        up = cv2.resize(ref, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_CUBIC)
        b64 = lambda im: base64.standard_b64encode(cv2.imencode(".png", im)[1].tobytes()).decode()
        pieces = line_pieces(ref, lines); marks = pieces_image(ref, pieces)
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64(up)}}]
        if marks is not None:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64(marks)}})
        content.append({"type": "text", "text": PROMPT.format(scale=self.scale, lines=lines_for_prompt(lines))})
        msg = self.client.messages.create(model=self.model, max_tokens=8000, messages=[{"role": "user", "content": content}], **self.extra)
        text = "".join(b.text for b in msg.content if b.type == "text")
        try:
            paras, dropped = parse_spec(text, lines, page_right(lines), pieces)
        except Exception as e:
            raise RuntimeError(f"응답을 해석하지 못했습니다 ({type(e).__name__}: {e}). 응답 원문: {text[:500]!r}")
        self.last_marks = marks
        info = {"model": self.model, "input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens,
                "dropped_paras": dropped, "response": text}
        return paras, info


class SpecTranslator:
    """API 없이 동작만 확인하는 용도: 사람이 써 둔 screen_spec.json에서 같은 페이지의 번역을 가져온다."""
    def __init__(self, pages_dir, spec_file, fake_sec):
        self.spec = json.load(open(spec_file, encoding="utf-8")); self.fake = fake_sec
        self.refs = {}
        for name in self.spec:
            img = cv2.imdecode(np.fromfile(str(Path(pages_dir) / f"{name}.png"), dtype=np.uint8), cv2.IMREAD_COLOR)
            s = cv2.resize(img, SMALL, interpolation=cv2.INTER_AREA)
            self.refs[name] = {"gray_small": prep(s), "blue_small": cv2.dilate(blue_mask(s), np.ones((5, 5), np.uint8))}

    def __call__(self, ref, lines):
        s = cv2.resize(ref, SMALL, interpolation=cv2.INTER_AREA); sb = blue_mask(s)
        name, score = max(((n, similarity(s, sb, r)) for n, r in self.refs.items()), key=lambda x: x[1])
        if score < SAME_PAGE:
            return [], {"model": "spec", "note": "screen_spec.json에 없는 화면"}
        return self.spec[name]["paras"], {"model": "spec", "matched": name, "fake_sec": self.fake, "right": self.spec[name].get("right")}


class PreparedLookup:
    """번역하지 않는다. 미리 만들어 둔 영문 화면 중에서 지금 화면과 같은 페이지를 찾아 바로 꺼낸다."""
    def __init__(self, ko_dir, en_dir):
        self.pages = []
        for f in sorted(Path(ko_dir).glob("*.png")):
            en_path = Path(en_dir) / f.name
            if not en_path.exists(): continue
            ko = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
            s = cv2.resize(ko, SMALL, interpolation=cv2.INTER_AREA)
            self.pages.append({"name": f.stem, "gray_small": prep(s), "blue_small": cv2.dilate(blue_mask(s), np.ones((5, 5), np.uint8)),
                               "en": cv2.imdecode(np.fromfile(str(en_path), dtype=np.uint8), cv2.IMREAD_COLOR)})
        if not self.pages:
            raise SystemExit(f"준비된 화면을 찾지 못했습니다: {ko_dir}, {en_dir} (같은 이름의 PNG가 두 폴더에 있어야 합니다)")

    def lookup(self, ref):
        s = cv2.resize(ref, SMALL, interpolation=cv2.INTER_AREA); sb = blue_mask(s)
        best, score = closest(s, sb, self.pages)
        if score < SAME_PAGE:
            return None, {"model": "prepared", "note": "준비된 자료에 없는 화면", "score": round(score, 3)}
        return best["en"], {"model": "prepared", "matched": best["name"], "score": round(score, 3)}


def translate_page(ref, translator, fake_sec):
    """새 페이지 한 장을 번역한다. 단계별로 걸린 시간을 잰다."""
    if hasattr(translator, "lookup"):   # 준비된 자료: 글자 찾기와 번역 없이 바로 꺼낸다
        t0 = time.perf_counter()
        en, info = translator.lookup(ref)
        return en, {"ocr": 0.0, "llm": time.perf_counter() - t0, "render": 0.0}, dict(info, error=None if en is not None else info.get("note"), lines=0, paras=0)
    t0 = time.perf_counter()
    lines = detect_lines.detect(ref)
    t1 = time.perf_counter()
    try:
        paras, info = translator(ref, lines)
        err = None
    except Exception as e:   # 번역 실패 시 이 페이지는 원본 그대로 둔다
        paras, info, err = [], {}, f"{type(e).__name__}: {e}"
    t2 = time.perf_counter()
    en = None
    if paras:
        right = info.get("right") or page_right(lines)
        try:
            en, _ = render_en.render_page(ref, lines, paras, right)
        except (Exception, SystemExit) as e:
            err = f"render: {e}"
    t3 = time.perf_counter()
    times = {"ocr": t1 - t0, "llm": t2 - t1 + fake_sec, "render": t3 - t2}
    return en, times, dict(info, error=err, lines=len(lines), paras=len(paras))


# ---------- 메인 ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--translator", choices=["claude", "spec", "prepared"], default="claude")
    ap.add_argument("--prepared-ko", default="pages_ko", help="prepared 방식: 페이지를 알아보는 기준 화면 폴더")
    ap.add_argument("--prepared-en", default="prepared_en", help="prepared 방식: 미리 만들어 둔 영문 화면 폴더 (기준 화면과 같은 파일 이름)")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--image-scale", type=int, default=2, help="모델에 보낼 화면 확대 배율")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=None, help="모델이 생각하는 양 (기본: 모델 기본값)")
    ap.add_argument("--pages", default="pages"); ap.add_argument("--spec", default="screen_spec.json")
    ap.add_argument("--fake-llm-sec", type=float, default=0.0, help="spec 방식에서 번역 호출 시간을 가정해 더한다")
    ap.add_argument("--stream-delay", type=float, default=0.0, help="학생 화면을 전체적으로 늦춰 내보내는 시간(초). 이 안에 끝난 번역은 처음부터 영어로 보인다")
    ap.add_argument("--start", type=float, default=0.0); ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--name", default=None, help="결과 폴더 이름 (기본: rt_<번역기>)")
    ap.add_argument("--no-video", action="store_true", help="영상은 만들지 않고 측정만 한다")
    ap.add_argument("--stills", default=None, help="영상 대신 이 폴더의 화면 그림들을 한 장씩 번역만 해 본다 (모델 비교용)")
    args = ap.parse_args()

    tag = args.name or ((args.model.replace("claude-", "") + (f"-{args.effort}" if args.effort else "")) if args.translator == "claude" else args.translator)
    if args.translator == "claude": translator = ClaudeTranslator(args.model, args.image_scale, args.effort)
    elif args.translator == "prepared": translator = PreparedLookup(args.prepared_ko, args.prepared_en)
    else: translator = SpecTranslator(args.pages, args.spec, args.fake_llm_sec)

    if args.stills:
        files = sorted(Path(args.stills).glob("*.png"))
        if not files:
            raise SystemExit(f"화면 그림(PNG)을 찾지 못했습니다: {Path(args.stills).resolve()}  (차시 폴더에서 실행했는지 확인하세요)")
        out = Path("runs") / f"rt_{tag}_stills"; out.mkdir(parents=True, exist_ok=True); rows = []
        for f in files:
            ref = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
            en, times, info = translate_page(ref, translator, args.fake_llm_sec if args.translator == "spec" else 0.0)
            if en is not None: cv2.imwrite(str(out / f"{f.stem}_en.png"), en)
            json.dump(info, open(out / f"{f.stem}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            rows.append(dict(times, page=f.stem, total=sum(times.values()), in_tok=info.get("input_tokens", 0) or 0,
                             out_tok=info.get("output_tokens", 0) or 0, error=info.get("error") or ""))
            print(f"  {f.stem}: 글자 찾기 {times['ocr']:.1f}초 + 번역 {times['llm']:.1f}초 + 써넣기 {times['render']:.1f}초"
                  f" | 문단 {info.get('paras')}개, 버린 문단 {info.get('dropped_paras', 0)}개" + (f"  [실패: {info['error']}]" if info.get("error") else ""))
        with open(out / "stills.csv", "w", newline="", encoding="utf-8-sig") as fh:
            wr = csv.DictWriter(fh, fieldnames=["page", "ocr", "llm", "render", "total", "in_tok", "out_tok", "error"]); wr.writeheader()
            for r in rows: wr.writerow({k: (f"{v:.2f}" if isinstance(v, float) else v) for k, v in r.items()})
        tot = [r["total"] for r in rows]
        print(f"\n{len(rows)}장, 페이지당 평균 {np.mean(tot):.1f}초, 최대 {np.max(tot):.1f}초, 실패 {sum(1 for r in rows if r['error'])}개")
        print(f"토큰 합계: 입력 {sum(r['in_tok'] for r in rows)}, 출력 {sum(r['out_tok'] for r in rows)} → {out}")
        return

    out = Path("runs") / f"rt_{tag}"; out.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"영상을 열지 못했습니다: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    if args.start > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, args.start - 2) * 1000)
    writer = None if args.no_video else cv2.VideoWriter(str(out / "_video_only.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)

    x, y, w, h = RECT
    k3, k7, hidden = np.ones((3, 3), np.uint8), np.ones((7, 7), np.uint8), view.cover_mask()
    pages, cur, events = [], None, []
    prev_small, stable = None, 0
    first_t, count, frame_ms, korean_frames, slide_frames = None, 0, [], 0, 0

    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if t + 1e-3 < args.start: continue
        if args.end is not None and t >= args.end: break
        ok, frame = cap.retrieve()
        if not ok: break
        if first_t is None: first_t = t
        tic = time.perf_counter()
        crop = frame[y:y + h, x:x + w]
        small = cv2.resize(crop, SMALL, interpolation=cv2.INTER_AREA); small_blue = blue_mask(small)

        # 1) 지금 화면이 현재 페이지와 같은지 확인
        sim = similarity(small, small_blue, cur) if cur is not None else 0.0
        if sim >= SAME_PAGE and off_by(small, small_blue, cur) > view.NEW_PX: sim = 0.0     # 글머리표가 더 나타난 것
        if sim < SAME_PAGE:
            # 화면이 멈출 때까지 기다린다 (전환 중 프레임으로 판단하지 않기 위해)
            if prev_small is not None and np.abs(small.astype(np.int16) - prev_small).mean() < 2.0: stable += 1
            else: stable = 0
            if stable >= STABLE_FRAMES or cur is None:
                best, score = closest(small, small_blue, pages)
                if best is not None and score >= SAME_PAGE and off_by(small, small_blue, best) <= view.NEW_PX:
                    cur = best; sim = 1.0   # 이미 본 페이지: 만들어 둔 번역을 바로 쓴다
                    events.append({"t": t, "event": "revisit", "page": cur["id"], "ready_at": cur["ready_at"]})
                else:            # 새 페이지: 이 화면을 기준으로 삼고 번역을 시작한다
                    ref = view.fill_cover(render_en.clean_ink(crop.copy()))
                    rs = cv2.resize(ref, SMALL, interpolation=cv2.INTER_AREA)
                    cur = {"id": len(pages) + 1, "ref": ref, "gray_small": prep(rs),
                           "blue_small": cv2.dilate(blue_mask(rs), np.ones((5, 5), np.uint8)),
                           "blue": cv2.dilate(blue_mask(ref), k7)}
                    en, times, info = translate_page(ref, translator, args.fake_llm_sec if args.translator == "spec" else 0.0)
                    total = sum(times.values())
                    cur["en"] = None if en is None else en.astype(np.float32)
                    cur["ready_at"] = t + total if en is not None else float("inf")
                    pages.append(cur)
                    pid = f"page_{cur['id']:02d}"
                    cv2.imwrite(str(out / f"{pid}_ko.png"), ref)
                    if en is not None: cv2.imwrite(str(out / f"{pid}_en.png"), en)
                    json.dump(info, open(out / f"{pid}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                    events.append({"t": t, "event": "new", "page": cur["id"], "ocr": times["ocr"], "llm": times["llm"],
                                   "render": times["render"], "total": total, "ready_at": cur["ready_at"],
                                   "in_tok": info.get("input_tokens", ""), "out_tok": info.get("output_tokens", ""),
                                   "error": info.get("error") or ""})
                    print(f"  {int(t) // 60:02d}:{int(t) % 60:02d} 새 페이지 {cur['id']}: " + (f"준비된 화면 꺼내기 {times['llm'] * 1000:.0f}ms ({info.get('matched', '없음')})" if hasattr(translator, "lookup") else
                          f"글자 찾기 {times['ocr']:.1f}초 + 번역 {times['llm']:.1f}초 + 써넣기 {times['render']:.1f}초")
                          + (f"  [실패: {info['error']}]" if info.get("error") else ""))
                    sim = 1.0; tic = time.perf_counter()   # 번역 시간은 프레임 처리 시간에서 뺀다
                stable = 0
        prev_small = small.astype(np.int16)

        # 2) 번역이 준비됐으면 영어 화면 + 필기, 아니면 원본 그대로
        slide_frames += 1
        if cur is not None and cur.get("en") is not None and t + args.stream_delay >= cur["ready_at"] and sim >= SAME_PAGE:
            ink = blue_mask(crop) & cv2.bitwise_not(cur["blue"])
            ink = cv2.dilate(cv2.morphologyEx(ink, cv2.MORPH_CLOSE, k3), k3)
            alpha = (cv2.GaussianBlur(ink, (3, 3), 0).astype(np.float32) / 255.0)[..., None]
            if hidden is not None: alpha[hidden] = 1        # 교수 얼굴 화면은 원래 영상 그대로
            frame[y:y + h, x:x + w] = np.clip(cur["en"] * (1 - alpha) + crop.astype(np.float32) * alpha, 0, 255).astype(np.uint8)
        else:
            korean_frames += 1
        frame_ms.append((time.perf_counter() - tic) * 1000)
        if writer is not None: writer.write(frame)
        count += 1

    cap.release()
    if writer is not None: writer.release()
    if count == 0:
        raise SystemExit("처리한 프레임이 없습니다.")

    cols = ["t", "event", "page", "ocr", "llm", "render", "total", "ready_at", "in_tok", "out_tok", "error"]
    with open(out / "events.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=cols); wr.writeheader()
        for e in events:
            wr.writerow({k: (f"{v:.2f}" if isinstance(v, float) else v) for k, v in e.items()})

    new = [e for e in events if e["event"] == "new"]; tot = [e["total"] for e in new]
    print(f"\n구간 {first_t:.0f}~{first_t + count / fps:.0f}초, 프레임 {count}장 ({fps:.0f}fps)")
    print(f"새 페이지 {len(new)}개, 다시 본 페이지 {len(events) - len(new)}번")
    if tot:
        print(f"새 페이지 번역 시간: 평균 {np.mean(tot):.1f}초, 최대 {np.max(tot):.1f}초")
    print(f"번역 실패 {sum(1 for e in new if e['error'])}개")
    print(f"원본(한국어)이 보인 시간: {korean_frames / fps:.1f}초 / {slide_frames / fps:.0f}초 (화면 지연 {args.stream_delay:.0f}초 기준)")
    print(f"프레임 처리: 평균 {np.mean(frame_ms):.1f}ms, 상위 1% {np.percentile(frame_ms, 99):.1f}ms (실시간 한계 {1000 / fps:.0f}ms)")

    if writer is not None:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out / "_video_only.mp4"),
                        "-ss", f"{first_t:.3f}", "-t", f"{count / fps:.3f}", "-i", args.video,
                        "-map", "0:v", "-map", "1:a?", *color_args(args.video), "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "160k", str(out / "out.mp4")], check=True)
        (out / "_video_only.mp4").unlink(missing_ok=True)
        print(f"완료 → {out / 'out.mp4'}")


if __name__ == "__main__":
    main()
