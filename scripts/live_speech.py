"""
강의 음성을 실제 속도로 흘려 넣으면서 전사, 번역, 영어 음성 합성을 바로바로 해 본다. (실시간 수업 시험)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\live_speech.py                                   처음 10분 (10분 넘게 걸린다)
    python ..\\..\\scripts\\live_speech.py --minutes 1                       1분만 (동작 확인)
    python ..\\..\\scripts\\live_speech.py --device cuda                     전사를 NVIDIA 그래픽카드로
    python ..\\..\\scripts\\live_speech.py --stt replay                      전사는 subs\\ko.json을 다시 쓰고 번역과 합성만 시험
    python ..\\..\\scripts\\live_speech.py --compare claude-haiku-5-5        같은 구간을 다른 모델로도 번역해 비교
    python ..\\..\\scripts\\live_speech.py --stt-bench                       API 없이 구간 나누기와 전사만 빠르게 확인

필요한 것: lecture01.mp4 (또는 --audio로 16kHz 한 채널 wav), ffmpeg, faster-whisper, kokoro-onnx, soundfile, anthropic
           API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
           수업 전에 준비해 두는 자료: screen_spec.json(슬라이드 영어 문장), terms_ko.txt(용어), timeline.csv(몇 초에 몇 페이지)
결과 (--out 폴더): segments.json  구간별 한국어, 영어, 단계마다 끝난 시각
                   report.csv     같은 내용을 표로
                   summary.json   단계별 걸린 시간, 지연 시간별로 제때 나온 비율, 사용한 토큰
                   en.srt, en.wav --delay만큼 늦춰 보낼 때 학생이 보고 듣는 자막과 음성 (강의 시각 기준)

하는 일: 말이 잠깐 끊길 때마다 구간을 나눈다 → 구간을 전사한다 → 앞 구간과 슬라이드를 참고해 번역한다 → 음성으로 합성한다.
        뒤 구간의 소리는 실제로 그 시각이 되기 전에는 쓰지 않는다. 그래서 여기서 잰 시간이 실시간 수업에서 걸리는 시간이다.
시각은 모두 강의 시각(초)이다. "말이 끝난 뒤 걸린 시간"은 그 구간의 말이 끝난 시각부터 잰다.
"""
import argparse
import csv
import json
import queue
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import translate_subs as ts            # 같은 scripts 폴더. 슬라이드·용어를 요청문에 넣는 부분을 함께 쓴다
from apikey import require_key
from dub import GAP, SR, TOLERANCE, Voice, aloud, level, speed_for
from transcribe import extract_audio, find_gpu, load_wav, read_terms

RATE = 16000        # 전사에 넣는 소리의 표본화 주파수
WIN = 512           # 말소리 감지기가 한 번에 보는 표본 수 (0.032초)
TICK = 0.096        # 구간이 끝났는지 확인하는 간격(초)
PAUSE = 0.3         # 말이 이만큼(초) 끊기면 구간을 나눈다
MIN_SEC = 2.0       # 구간의 최소 길이(초). 이보다 짧으면 더 기다린다
LONG_PAUSE = 0.8    # 이만큼 끊기면 짧은 구간이라도 바로 내보낸다
SOFT_SEC = 4.5      # 이보다 길어지면 지나온 짧은 틈에서 나눈다
SOFT_GAP = 0.12     # 그때 틈으로 보는 최소 길이(초)
MAX_SEC = 7.0       # 틈이 없어도 이 길이에서는 나눈다 (말소리가 가장 약한 곳)
HISTORY = 6         # 번역할 때 함께 보내는 앞 구간 수
ON_TIME = 0.3       # 자막이 이 안에(초) 나오면 제때 나온 것으로 본다
DELAYS = range(4, 16)

