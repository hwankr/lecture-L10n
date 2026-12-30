"""
현장 강의용 영어 자막을 시험한다. 아무것도 늦추지 않고, 말이 끝나기 전에 초안부터 띄운 뒤 고쳐 간다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\live_captions.py --device cuda                   처음 10분 (10분 넘게 걸린다)
    python ..\\..\\scripts\\live_captions.py --device cuda --minutes 1       1분만 (동작 확인)

필요한 것: live_speech.py와 같다 (음성 합성은 쓰지 않는다). 지연을 재려면 subs\\ko.json(단어별 시각)이 있어야 한다.
결과 (--out 폴더): events.json     화면에 뜬 자막이 바뀔 때마다의 기록
                   summary.json    말한 뒤 자막에 나오기까지 걸린 시간, 떴다가 바뀐 정도, 사용한 토큰
                   방식별 .ass     영상에 입혀 볼 자막 (말한 시각 기준, 늦추지 않음)

하는 일: 말하는 동안 0.6초마다 지금까지의 말을 전사하고, 말이 끊기면 그 구간 전체를 다시 전사한다.
        (구간 나누기와 전사는 live_speech.py와 같다) 전사할 때마다 번역해 자막에 반영한다.
자막을 띄우는 방식 (--tracks. 여러 개를 고르면 같은 음성으로 함께 잰다):
    append_sonnet, append_haiku   떠 있는 글은 그대로 두고 뒤에만 이어 쓴다. 뜻이 틀렸을 때만 그 줄을 고친다 (기본)
    draft_sonnet, draft_haiku     초안을 띄우고 매번 새 번역으로 바꾼다. 확정은 Sonnet. 빠르지만 글이 자주 바뀐다
    final_only                    말이 끝난 뒤에만 띄운다. 글이 바뀌지 않지만 느리다
"""
import argparse
import json
import queue
import re
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import live_speech as ls               # 같은 scripts 폴더
import translate_subs as ts

FIRST = 0.8         # 말을 시작하고 이만큼(초) 지나면 첫 초안을 만든다
STEP = 0.6          # 초안을 다시 만드는 간격(초)
NEW_CHARS = 3       # 앞 초안보다 글자가 이만큼 늘었을 때만 번역을 다시 요청한다
HISTORY = 6         # 함께 보내는 앞 구간 수
LINE_CHARS, LINES = 78, 3   # 자막 한 줄의 글자 수, 화면에 남겨 두는 줄 수

