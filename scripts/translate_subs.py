"""
전사 결과(subs\\ko.json)를 영어로 번역해 영어 자막을 만든다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\translate_subs.py --limit 30        앞의 30문장만 (동작 확인)
    python ..\\..\\scripts\\translate_subs.py                   전체
    python ..\\..\\scripts\\translate_subs.py --show-prompt     API를 부르지 않고, 보낼 내용만 출력

필요한 것: subs\\ko.json (transcribe.py 결과), pip install anthropic
           API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
           screen_spec.json, timeline.csv, terms_ko.txt가 있으면 번역의 참고 자료로 함께 보낸다 (없어도 된다).
결과: subs\\en.json   문장별 시각, 한국어 원문, 영어 번역, 모델이 확신하지 못한 곳의 메모
      subs\\en.srt    영어 자막

하는 일: 전사된 말을 문장 단위로 묶는다 → 20문장씩 번역을 요청한다 (슬라이드 내용과 앞뒤 문장을 함께 보냄)
        → 영어 문장을 자막 길이로 나누고 시간을 나눠 준다.
        묶음끼리는 서로의 번역을 보지 않으므로(앞뒤 문장은 한국어로 보낸다) 여러 묶음을 동시에 요청한다.
전사에는 잘못 받아쓴 단어가 있으므로, 번역할 때 문맥과 슬라이드를 보고 바로잡도록 요청한다.
중간에 멈춰도 다시 실행하면 번역이 끝난 문장은 건너뛴다. (처음부터 다시 하려면 --redo)
"""
import argparse
import csv
import json
import math
import re
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

import fixes   # 같은 scripts 폴더 (사람이 고친 문장)
from apikey import require_key   # 같은 scripts 폴더

BATCH = 20            # 한 번에 번역을 요청하는 문장 수
AT_ONCE = 12          # 동시에 보내는 요청 수
RETRIES = 8           # 요청이 몰려 거절되거나 연결이 끊기면 이 횟수까지 다시 보낸다 (기다리는 시간은 API가 알려 준 만큼)
BEFORE, AFTER = 5, 2  # 문맥으로 함께 보내는 앞뒤 문장 수 (번역 대상은 아님)
SENT_END = (".", "?", "!")
SHORT_CHARS = 6       # 이보다 짧은 조각("그렇죠?" 등)은 바로 앞 문장에 붙인다
LINE_CHARS = 42       # 자막 한 줄의 글자 수
CPS = 17              # 읽는 속도: 1초에 읽을 수 있는 글자 수
MIN_SHOW = 1.0        # 자막 하나가 떠 있는 최소 시간(초)

SYSTEM = """You translate the transcript of a Korean university lecture into English subtitles.

The transcript comes from automatic speech recognition, so it contains misrecognized words. Typical errors:
- English terms spoken with Korean pronunciation and written as meaningless Korean (e.g. "랜덤 변협", "랜덤베리블" = random variable; "민" or "min" = mean).
- Near-homophones (e.g. "일치함수" = 일차함수, a linear function; "고지곳대로" = 곧이곧대로).
- Spoken math written out letter by letter (e.g. "A, X, 플러스, B, Y" = aX + bY).

Rules:
- Each numbered line is one subtitle unit with its own timing. Return exactly one translation per line. Do not merge lines, split lines, or move content from one line to another. A sentence may run across several lines; translate each line as the matching part of that sentence. Read in order, those lines must still form one correct English sentence: keep who does what and how the parts relate ("using that, the transport layer / is defined", not "defines transport"), and do not repeat a "but" or "so" at the end of one line and the start of the next.
- First work out what the lecturer actually said, using the context and the slides, then translate that. Do not translate a garbled word literally.
- Write natural, concise English. Drop fillers and false starts. The duration of each line is given in seconds: a viewer has to read the subtitle in that time, so aim for at most about 15 characters per second and condense the wording when needed. Never drop a technical statement.
- Use the terminology and notation of the slides. Write math as notation, not words: aX + b, f_X(x), E(X), m_X, 1/6. Do not shorten ordinary words: "for example", not "e.g."; "communication", not "comm.".
- Use no Korean letters: the viewers cannot read them and the line is also read aloud. When the lecturer talks about a Korean word itself, romanize it and make its meaning clear (짝수 -> jjaksu, "even"). When the lecturer describes a drawn shape by a Korean letter, keep that meaning and name the shape instead ("ㄱ자 쓰면" -> "draw an upside-down L"); the speech recognizer may write such a letter as another short word ("그 쓰면", "글자 쓰면").
- Lines marked as context are there to help you; do not translate them.
- If a line is too garbled to be sure what was said, still give your best translation and add a short "note" saying what is uncertain.

Reply with JSON only, no other text:
[{"id": 12, "en": "..."}, {"id": 13, "en": "...", "note": "..."}]
"""