SYSTEM = """You interpret a Korean university lecture into English, live. The lecture reaches you a few seconds at a time.

Each request gives the recent chunks (Korean, and the English already shown to the students) and one new chunk. English that was already shown cannot be changed.

Rules:
- Translate only the new chunk. It may start or stop in the middle of a sentence. Write English that continues from what was already shown, so that the lines read as one talk. Do not repeat earlier lines, and never add content that has not been said yet.
- Korean puts the verb last. If the chunk stops before the verb, give the part you have as a phrase that the next line can continue. Do not guess the verb.
- The Korean comes from automatic speech recognition and contains misrecognized words: English terms written as meaningless Korean ("랜덤 변협", "랜덤베리블" = random variable; "민" = mean), near-homophones ("일치함수" = 일차함수, a linear function), spoken math written letter by letter ("A, X, 플러스, B, Y" = aX + bY). Work out from the context and the slides what the lecturer said, then translate that. Never translate a garbled word literally.
- Write natural, concise spoken English. Drop fillers and false starts. The line will be read aloud in the time the lecturer took: aim for at most 13 characters per second of the given duration. Never drop a technical statement.
- Use the terminology and notation of the slides. In the subtitle write math as notation: aX + b, f_X(x), E(X), m_X, 1/6.

Reply in exactly this form, with no other text:
EN: the subtitle
SAY: the same line as a lecturer would say it aloud (f_X(x) -> f sub X of x; E(X) -> E of X; aX + b -> A X plus B; 1/6 -> one sixth; X² -> X squared)

Leave out the SAY line when the subtitle has no math, symbols or digits. If the chunk has only fillers, reply "EN: -".
"""


def read_audio(args, out):
    path = Path(args.audio) if args.audio else out / "audio_16k.wav"
    if not path.exists():
        print(f"음성 뽑는 중: {args.video}")
        extract_audio(Path(args.video), path, 0, args.start + args.minutes * 60 + 30)
    return load_wav(path)


# ---------------------------------------------------------------- 구간 나누기