SYSTEM = """You write live English captions for a Korean university lecture, for students sitting in the classroom. They read the captions while the lecturer is still speaking.

Each request gives the recent lines (Korean, and the English on screen) and the line being spoken now. The current line is either UNFINISHED (the lecturer is still speaking, and the last words may be cut off or misheard) or FINISHED.

Rules:
- Write the English for the current line only, for what has been said so far. Never add content that has not been said. The line may start or stop in the middle of a sentence.
- Korean puts the verb last. While the verb has not come, write the part you have as a phrase that can be continued. Do not guess the verb.
- If an English draft of the current line is already on screen, students are reading it. Keep its words and continue after them. Change them only where they are wrong or where the finished line would not read as English.
- The line must follow on from the previous English line. When it opens with the verb that completes the previous line, complete that sentence naturally: after "the basic knowledge and theory of probability", "습득하겠습니다" becomes "is what we will learn." and not "We will acquire."
- The Korean comes from automatic speech recognition and contains misrecognized words: English terms written as meaningless Korean ("랜덤 변협", "랜덤베리블" = random variable; "민" = mean), near-homophones ("일치함수" = 일차함수, a linear function), spoken math written letter by letter ("A, X, 플러스, B, Y" = aX + bY). Work out from the context and the slides what the lecturer said, then translate that.
- Write short, natural English. Drop fillers and false starts. Never drop a technical statement.
- Use the terminology and notation of the slides. Write math as notation: aX + b, f_X(x), E(X), m_X, 1/6.
- Write no notes or explanations. Write no Korean characters. When the lecturer talks about a Korean word itself, write "the Korean term".

Reply with one line and nothing else:
EN: the English for the current line
If there is nothing to show yet, reply "EN: -".
"""
APPEND = """You write live English captions for a Korean university lecture, for students sitting in the classroom. The captions roll on like a live broadcast: words that are on screen stay there, and you only add words after them.

Each request gives the recent lines (Korean, and the English on screen) and the line being spoken now, with the English already on screen for it. The current line is either UNFINISHED (the lecturer is still speaking, and the last words may be cut off or misheard) or FINISHED.

Rules:
- Work like a simultaneous interpreter. Add English only for the Korean of the current line that the screen does not cover yet. Never repeat what is on screen, and never add content that has not been said.
- Your words are placed directly after the last English word on screen, which is the end of this line, or the end of the previous line when this line has nothing yet. The whole must read as one correct English text, so continue an open sentence, or start a new one if the last one is complete.
- Korean puts the verb last and modifiers first. Choose openings that can be continued in Korean order ("What this shows is", "As for the mean,"). While a line is UNFINISHED and the new words only make sense together with words still to come, wait: reply "ADD: -". Do not guess the verb. When a whole phrase is already clear, do not wait.
- When a line is FINISHED, everything said in it must be covered after your words. When it already is, reply "ADD: -".
- When a line opens with the verb that completes the previous line, complete that sentence: after "the basic knowledge and theory of probability", "습득하겠습니다" adds "is what we will learn."
- The Korean comes from automatic speech recognition and contains misrecognized words: English terms written as meaningless Korean ("랜덤 변협", "랜덤베리블" = random variable; "민" = mean), near-homophones ("일치함수" = 일차함수, a linear function), spoken math written letter by letter ("A, X, 플러스, B, Y" = aX + bY). Work out from the context and the slides what the lecturer said, then translate that.
- Write short, natural English. Drop fillers and false starts. Never drop a technical statement.
- Use the terminology and notation of the slides. Write math as notation: aX + b, f_X(x), E(X), m_X, 1/6.
- Write no notes or explanations. Write no Korean characters. When the lecturer talks about a Korean word itself, write "the Korean term".

Reply with one line and nothing else:
ADD: the words to add
or, only when the English on screen for the current line says something wrong (not for style):
FIX: the whole corrected English for the current line
"""
HANGUL = re.compile(r"[가-힣]")


class Track:
    """자막을 띄우는 방식 하나. 구간마다 화면에 뜬 글과, 바뀔 때마다의 기록을 갖는다."""

    def __init__(self, name, draft, final, append=False):
        self.name, self.draft, self.final, self.append = name, draft, final, append
        self.finished, self.latest, self.fixes = queue.Queue(), None, 0     # 이어 쓰는 방식에서 차례를 기다리는 요청
        self.screen, self.order, self.events = {}, {}, []
        self.lock = threading.Lock()

    def show(self, seg, order, ko, en, heard, t, final):
        with self.lock:
            if order <= self.order.get(seg, -1):     # 먼저 보낸 요청의 답이 늦게 온 경우
                return
            self.order[seg] = order
            if en or final:
                self.screen[seg] = en
                self.events.append({"seg": seg, "t": round(t, 3), "heard": round(heard, 3), "final": final, "ko": ko, "en": en})