def clock(t):
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"


def build_units(segments):
    """단어를 문장 단위로 묶는다. 문장 부호나 전사 구간이 끝나는 곳에서 끊고, 아주 짧은 조각은 앞 문장에 붙인다."""
    pieces = []
    for seg in segments:
        if not seg["words"]:
            pieces.append({"start": seg["start"], "end": seg["end"], "ko": seg["text"]})
            continue
        cur = []
        for w in seg["words"]:
            cur.append(w)
            if w["word"].strip().endswith(SENT_END):
                pieces.append(cur)
                cur = []
        if cur:
            pieces.append(cur)

    units = []
    for p in pieces:
        if isinstance(p, list):
            p = {"start": p[0]["start"], "end": p[-1]["end"], "ko": "".join(w["word"] for w in p).strip()}
        prev = units[-1] if units else None
        if prev and len(p["ko"]) <= SHORT_CHARS and p["start"] - prev["end"] < 0.5:
            prev["ko"] += " " + p["ko"]
            prev["end"] = p["end"]
        elif p["ko"]:
            units.append(p)
    for i, u in enumerate(units, 1):
        u["id"] = i
    return units


def load_slides(spec_file):
    """screen_spec.json(사람이 다듬은 슬라이드 번역)에서 페이지별 영어 문장을 꺼낸다."""
    if not Path(spec_file).exists():
        return {}
    spec = json.load(open(spec_file, encoding="utf-8"))
    slides = {}
    import builds
    for name, full in builds.load(Path(spec_file).parent / "pages").items():   # 글머리표가 덜 나타난 페이지에는 다 나타난 페이지의 문장을 쓴다
        if full in spec: spec.setdefault(name, spec[full])
    for name, page in spec.items():
        lines = []
        for para in page.get("paras", []):
            text = re.sub(r"\{@[^}]*\}", "(formula)", para.get("en", ""))
            text = re.sub(r"\{/?[a-z0-9]+\}", "", text).replace("$", "").strip()
            if text:
                lines.append(text)
        num = re.findall(r"\d+", name)
        if num and lines:
            slides[int(num[-1])] = lines
    return slides


def load_timeline(path):
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8-sig") as f:
        return [(float(r["start_sec"]), float(r["end_sec"]), int(r["page"])) for r in csv.DictReader(f)]


def page_at(timeline, t):
    for start, end, page in timeline:
        if start <= t < end:
            return page
    return None


def build_system(slides, terms_file):
    text = SYSTEM
    if slides:
        text += "\nSlides shown in this lecture (English version):\n"
        for page in sorted(slides):
            text += f"[slide {page}]\n" + "\n".join("  " + line for line in slides[page]) + "\n"
    if terms_file and Path(terms_file).exists():
        terms = [t.strip() for t in Path(terms_file).read_text(encoding="utf-8-sig").splitlines() if t.strip()]
        text += "\nTerms and names used in this lecture, in their correct spelling:\n" + ", ".join(terms) + "\n"
    return text