class Segmenter:
    """지금까지 들어온 소리만 보고, 구간 하나가 끝났으면 (시작, 끝, 이유)를 돌려준다."""

    def __init__(self, audio, start):
        from faster_whisper.vad import get_vad_model
        self.vad = get_vad_model()
        self.audio = audio
        self.base = int(start * RATE) // WIN * WIN    # 아직 내보내지 않은 소리가 시작하는 위치
        self.onset = None                             # 지금 구간에서 말이 시작된 시각

    def step(self, now, last=False):
        avail = int(now * RATE) // WIN * WIN
        if avail - self.base < WIN * 3:
            return None
        warm = min(self.base, RATE // 2 // WIN * WIN)          # 감지기가 앞 소리를 조금 듣고 시작하게 한다
        p = np.asarray(self.vad(self.audio[self.base - warm:avail])).reshape(-1)[warm // WIN:]
        on = p >= 0.5
        idx = np.flatnonzero(on)
        t = lambda k: (self.base + k * WIN) / RATE             # 창 번호 → 강의 시각
        if len(idx) == 0:
            self.onset = None
            if len(p) * WIN > RATE:                            # 조용하면 앞으로 옮긴다
                self.base = avail - RATE // 4 // WIN * WIN
            return None
        first, end = idx[0], idx[-1] + 1
        self.onset = t(first)
        length, silent = (end - first) * WIN / RATE, (len(p) - end) * WIN / RATE

        if (silent >= PAUSE and length >= MIN_SEC) or silent >= LONG_PAUSE or last:
            quiet = max(end, len(p) - 3)                       # 이미 조용하다고 확인한 곳은 건너뛴다
            return self.cut(end, "쉼", resume=quiet) if length >= 0.25 else self.drop(quiet)
        if length < SOFT_SEC:
            return None
        low = p[:end] < 0.5                                    # 지나온 틈 가운데 가장 나중 것
        k = end
        lo = first + int(MIN_SEC * RATE / WIN)
        while k > lo:
            k -= 1
            if low[k]:
                j = k
                while j > lo and low[j - 1]:
                    j -= 1
                if (k - j + 1) * WIN / RATE >= SOFT_GAP:
                    return self.cut(j, "틈", resume=k + 1)
                k = j
        if length >= MAX_SEC:
            a = max(lo, end - int(2.5 * RATE / WIN))
            k = a + int(np.argmin(p[a:end]))
            return self.cut(k, "강제")
        return None

    def cut(self, k, why, resume=None):
        seg = (self.onset, (self.base + k * WIN) / RATE, why)
        self.base += (resume if resume is not None else k) * WIN
        self.onset = None
        return seg

    def drop(self, k):
        self.base += k * WIN
        self.onset = None
        return None


# ---------------------------------------------------------------- 전사

class Whisper:
    def __init__(self, args, audio):
        from faster_whisper import WhisperModel
        self.audio = audio
        self.hot = read_terms(args.terms) if Path(args.terms).exists() else None
        self.beam = args.beam
        if args.device == "cuda" and (why := find_gpu()):   # pip으로 설치한 cuBLAS, cuDNN도 여기서 찾아 둔다
            raise SystemExit(f"그래픽카드를 쓰지 못합니다: {why}")
        self.model = WhisperModel(args.stt_model, device=args.device,
                                  compute_type="float16" if args.device == "cuda" else "int8", cpu_threads=args.stt_threads)
        self(args.start, args.start + 3)   # 첫 실행은 준비 때문에 느리다. 시작 전에 한 번 돌려 둔다

    def __call__(self, start, end):
        clip = self.audio[max(0, int((start - 0.2) * RATE)):int((end + 0.1) * RATE)]
        found, _ = self.model.transcribe(clip, language="ko", beam_size=self.beam, vad_filter=False,
                                         condition_on_previous_text=False, without_timestamps=True, hotwords=self.hot)
        return " ".join(s.text.strip() for s in found).strip()


class Replay:
    """미리 전사해 둔 ko.json에서 그 구간의 단어를 꺼낸다. 전사 서비스가 답하는 시간만큼 기다린다."""

    def __init__(self, args, audio):
        self.words = [w for s in json.load(open(args.replay, encoding="utf-8"))["segments"] for w in s["words"]]
        self.wait = args.replay_wait

    def __call__(self, start, end):
        time.sleep(self.wait)
        return "".join(w["word"] for w in self.words if start <= (w["start"] + w["end"]) / 2 < end).strip()


# ---------------------------------------------------------------- 번역

class Translator:
    # 답하기 전에 생각하지 않게 하는 설정. 모델마다 다르다. 여기에 없는 모델은 생각을 끌 수 없어 가장 적게만 한다
    NO_THINKING = {"claude-sonnet-5-5": {"type": "between_tools"}, "claude-haiku-5-5": {"type": "disabled"}}

    def __init__(self, model, system):
        import anthropic
        self.client = anthropic.Anthropic(api_key=require_key(), max_retries=1, timeout=15)
        self.model = model
        self.extra = {"output_config": {"effort": "low"}}
        if model in self.NO_THINKING:
            self.extra["thinking"] = self.NO_THINKING[model]
        self.system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        self.usage = {"requests": 0, "input": 0, "cache_write": 0, "cache_read": 0, "output": 0}
        self.lock = threading.Lock()

    @staticmethod
    def parse(text):
        return parse(text)

    def __call__(self, user, now):
        """돌려주는 것: (자막 문장, 읽을 문장, 첫 글자가 온 시각)"""
        first, text = None, ""
        with self.client.messages.stream(model=self.model, max_tokens=1000 if "thinking" not in self.extra else 300,
                                         system=self.system, messages=[{"role": "user", "content": user}],
                                         **self.extra) as stream:
            for piece in stream.text_stream:
                first = first or now()
                text += piece
            msg = stream.get_final_message()
        with self.lock:
            u = msg.usage
            self.usage["requests"] += 1
            self.usage["input"] += u.input_tokens
            self.usage["output"] += u.output_tokens
            self.usage["cache_write"] += u.cache_creation_input_tokens or 0
            self.usage["cache_read"] += u.cache_read_input_tokens or 0
        if msg.stop_reason != "end_turn":
            raise ValueError(f"응답이 끝까지 오지 않음 ({msg.stop_reason})")
        en, say = self.parse(text)
        return en, say, first


def parse(text):
    en = re.search(r"^EN:[ \t]*(.*)$", text, re.M)
    if not en:
        raise ValueError(f"형식이 다른 응답: {text[:80]}")
    say = re.search(r"^SAY:[ \t]*(.*)$", text, re.M)
    en = en.group(1).strip()
    if en in ("-", ""):
        return "", ""
    return en, (say.group(1).strip() if say and say.group(1).strip() else en)


def build_request(segs, i, page, key):
    """앞 구간은 한국어와, 그때까지 번역이 끝난 영어를 함께 보낸다."""
    text = ""
    for s in segs[max(0, i - HISTORY):i]:
        text += f"KO: {s['ko']}\n" + (f"EN: {s[key]}\n" if s.get(key) else "")
    text = ("Recent chunks:\n" + text + "\n") if text else ""
    s = segs[i]
    where = f"slide {page}, " if page else ""
    return text + f"New chunk ({where}{s['end'] - s['start']:.1f}s):\nKO: {s['ko']}\n"


# ---------------------------------------------------------------- 실시간으로 돌리기

class Live:
    def __init__(self, args, audio, stt, translators, voice, out):
        self.args, self.audio, self.stt, self.voice, self.out = args, audio, stt, voice, out
        self.translators = translators
        self.stop = min(args.start + args.minutes * 60, len(audio) / RATE)
        self.timeline = ts.load_timeline(args.timeline)
        self.segs, self.clips, self.seg_audio = [], {}, Segmenter(audio, args.start)
        self.to_stt, self.done = queue.Queue(), []
        self.pools = [ThreadPoolExecutor(4) for _ in translators]
        self.free, self.rate = args.start, 13.0      # 앞 구간 음성이 끝나는 시각, 1초에 읽는 글자 수

    def now(self):
        return time.perf_counter() - self.t0 + self.args.start

    def run(self):
        self.t0 = time.perf_counter()
        threads = [threading.Thread(target=f, daemon=True) for f in (self.stt_loop, self.tts_loop)]
        for t in threads:
            t.start()
        self.segment_loop()
        self.to_stt.put(None)
        for t in threads:
            t.join()
        for p in self.pools:
            p.shutdown(wait=True)

    def segment_loop(self):
        tick = self.args.start
        while tick < self.stop:
            tick = min(tick + TICK, self.stop)
            time.sleep(max(0, tick - self.now()))
            heard = min(self.now(), self.stop)       # 여기까지만 들었다
            while (seg := self.seg_audio.step(heard, last=tick >= self.stop)):
                s = {"id": len(self.segs) + 1, "start": round(seg[0], 3), "end": round(seg[1], 3), "why": seg[2],
                     "t_cut": round(self.now(), 3), "ready": threading.Event()}
                self.segs.append(s)
                self.to_stt.put(s)

    def stt_loop(self):
        while (s := self.to_stt.get()) is not None:
            s["t_stt0"] = self.now()
            try:
                s["ko"] = self.stt(s["start"], s["end"])
            except Exception as e:
                s["ko"], s["error"] = "", f"전사: {e}"
            s["t_stt"] = self.now()
            if not s["ko"]:
                s["ready"].set()
                continue
            for n, pool in enumerate(self.pools):
                pool.submit(self.translate, s, n)

    def translate(self, s, n):
        key = "en" if n == 0 else f"en_{self.translators[n].model}"
        tag = "" if n == 0 else f"_{self.translators[n].model}"
        try:
            page = ts.page_at(self.timeline, s["start"])
            user = build_request(self.segs, s["id"] - 1, page, key)
            en, say, first = self.translators[n](user, self.now)
            s["t_tr" + tag] = self.now()
            s["t_first" + tag] = first
            s[key] = en
            if n == 0:
                s["say"] = aloud(say)
        except Exception as e:
            s["error" + tag] = f"번역: {type(e).__name__}: {str(e)[:200]}"
        if n == 0:
            s["ready"].set()

    def tts_loop(self):
        i = 0
        while True:
            if i >= len(self.segs):
                if self.now() > self.stop + 1 and self.to_stt.empty():
                    return
                time.sleep(0.01)
                continue
            s = self.segs[i]
            s["ready"].wait()
            i += 1
            if s.get("en"):
                self.speak(s, i)
            took = " ".join(f"{name} {s[k] - s['end']:.1f}" for name, k in (("전사", "t_stt"), ("번역", "t_tr"), ("음성", "t_tts")) if k in s)
            print(f"[{ts.clock(s['end'])}] {s['why']} {s['end'] - s['start']:.1f}초 | 말 끝난 뒤 {took} | "
                  f"{s.get('ko', '')} → {s.get('en', '')} {s.get('error', '')}", flush=True)

    def speak(self, s, following):
        """다음 구간의 말이 시작되기 전에 끝나도록 읽는 속도를 정해 합성한다."""
        s["t_tts0"] = self.now()
        nxt = self.segs[following]["start"] if following < len(self.segs) else (self.seg_audio.onset or self.now())
        at = max(s["start"], self.free + GAP, self.now() - self.args.delay)
        guess = len(s["say"]) / self.rate
        s["speed"] = speed_for(guess, max(nxt, s["end"]) - GAP - at)
        try:
            clip = self.voice.say(s["say"], s["speed"])
        except Exception as e:
            s["error"] = f"음성: {e}"
            return
        s["t_tts"] = self.now()
        s["sec"] = round(len(clip) / SR, 3)
        self.rate += 0.1 * (len(s["say"]) / max(0.3, s["sec"] * s["speed"]) - self.rate)
        self.free = max(at, s["t_tts"] - self.args.delay) + s["sec"]
        self.clips[s["id"]] = clip


# ---------------------------------------------------------------- 결과 정리

def place(segs, delay):
    """화면을 delay초 늦춰 보낼 때 자막과 음성이 원래 자리에서 얼마나 늦는지. [(구간, 자막 늦음, 음성 늦음)]"""
    free, rows = -1e9, []
    for s in segs:
        cap = max(0.0, s["t_tr"] - delay - s["start"])
        lag = None
        if "t_tts" in s:
            at = max(s["start"], free + GAP, s["t_tts"] - delay)
            lag, free = at - s["start"], at + s["sec"]
        rows.append((s, cap, lag))
    return rows


def spread(values):
    v = np.array(sorted(values))
    if not len(v):
        return None
    return {"평균": round(float(v.mean()), 2), "중간": round(float(np.percentile(v, 50)), 2),
            "90%": round(float(np.percentile(v, 90)), 2), "최대": round(float(v[-1]), 2)}


def summarize(segs, translators, args):
    ok = [s for s in segs if s.get("en") and "t_tr" in s]
    spoken = [s for s in ok if "t_tts" in s]
    if not spoken:
        raise SystemExit("번역하고 합성까지 끝난 구간이 없습니다. 위에 나온 오류를 확인하세요.")
    res = {"구간": len(segs), "번역한 구간": len(ok), "오류": sum(1 for s in segs if s.get("error")),
           "구간 길이": spread([s["end"] - s["start"] for s in segs]),
           "나눈 이유": {w: sum(1 for s in segs if s["why"] == w) for w in ("쉼", "틈", "강제")},
           "단계별 시간": {
               "구간이 끝난 것을 알기까지": spread([s["t_cut"] - s["end"] for s in ok]),
               "전사 순서 기다림": spread([s["t_stt0"] - s["t_cut"] for s in ok]),
               "전사": spread([s["t_stt"] - s["t_stt0"] for s in ok]),
               "번역 첫 글자": spread([s["t_first"] - s["t_stt"] for s in ok]),
               "번역": spread([s["t_tr"] - s["t_stt"] for s in ok]),
               "합성 순서 기다림": spread([s["t_tts0"] - s["t_tr"] for s in spoken]),
               "합성": spread([s["t_tts"] - s["t_tts0"] for s in spoken])},
           "말이 끝난 뒤 자막까지": spread([s["t_tr"] - s["end"] for s in ok]),
           "말이 끝난 뒤 음성까지": spread([s["t_tts"] - s["end"] for s in spoken]),
           "읽는 속도": spread([s["speed"] for s in spoken]),
           "지연 시간별": {}, "토큰": {}, "다른 모델": {}}
    for d in DELAYS:
        rows = place(ok, d)
        lags = [r[2] for r in rows if r[2] is not None]
        res["지연 시간별"][d] = {
            "제때 나온 자막 %": round(100 * np.mean([r[1] <= ON_TIME for r in rows]), 1),
            "가장 늦은 자막(초)": round(max(r[1] for r in rows), 1),
            "1초 안에 시작한 음성 %": round(100 * np.mean([x <= 1 for x in lags]), 1),
            "가장 늦은 음성(초)": round(max(lags), 1)}
    for t in translators:
        res["토큰"][t.model] = t.usage
    for t in translators[1:]:
        tag = "_" + t.model
        res["다른 모델"][t.model] = {"번역 첫 글자": spread([s["t_first" + tag] - s["t_stt"] for s in segs if s.get("t_first" + tag)]),
                                "번역": spread([s["t_tr" + tag] - s["t_stt"] for s in segs if "t_tr" + tag in s]),
                                "오류": sum(1 for s in segs if s.get("error" + tag))}
    res["설정"] = {k: v for k, v in vars(args).items()}
    return res


def save(live, res, out):
    segs = [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items() if k != "ready"} for s in live.segs]
    (out / "segments.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    cols = list(dict.fromkeys(k for s in segs for k in s))
    with open(out / "report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(segs)

    import soundfile as sf
    a0 = live.args.start
    rows = place([s for s in live.segs if s.get("en") and "t_tr" in s], live.args.delay)
    end = max([live.stop] + [s["start"] + lag + s["sec"] for s, _, lag in rows if lag is not None])
    track = np.zeros(int((end - a0) * SR) + SR, dtype=np.float32)
    units = []
    for s, cap, lag in rows:
        units.append({"start": s["start"] + cap, "end": max(s["end"], s["start"] + cap + 0.5), "en": s["en"]})
        if lag is not None:
            clip = level(live.clips[s["id"]])
            k = int((s["start"] + lag - a0) * SR)
            track[k:k + len(clip)] += clip
    ts.write_srt(ts.make_cues(units), out / "en.srt")
    sf.write(str(out / "en.wav"), np.clip(track, -1, 1), SR, subtype="PCM_16")


def stt_bench(args, audio, stt, out):
    """구간 나누기와 전사만 빠르게 돌린다. 구간마다 전사에 걸린 시간과 받아쓴 글을 남긴다."""
    seg, segs, t = Segmenter(audio, args.start), [], args.start
    stop = min(args.start + args.minutes * 60, len(audio) / RATE)
    while t < stop:
        t = min(t + TICK, stop)
        while (s := seg.step(t, last=t >= stop)):
            segs.append({"start": round(s[0], 3), "end": round(s[1], 3), "why": s[2], "t_cut": round(t, 3)})
    for s in segs:
        t0 = time.perf_counter()
        s["ko"] = stt(s["start"], s["end"])
        s["stt_sec"] = round(time.perf_counter() - t0, 3)
        print(f"[{ts.clock(s['end'])}] {s['why']} {s['end'] - s['start']:.1f}초, 전사 {s['stt_sec']:.2f}초 | {s['ko']}", flush=True)
    (out / "stt_bench.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n구간 {len(segs)}개, 길이 {spread([s['end'] - s['start'] for s in segs])}")
    print(f"전사 시간 {spread([s['stt_sec'] for s in segs])}")


def main():
    ap = argparse.ArgumentParser(description="실시간 수업 시험: 전사, 번역, 음성 합성을 실제 속도로")
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--audio", default=None, help="16kHz 한 채널 wav. 없으면 영상에서 뽑는다")
    ap.add_argument("--start", type=float, default=0, help="시작 시각(초)")
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--delay", type=float, default=8, help="자막과 음성 파일을 만들 때 화면을 늦춘 시간(초)")
    ap.add_argument("--stt", choices=["whisper", "replay"], default="whisper")
    ap.add_argument("--stt-model", default="large-v3-turbo")
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--stt-threads", type=int, default=4, help="전사에 쓸 CPU 스레드 수")
    ap.add_argument("--beam", type=int, default=5)
    ap.add_argument("--replay", default="subs/ko.json")
    ap.add_argument("--replay-wait", type=float, default=0.5, help="--stt replay에서 전사에 걸린다고 볼 시간(초)")
    ap.add_argument("--stt-bench", action="store_true", help="API 없이 구간 나누기와 전사만")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--compare", nargs="*", default=[], help="같은 구간을 함께 번역해 볼 다른 모델")
    ap.add_argument("--slides", default="screen_spec.json")
    ap.add_argument("--timeline", default="timeline.csv")
    ap.add_argument("--terms", default="terms_ko.txt")
    ap.add_argument("--voice", default="am_michael")
    ap.add_argument("--model-dir", default=None, help="음성 합성 모델 폴더 (기본: 사용자 폴더의 .cache\\kokoro-onnx)")
    ap.add_argument("--out", default="runs/live_speech")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    audio = read_audio(args, out)
    print("전사 준비 중")
    stt = (Whisper if args.stt == "whisper" else Replay)(args, audio)
    if args.stt_bench:
        return stt_bench(args, audio, stt, out)

    common = ts.build_system(ts.load_slides(args.slides), args.terms)
    system = common.replace(ts.SYSTEM, SYSTEM)
    translators = [Translator(m, system) for m in [args.model] + args.compare]
    print("번역과 음성 합성 준비 중")
    voice = Voice(args.voice, args.model_dir, out / f"voice_{int(time.time())}")   # 전에 만든 음성을 다시 쓰면 시간이 틀리게 나온다
    voice.say("Let's get started.", 1.0)
    for t in translators:
        t("New chunk (2.0s):\nKO: 자, 시작하겠습니다.\n", time.perf_counter)       # 첫 연결은 느리다
        t.usage = dict.fromkeys(t.usage, 0)

    live = Live(args, audio, stt, translators, voice, out)
    print(f"시작: {ts.clock(args.start)} ~ {ts.clock(live.stop)}, 번역 {args.model}, 전사 {args.stt}")
    live.run()
    res = summarize(live.segs, translators, args)
    save(live, res, out)
    print("\n" + json.dumps({k: v for k, v in res.items() if k != "설정"}, ensure_ascii=False, indent=1))
    print(f"결과: {out}")


if __name__ == "__main__":
    main()