class Live:
    def __init__(self, args, audio, stt, tracks):
        self.args, self.stt, self.tracks = args, stt, tracks
        self.stop = min(args.start + args.minutes * 60, len(audio) / ls.RATE)
        self.timeline = ts.load_timeline(args.timeline)
        self.segmenter, self.segs, self.ko = ls.Segmenter(audio, args.start), [], {}
        self.heard, self.lock = args.start, threading.Lock()
        self.closed, self.errors, self.stt_sec = queue.Queue(), [], []
        self.pool = ThreadPoolExecutor(12)

    def now(self):
        return time.perf_counter() - self.t0 + self.args.start

    def run(self):
        self.t0 = time.perf_counter()
        worker = threading.Thread(target=self.stt_loop, daemon=True)
        worker.start()
        writers = [threading.Thread(target=self.append_loop, args=(t,), daemon=True) for t in self.tracks if t.append]
        for w in writers:
            w.start()
        tick = self.args.start
        while tick < self.stop:
            tick = min(tick + ls.TICK, self.stop)
            time.sleep(max(0, tick - self.now()))
            with self.lock:
                self.heard = min(self.now(), self.stop)
                while (seg := self.segmenter.step(self.heard, last=tick >= self.stop)):
                    s = {"id": len(self.segs) + 1, "start": round(seg[0], 3), "end": round(seg[1], 3), "why": seg[2], "t_cut": round(self.now(), 3)}
                    self.segs.append(s)
                    self.closed.put(s)
        self.closed.put(None)
        worker.join()
        for t in self.tracks:
            t.finished.put(None)
        for w in writers:
            w.join()
        self.pool.shutdown(wait=True)

    def transcribe(self, start, end):
        t0 = time.perf_counter()
        try:
            return self.stt(start, end)
        except Exception as e:
            self.errors.append(f"전사 {start:.1f}: {e}")
            return ""
        finally:
            self.stt_sec.append(time.perf_counter() - t0)

    def stt_loop(self):
        seg, at, sent, order = 0, 0.0, "", 0
        while True:
            try:
                s = self.closed.get_nowait()             # 끝난 구간을 먼저 처리한다
            except queue.Empty:
                pass
            else:
                if s is None:
                    return
                s["ko"] = self.ko[s["id"]] = self.transcribe(s["start"], s["end"])
                s["t_stt"] = round(self.now(), 3)
                self.ask(s["id"], s["start"], s["end"], s["ko"], 10 ** 6, True)
                continue
            with self.lock:
                cur, onset, heard = len(self.segs) + 1, self.segmenter.onset, self.heard
            if cur != seg:
                seg, at, sent, order = cur, 0.0, "", 0
            if onset is None or heard - onset < FIRST or heard - at < STEP:
                time.sleep(0.01)
                continue
            at = heard
            ko = self.transcribe(onset, heard - 0.1)     # 아직 듣지 않은 소리를 쓰지 않게 끝을 맞춘다
            ko = " ".join(ko.split()[:-1])               # 마지막 단어는 말하는 중이라 틀리기 쉽다
            if len(self.segs) >= cur or len(ko) < len(sent) + NEW_CHARS:
                continue
            sent, order = ko, order + 1
            self.ko[cur] = ko
            self.ask(cur, onset, heard, ko, order, False)

    def ask(self, seg, start, heard, ko, order, final):
        for track in self.tracks:
            if track.append and final:
                track.finished.put((seg, start, heard, ko, order, True))
            elif track.append:
                track.latest = (seg, start, heard, ko, order, False)
            elif final or track.draft:
                self.pool.submit(self.translate, track, seg, start, heard, ko, order, final)

    def append_loop(self, track):
        """이어 쓰려면 앞의 답을 알아야 하므로 한 번에 하나씩 보낸다. 끝난 구간이 먼저이고, 초안은 가장 새것만 보낸다."""
        closed = 0
        while True:
            try:
                job = track.finished.get_nowait()
                if job is None:
                    return
                closed = job[0]
            except queue.Empty:
                job, track.latest = track.latest, None
                if job is None or job[0] <= closed:
                    time.sleep(0.01)
                    continue
                if job[0] > closed + 1:          # 앞 구간이 아직 끝나지 않았다. 조금 뒤에 다시 본다
                    track.latest = track.latest or job
                    time.sleep(0.01)
                    continue
            self.translate(track, *job)

    def translate(self, track, seg, start, heard, ko, order, final):
        if not ko:
            return track.show(seg, order, ko, track.screen.get(seg, "") if track.append else "", heard, self.now(), final)
        text = "".join(f"KO: {self.ko.get(i, '')}\nEN: {track.screen.get(i, '')}\n" for i in range(max(1, seg - HISTORY), seg))
        page = ts.page_at(self.timeline, start)
        user = (f"Recent lines:\n{text}\n" if text else "") + f"Current line, {'FINISHED' if final else 'UNFINISHED'}" + \
               (f" (slide {page})" if page else "") + f":\nKO: {ko}\n"
        if track.screen.get(seg):
            user += f"On screen now: {track.screen[seg]}\n"
        try:
            en = (track.final if final else track.draft)(user, self.now)[0]
            if track.append:
                old = track.screen.get(seg, "")
                track.fixes += en.startswith("FIX ")
                en = en[4:] if en.startswith("FIX ") else f"{old} {en}".strip()
        except Exception as e:
            self.errors.append(f"번역 {track.name} {seg}: {type(e).__name__}: {str(e)[:200]}")
            return
        track.show(seg, order, ko, en, heard, self.now(), final)