def build_request(units, ids, timeline):
    """ids: 이번에 번역할 문장 번호. 앞뒤 문장을 문맥으로 덧붙인다."""
    by_id = {u["id"]: u for u in units}
    first, last = min(ids), max(ids)
    before = [by_id[i] for i in range(max(1, first - BEFORE), first)]
    after = [by_id[i] for i in range(last + 1, min(len(units), last + AFTER) + 1)]
    text = ""
    if before:
        text += "Context before (do not translate):\n" + "\n".join(f"[{u['id']}] {u['ko']}" for u in before) + "\n\n"
    text += "Lines to translate:\n"
    for i in ids:
        u = by_id[i]
        page = page_at(timeline, u["start"])
        where = f"slide {page}, " if page else ""
        text += f"[{u['id']}] ({where}{u['end'] - u['start']:.1f}s) {u['ko']}\n"
    if after:
        text += "\nContext after (do not translate):\n" + "\n".join(f"[{u['id']}] {u['ko']}" for u in after) + "\n"
    return text


def parse_reply(text, ids):
    """응답에서 JSON 배열을 꺼내 {문장 번호: 항목}으로 돌려준다. 요청하지 않은 번호와 빈 번역은 버린다."""
    found = re.search(r"\[.*\]", text, re.S)
    if not found:
        raise ValueError("응답에 JSON 배열이 없습니다")
    got = {}
    for item in json.loads(found.group(0)):
        if isinstance(item, dict) and str(item.get("en", "")).strip():
            try:
                num = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            if num in ids:
                got[num] = item
    return got


class TooLong(Exception):
    """응답이 길이 제한(max_tokens)에 걸려 중간에 잘렸다."""


class ClaudeTranslator:
    def __init__(self, model, effort=None):
        import anthropic
        self.client = anthropic.Anthropic(api_key=require_key(), max_retries=RETRIES)   # 키는 프로젝트 폴더의 .env에서 읽는다
        self.lock = threading.Lock()
        self.model = model
        # effort: 답하기 전에 생각하는 양. 지정하지 않으면 모델 기본값
        self.extra = {"output_config": {"effort": effort}} if effort else {}
        self.input_tokens = self.output_tokens = 0

    def __call__(self, system, user):
        msg = self.client.messages.create(model=self.model, max_tokens=8000, system=system,
                                          messages=[{"role": "user", "content": user}], **self.extra)
        with self.lock:   # 여러 요청이 동시에 끝나도 빠뜨리지 않고 더한다
            self.input_tokens += msg.usage.input_tokens
            self.output_tokens += msg.usage.output_tokens
        if msg.stop_reason == "max_tokens":
            raise TooLong()
        return "".join(b.text for b in msg.content if b.type == "text")


def ask_all(jobs, ask, receive, at_once=AT_ONCE):
    """요청을 at_once개씩 동시에 보낸다. ask(job)은 다른 스레드에서 돌고, 응답이 오는 대로 receive(job, 응답을 꺼내는 함수)를 부른다.
    receive가 돌려준 job들은 이어서 보낸다 (빠진 문장을 다시 요청할 때)."""
    pool = ThreadPoolExecutor(at_once)
    try:
        waiting = {pool.submit(ask, job): job for job in jobs}
        while waiting:
            for done in wait(waiting, return_when=FIRST_COMPLETED).done:
                for again in receive(waiting.pop(done), done.result):
                    waiting[pool.submit(ask, again)] = again
    finally:
        pool.shutdown(cancel_futures=True)   # 오류로 멈추면 아직 보내지 않은 요청은 보내지 않는다


