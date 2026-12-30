"""
자막용 영어를 소리 내어 읽을 문장으로 바꾼다. (더빙 전 단계)

자막에는 f_X(x), 1/6, σ_X² 같은 표기가 들어 있어서 음성 합성기가 그대로 읽으면 어색하다.
숫자나 기호가 들어 있는 문장만 골라 Claude에 "읽는 말"로 바꿔 달라고 요청한다. (f_X(x) → f sub X of x)
나머지 문장은 자막 문장을 그대로 읽는다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\speech_text.py
    python ..\\..\\scripts\\speech_text.py --show-prompt     API를 부르지 않고, 보낼 내용만 출력

필요한 것: subs\\en.json (translate_subs.py 결과), pip install anthropic
           API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
결과: dub\\say.json   문장 번호별 읽을 문장 (바꾼 문장만 들어 있다)

중간에 멈춰도 다시 실행하면 끝난 문장은 건너뛴다. (처음부터 다시 하려면 --redo)
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

from translate_subs import AT_ONCE, ClaudeTranslator, TooLong, ask_all, clock   # 같은 scripts 폴더의 번역 스크립트에서 가져온다

BATCH = 20
# 숫자, 수식 기호, 영어 알파벳·문장 부호가 아닌 글자(σ, ², ≤ 등)가 있으면 바꿀 대상으로 본다
NEEDS_REWRITE = re.compile(r"[0-9_^=+*/()<>|\[\]{}~]|[^\x00-\x7F‘’“”—–…]")   # 둥근 따옴표, 줄표, 말줄임표는 제외

SYSTEM = """You prepare English lecture subtitles for a text-to-speech voice.

Rewrite each numbered line so that a speech synthesizer reads it the way a lecturer would say it aloud.
- Expand math notation and symbols into spoken words. Examples:
  f_X(x) -> f sub X of x;  F_X(b) - F_X(a) -> F sub X of b minus F sub X of a;  E(X) -> E of X;  m_X -> m sub X;
  σ_X² -> sigma X squared;  aX + b -> A X plus B;  X³ -> X cubed;  |X| -> the absolute value of X;
  P(X ≤ a) -> the probability that X is less than or equal to A;  1/6 -> one sixth;  1–6 -> one to six;
  Y = g(X) -> Y equals g of X;  ∫ -> the integral of;  [CH14.4.2C] -> chapter fourteen, problem four point two C.
- Write single-letter constants and variables as capital letters (A, B, X) so they are pronounced as letter names, not as words.
- The synthesizer cannot read Korean letters: write Korean words, romanized ones too, as they sound in simple English spelling (짝수 or jjaksu -> jahk-soo). Never start one with a doubled consonant (jj, kk, tt, pp, ss): the first letter is read out as a letter name.
- Plain numbers that a synthesizer already reads correctly (2016, 3.5, 47) can stay as digits.
- Change nothing else: same meaning, same order, no added or removed content. Keep it as short as the original.
- If a line needs no change, return it unchanged.