# ---------------------------------------------------------------- 결과 정리

def letters(text):
    return len(re.sub(r"\s", "", text))


def word_lags(track, segs, words):
    """단어마다, 말한 뒤 그 내용이 자막에 처음 나오기까지 걸린 시간(초).
    초안이 구간의 어디까지 담았는지는 한국어 글자 수의 비율로 짐작한다."""
    lags = []
    for s in segs:
        inside = [w for w in words if s["start"] <= (w["start"] + w["end"]) / 2 < s["end"]]
        total, full = sum(letters(w["word"]) for w in inside), letters(s.get("ko", ""))
        mine = [e for e in track.events if e["seg"] == s["id"]]
        # 글이 그대로이면(번역이 뒷말을 더 기다린 경우) 새로 들은 말이 자막에 나온 것이 아니다
        events = [e for i, e in enumerate(mine) if e["en"] and (e["final"] or i == 0 or e["en"] != mine[i - 1]["en"])]
        if not (inside and events and full):
            continue
        used = 0
        for w in inside:
            used += letters(w["word"])
            for e in events:
                if e["final"] or (e["heard"] >= w["end"] and letters(e["ko"]) / full * total >= used - 0.5):
                    lags.append(e["t"] - w["end"])
                    break
    return lags


def erased(track):
    """떠 있던 단어 가운데 나중에 지워지거나 바뀐 비율. 0이면 뒤에 이어 붙기만 한 것이다."""
    gone = total = 0
    for seg in track.screen:
        old = []
        for e in (e for e in track.events if e["seg"] == seg):
            new = e["en"].split()
            same = 0
            while same < min(len(old), len(new)) and old[same].strip(".,").lower() == new[same].strip(".,").lower():
                same += 1
            gone += len(old) - same
            old = new
        total += len(old)
    return round(gone / max(1, total), 2)


class Appender(ls.Translator):
    """ADD 또는 FIX로 시작하는 답을 읽는다. FIX이면 글 앞에 "FIX "를 붙여 돌려준다."""

    @staticmethod
    def parse(text):
        m = re.search(r"^(ADD|FIX):[ \t]*(.*)$", text, re.M)
        if not m:
            raise ValueError(f"형식이 다른 응답: {text[:80]}")
        body = m.group(2).strip()
        body = "" if body == "-" else body
        return ("FIX " + body if m.group(1) == "FIX" and body else body), ""


def summarize(live, words):
    res = {"구간": len(live.segs), "오류": live.errors, "전사 한 번": ls.spread(live.stt_sec), "전사 횟수": len(live.stt_sec), "방식": {}}
    start = {s["id"]: s["start"] for s in live.segs}
    end = {s["id"]: s["end"] for s in live.segs}
    for tr in live.tracks:
        first = {}
        for e in tr.events:
            if e["en"]:
                first.setdefault(e["seg"], e["t"])
        finals = [e for e in tr.events if e["final"] and e["en"]]
        res["방식"][tr.name] = {
            "말한 뒤 자막에 나오기까지": ls.spread(word_lags(tr, live.segs, words)),
            "말을 시작한 뒤 첫 글자까지": ls.spread([t - start[i] for i, t in first.items() if i in start]),
            "말이 끝난 뒤 확정까지": ls.spread([e["t"] - end[e["seg"]] for e in finals]),
            "바뀐 단어 비율": erased(tr), "줄을 고친 횟수": tr.fixes, "자막이 바뀐 횟수": len(tr.events),
            "한글이 남은 구간": [e["seg"] for e in finals if HANGUL.search(e["en"])],
            "토큰": {"초안": tr.draft.usage if tr.draft else None, "확정": tr.final.usage}}
    return res