def translate_all(units, translator, system, timeline, save, at_once=AT_ONCE, ids=None, tell=print):
    """번역이 없는 문장을 BATCH개씩 요청한다. 응답에서 빠진 문장은 그 문장만 두 번까지 다시 요청한다.
    ids를 주면 그 번호의 문장만 번역한다 (나머지는 앞뒤 문맥으로만 쓴다). 진행 상황은 tell로 알린다."""
    by_id = {u["id"]: u for u in units}
    todo = [u["id"] for u in units if not u.get("en") and (ids is None or u["id"] in ids)]
    jobs = [(todo[k:k + BATCH], 0) for k in range(0, len(todo), BATCH)]   # (문장 번호들, 다시 요청한 횟수)
    failed = []
    t0 = time.time()

    def ask(job):
        return parse_reply(translator(system, build_request(units, job[0], timeline)), set(job[0]))

    def receive(job, result):
        ids, tries = job
        got, again = {}, []
        try:
            got = result()
        except TooLong:
            if len(ids) > 1:   # 응답이 길이 제한에 걸리면 절반씩 나눠 다시 요청한다
                tell(f"  응답이 길어 잘렸습니다. {len(ids)}문장을 둘로 나눠 다시 요청합니다")
                return [(ids[:len(ids) // 2], tries), (ids[len(ids) // 2:], tries)]
        except ValueError as e:   # JSON이 깨진 응답도 여기로 온다 (json.JSONDecodeError는 ValueError의 한 종류)
            tell(f"  응답을 해석하지 못했습니다 ({e})")
        for num, item in got.items():
            by_id[num]["en"] = " ".join(str(item["en"]).split())
            if str(item.get("note", "")).strip():
                by_id[num]["note"] = str(item["note"]).strip()
        left = [i for i in ids if i not in got]
        if left and tries < 2:
            tell(f"  번역이 빠진 {len(left)}문장을 다시 요청합니다")
            again = [(left, tries + 1)]
        else:
            failed.extend(left)
        save()
        done = sum(1 for u in units if u.get("en"))
        tell(f"[{done} / {len(units)}문장] {clock(time.time() - t0)} 지남", flush=True)
        return again

    ask_all(jobs, ask, receive, at_once)
    if failed:
        tell(f"번역을 받지 못한 문장: {sorted(failed)} (다시 실행하면 이 문장만 다시 요청합니다)")
    return time.time() - t0


def split_even(text, n):
    """글을 단어 경계에서 길이가 비슷한 n조각으로 나눈다."""
    words = text.split()
    parts, cur, used = [], [], 0
    for i, w in enumerate(words):
        cur.append(w)
        used += len(w) + 1
        if len(parts) < n - 1 and i < len(words) - 1 and used >= (len(text) + 1) * (len(parts) + 1) / n:
            parts.append(" ".join(cur))
            cur = []
    parts.append(" ".join(cur))
    return parts


def to_cue_texts(text):
    """영어 문장을 자막 하나(최대 두 줄)에 들어가는 조각들로 나눈다. 조각마다 줄 목록을 돌려준다."""
    count = max(1, math.ceil(len(text) / (LINE_CHARS * 2)))
    while True:
        cues = [[p] if len(p) <= LINE_CHARS else split_even(p, 2) for p in split_even(text, count)]
        fits = all(len(line) <= LINE_CHARS + 4 for lines in cues for line in lines)
        if fits or count >= len(text.split()):
            return cues
        count += 1


def make_cues(units):
    """문장이 말해진 시간 안에서, 조각의 글자 수에 비례해 시간을 나눈다. 읽기에 짧으면 다음 자막 전까지 늘린다."""
    cues = []
    for u in units:
        if not u.get("en"):
            continue
        parts = to_cue_texts(u["en"])
        total = sum(len(" ".join(lines)) for lines in parts)
        t = u["start"]
        for lines in parts:
            share = (u["end"] - u["start"]) * len(" ".join(lines)) / total
            cues.append([t, t + share, lines])
            t += share
    for i, c in enumerate(cues):
        want = max(c[1], c[0] + max(MIN_SHOW, len(" ".join(c[2])) / CPS))
        nxt = cues[i + 1][0] if i + 1 < len(cues) else want
        c[1] = min(want, nxt) if nxt > c[0] else want
    return cues


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, (start, end, lines) in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(start)} --> {srt_time(end)}\n" + "\n".join(lines) + "\n\n")


def main():
    ap = argparse.ArgumentParser(description="전사 결과를 영어 자막으로 번역")
    ap.add_argument("--src", default="subs/ko.json", help="transcribe.py가 만든 전사 결과")
    ap.add_argument("--out", default="subs/en", help="결과 파일 이름 (확장자 제외)")
    ap.add_argument("--model", default="claude-opus-5-5", help="claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=None, help="모델이 생각하는 양 (기본: 모델 기본값)")
    ap.add_argument("--slides", default="screen_spec.json", help="슬라이드 영어 문장 (있으면 참고 자료로 보냄)")
    ap.add_argument("--timeline", default="timeline.csv", help="몇 초에 몇 페이지가 떠 있는지 (있으면 문장마다 페이지를 알려 줌)")
    ap.add_argument("--terms", default="terms_ko.txt", help="용어 목록 (있으면 참고 자료로 보냄)")
    ap.add_argument("--limit", type=int, default=None, help="앞에서부터 이 개수의 문장만 번역 (동작 확인용)")
    ap.add_argument("--at-once", type=int, default=AT_ONCE, help=f"동시에 보낼 요청 수 (기본 {AT_ONCE})")
    ap.add_argument("--redo", action="store_true", help="이미 번역된 문장도 다시 번역")
    ap.add_argument("--show-prompt", action="store_true", help="API를 부르지 않고 첫 요청 내용만 출력")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")

    src = Path(args.src)
    if not src.exists():
        raise SystemExit(f"전사 결과를 찾지 못했습니다: {src} (먼저 transcribe.py를 실행하세요)")
    units = build_units(json.load(open(src, encoding="utf-8"))["segments"])
    if args.limit:
        units = units[:args.limit]
    timeline = load_timeline(args.timeline)
    slides = load_slides(args.slides)
    system = build_system(slides, args.terms)
    print(f"문장 {len(units)}개, 슬라이드 {len(slides)}쪽 참고" + ("" if timeline else ", timeline.csv 없음"))

    if args.show_prompt:
        print("\n===== 공통 지시 =====\n" + system)
        print("===== 첫 요청 =====\n" + build_request(units, [u["id"] for u in units[:BATCH]], timeline))
        return

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out_json = out.with_suffix(".json")
    usage = {"input_tokens": 0, "output_tokens": 0, "seconds": 0.0}   # 여러 번에 나눠 실행해도 합쳐서 기록한다
    if out_json.exists() and not args.redo:   # 이전 실행에서 번역된 문장은 그대로 쓴다 (한국어 원문이 같을 때만)
        before = json.load(open(out_json, encoding="utf-8"))
        usage.update(before.get("usage") or {})
        old = {u["id"]: u for u in before.get("units", [])}
        for u in units:
            o = old.get(u["id"])
            if o and o.get("ko") == u["ko"] and o.get("en"):
                u["en"] = o.get("en_ai") or o["en"]       # 사람이 고친 문장은 아래에서 fixes.json을 보고 다시 넣는다
                if o.get("note"):
                    u["note"] = o["note"]

    result = {"source": str(src).replace("\\", "/"), "model": args.model, "effort": args.effort,
              "usage": usage, "units": units}

    def save():
        out_json.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    took = 0.0
    if any(not u.get("en") for u in units):
        translator = ClaudeTranslator(args.model, args.effort)
        took = translate_all(units, translator, system, timeline, save, args.at_once)
        usage["input_tokens"] += translator.input_tokens
        usage["output_tokens"] += translator.output_tokens
        usage["seconds"] = round(usage["seconds"] + took, 1)
        print(f"\n번역에 {clock(took)} 걸림, 입력 {translator.input_tokens:,} 토큰, 출력 {translator.output_tokens:,} 토큰")
    else:
        print("모든 문장이 이미 번역되어 있습니다. 자막 파일만 다시 만듭니다.")
    fixed = fixes.apply_subs(units, fixes.load()["subs"])
    if fixed: print(f"사람이 고친 문장 {fixed}개")
    save()

    cues = make_cues(units)
    write_srt(cues, out.with_suffix(".srt"))
    notes = [u for u in units if u.get("note")]
    if notes:
        print(f"\n모델이 확신하지 못한 곳 {len(notes)}건 (확인 필요):")
        for u in notes:
            print(f"  {clock(u['start'])} [{u['id']}] {u['ko']}\n      → {u['en']}\n      메모: {u['note']}")
    missing = sum(1 for u in units if not u.get("en"))
    print(f"\n문장 {len(units)}개 중 번역 {len(units) - missing}개, 자막 {len(cues)}개")
    print(f"결과: {out_json}, {out.with_suffix('.srt')}")


if __name__ == "__main__":
    main()