Reply with JSON only, no other text:
[{"id": 12, "say": "..."}, {"id": 15, "say": "..."}]
"""


def parse_reply(text, ids):
    found = re.search(r"\[.*\]", text, re.S)
    if not found:
        raise ValueError("응답에 JSON 배열이 없습니다")
    got = {}
    for item in json.loads(found.group(0)):
        if isinstance(item, dict) and str(item.get("say", "")).strip():
            try:
                num = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            if num in ids:
                got[num] = " ".join(str(item["say"]).split())
    return got


def build_request(units):
    return "Lines to rewrite:\n" + "\n".join(f"[{u['id']}] {u['en']}" for u in units) + "\n"


def rewrite(todo, translator, say, save, at_once=AT_ONCE):
    """문장들(todo)을 읽을 문장으로 바꿔 say에 넣는다. 응답이 올 때마다 save()를 부른다. 돌려주는 값: 바꾸지 못한 문장 번호들"""
    jobs = [(todo[k:k + BATCH], 0) for k in range(0, len(todo), BATCH)]   # (문장들, 다시 요청한 횟수)
    failed = []

    def ask(job):
        return parse_reply(translator(SYSTEM, build_request(job[0])), {u["id"] for u in job[0]})

    def receive(job, result):
        batch, tries = job
        got, again = {}, []
        try:
            got = result()
        except TooLong:
            if len(batch) > 1:   # 응답이 길이 제한에 걸리면 절반씩 나눠 다시 요청한다
                return [(batch[:len(batch) // 2], tries), (batch[len(batch) // 2:], tries)]
        except ValueError as e:
            print(f"  응답을 해석하지 못했습니다 ({e})")
        for u in batch:
            if u["id"] in got:
                say[str(u["id"])] = {"en": u["en"], "say": got[u["id"]]}
        left = [u for u in batch if u["id"] not in got]
        if left and tries < 2:
            again = [(left, tries + 1)]
        else:
            failed.extend(u["id"] for u in left)
        save()
        return again

    ask_all(jobs, ask, receive, at_once)
    return failed


def main():
    ap = argparse.ArgumentParser(description="자막용 영어를 읽을 문장으로 바꾸기")
    ap.add_argument("--src", default="subs/en.json", help="translate_subs.py가 만든 번역 결과")
    ap.add_argument("--out", default="dub/say.json")
    ap.add_argument("--model", default="claude-opus-5-5", help="claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=None, help="모델이 생각하는 양 (기본: 모델 기본값)")
    ap.add_argument("--redo", action="store_true", help="이미 바꾼 문장도 다시 요청")
    ap.add_argument("--at-once", type=int, default=AT_ONCE, help=f"동시에 보낼 요청 수 (기본 {AT_ONCE})")
    ap.add_argument("--show-prompt", action="store_true", help="API를 부르지 않고 첫 요청 내용만 출력")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")

    src = Path(args.src)
    if not src.exists():
        raise SystemExit(f"번역 결과를 찾지 못했습니다: {src} (먼저 translate_subs.py를 실행하세요)")
    units = [u for u in json.load(open(src, encoding="utf-8"))["units"] if u.get("en")]
    targets = [u for u in units if NEEDS_REWRITE.search(u["en"])]
    print(f"문장 {len(units)}개 중 숫자·기호가 있는 문장 {len(targets)}개")

    if args.show_prompt:
        print("\n===== 공통 지시 =====\n" + SYSTEM)
        print("===== 첫 요청 =====\n" + build_request(targets[:BATCH]))
        return

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # 저장 형식: {"문장 번호": {"en": 자막 문장, "say": 읽을 문장}}. 자막 문장이 그대로일 때만 이전 결과를 다시 쓴다
    say = {}
    if out.exists() and not args.redo:
        old = json.load(open(out, encoding="utf-8"))
        by_id = {str(u["id"]): u["en"] for u in units}
        say = {k: v for k, v in old.items() if by_id.get(k) == v.get("en")}
    todo = [u for u in targets if str(u["id"]) not in say]
    if not todo:
        print("바꿀 문장이 모두 준비되어 있습니다.")
    else:
        translator = ClaudeTranslator(args.model, args.effort)
        t0 = time.time()

        def save():
            out.write_text(json.dumps(say, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"[{len(say)} / {len(targets)}문장] {clock(time.time() - t0)} 지남", flush=True)

        failed = rewrite(todo, translator, say, save, args.at_once)
        say = {k: say[k] for k in sorted(say, key=int)}   # 응답이 온 순서가 아니라 문장 순서대로 적는다
        if failed:
            print(f"바꾸지 못한 문장: {failed} (더빙에서는 자막 문장을 그대로 읽습니다. 다시 실행하면 이 문장만 다시 요청합니다)")
        print(f"\n{clock(time.time() - t0)} 걸림, 입력 {translator.input_tokens:,} 토큰, 출력 {translator.output_tokens:,} 토큰")

    out.write_text(json.dumps(say, ensure_ascii=False, indent=1), encoding="utf-8")
    changed = sum(1 for v in say.values() if v["say"] != v["en"])
    print(f"읽을 문장 {len(say)}개 준비 (그중 자막과 달라진 문장 {changed}개)")
    for k in list(say)[:5]:
        print(f"  [{k}] {say[k]['en']}\n      → {say[k]['say']}")
    print(f"결과: {out}")


if __name__ == "__main__":
    main()