def write_ass(track, path, start, stop):
    """TV 실시간 자막처럼 글이 이어지고, 마지막 몇 줄만 보이게 한다."""
    from burn_subs import ASS_HEAD, ass_time
    events, screen, rows = sorted(track.events, key=lambda e: e["t"]), {}, []
    for e in events:
        screen[e["seg"]] = e["en"]
        lines = textwrap.wrap(" ".join(screen[i] for i in sorted(screen) if screen[i]), LINE_CHARS)[-LINES:]
        rows.append([e["t"] - start, "\\N".join(lines).replace("{", "(").replace("}", ")")])
    text = ASS_HEAD.format(w=1280, h=720, font="Arial", size=26, align=2, margin=10).replace(",2,40,40,", ",1,190,40,")   # 왼쪽 맞춤. 글이 늘어날 때 줄이 흔들리지 않는다
    for i, (t, body) in enumerate(rows):
        nxt = rows[i + 1][0] if i + 1 < len(rows) else stop - start
        if body and nxt > t:
            text += f"Dialogue: 0,{ass_time(t)},{ass_time(nxt)},Default,,0,0,0,,{body}\n"
    Path(path).write_text(text, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="현장 강의용 영어 자막 시험")
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--audio", default=None, help="16kHz 한 채널 wav. 없으면 영상에서 뽑는다")
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--stt", choices=["whisper", "replay"], default="whisper")
    ap.add_argument("--stt-model", default="large-v3-turbo")
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--stt-threads", type=int, default=4)
    ap.add_argument("--beam", type=int, default=5)
    ap.add_argument("--replay", default="subs/ko.json", help="단어별 시각 (지연을 잴 때도 쓴다)")
    ap.add_argument("--replay-wait", type=float, default=0.3)
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--fast-model", default="claude-haiku-5-5")
    ap.add_argument("--tracks", nargs="+", default=["append_sonnet"],
                    choices=["append_sonnet", "append_haiku", "draft_sonnet", "draft_haiku", "final_only"])
    ap.add_argument("--slides", default="screen_spec.json")
    ap.add_argument("--timeline", default="timeline.csv")
    ap.add_argument("--terms", default="terms_ko.txt")
    ap.add_argument("--out", default="runs/live_captions")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    audio = ls.read_audio(args, out)
    print("전사와 번역 준비 중")
    stt = (ls.Whisper if args.stt == "whisper" else ls.Replay)(args, audio)
    common = ts.build_system(ts.load_slides(args.slides), args.terms)
    tracks = []
    for name in args.tracks:
        how, _, size = name.partition("_")
        cls, system = (Appender, APPEND) if how == "append" else (ls.Translator, SYSTEM)
        fast, best = (cls(m, common.replace(ts.SYSTEM, system)) for m in (args.fast_model if size == "haiku" else args.model, args.model))
        tracks.append(Track(name, None if how == "final" else fast, fast if how == "append" else best, how == "append"))
    for t in {id(x): x for tr in tracks for x in (tr.draft, tr.final) if x}.values():
        t("Current line, FINISHED (slide 1):\nKO: 자, 시작하겠습니다.\n", time.perf_counter)     # 첫 연결은 느리다
        t.usage = dict.fromkeys(t.usage, 0)

    live = Live(args, audio, stt, tracks)
    print(f"시작: {ts.clock(args.start)} ~ {ts.clock(live.stop)}")
    live.run()

    words = [w for s in json.load(open(args.replay, encoding="utf-8"))["segments"] for w in s["words"]]
    res = summarize(live, words)
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "events.json").write_text(json.dumps({"segments": live.segs, "tracks": {t.name: t.events for t in tracks}},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    for t in tracks:
        write_ass(t, out / f"{t.name}.ass", args.start, live.stop)
    for s in live.segs:
        print(f"[{ts.clock(s['end'])}] {s.get('ko', '')}\n" + "\n".join(f"      {t.name}: {t.screen.get(s['id'], '')}" for t in tracks))
    print("\n" + json.dumps(res, ensure_ascii=False, indent=1))
    print(f"결과: {out}")


if __name__ == "__main__":
    main()
