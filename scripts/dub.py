"""
영어 번역을 음성으로 합성해 영상에 입힌다(더빙).

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\dub.py --end 200 --out out\\check_en_dub.mp4                      처음 3분 20초만
    python ..\\..\\scripts\\dub.py --video out\\out_en_subs.mp4 --out out\\out_en_dub.mp4     전체 (영문 화면 + 영어 자막 + 영어 음성)
    python ..\\..\\scripts\\dub.py --sound-only --bg 0.15                                  소리만 (영상은 merge_all.py가 합친다)

필요한 것: subs\\en.json (translate_subs.py 결과), ffmpeg, pip install kokoro-onnx soundfile
           dub\\say.json이 있으면 그 문장을 읽는다 (speech_text.py 결과). 없으면 자막 문장을 그대로 읽는다.
           처음 실행할 때 음성 합성 모델(약 350MB)을 내려받는다.
결과: --out으로 정한 영상 (화면은 그대로, 소리만 영어 음성으로 바뀜)
      --sound-only면 영상 대신 dub\\en.m4a (영어 음성), --bg도 주면 dub\\en_bg.m4a (영어 음성 + 작게 깐 원래 소리)
      dub\\en.wav       영어 음성
      dub\\report.csv   문장별로 놓인 시각, 읽는 속도, 밀린 시간

하는 일: 문장마다 음성을 합성해, 원래 그 말을 한 시각에 놓는다.
        다음 문장이 시작하기 전에 다 읽지 못하면 더 빠르게 읽고(최대 1.35배), 그래도 넘치면 뒤 문장이 그만큼 밀린다.
        밀린 시간은 말이 쉬는 곳에서 줄어든다. 자리가 없을 때 "Right?" 같은 아주 짧은 문장은 건너뛴다.
합성한 음성은 work\\dub에 남겨 두므로, 다시 실행하면 이미 만든 문장은 다시 합성하지 않는다.
빠르게 만들기: 문장 여러 개를 동시에 합성한다 (--workers). 어떤 속도로 읽을지는 앞 문장의 길이에 따라 정해지므로,
        먼저 길이를 짐작해 놓아 보고 필요한 음성을 미리 만든 뒤, 실제 길이로 차례로 놓는다. 놓이는 결과는 하나씩 만들 때와 같다.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 24000          # 합성 모델이 내는 음성의 표본화 주파수
GAP = 0.15          # 문장과 문장 사이에 두는 최소 간격(초)
MAX_SPEED = 1.35    # 가장 빠르게 읽는 배율
TOLERANCE = 0.25    # 이 정도(초) 넘치는 것은 빠르게 읽지 않고 둔다
SKIP_CHARS = 10     # 자리가 없을 때 건너뛰는 문장 길이 ("Right?", "Yes." 등)
LOUDNESS = 0.14     # 문장마다 소리 크기를 이 값(RMS)에 맞춘다. 원래 강의 음성보다 조금 작은 정도
WORKERS = os.cpu_count() or 4   # 동시에 합성할 문장 수
FIRST = 32          # 말하는 빠르기를 알아보려고 먼저 만들어 보는 문장 수
KNEE = 0.6          # 이 크기를 넘는 순간적인 소리는 부드럽게 눌러 0.95를 넘지 않게 한다

MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODEL_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")


def clock(t):
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def duration_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout
    return float(out.strip())


class Voice:
    """문장을 음성으로 바꾼다. 한 번 만든 음성은 파일로 남겨 두고 다시 쓴다. 여러 문장을 동시에 만들어도 된다.
    threads: 문장 하나에 쓰는 코어 수. 0이면 전부 (문장을 하나씩 만들 때). 여러 문장을 동시에 만들 때는 1이 낫다."""

    def __init__(self, voice, model_dir, cache, threads=0):
        self.voice, self.model_dir, self.cache, self.threads = voice, model_dir, Path(cache), threads
        self.cache.mkdir(parents=True, exist_ok=True)
        self.tts = None
        self.made = 0
        self.lengths = {}                      # 음성 파일 → 길이(초). 같은 파일을 여러 번 열지 않게 적어 둔다
        self.lock = threading.Lock()

    def load(self):
        folder = Path(self.model_dir) if self.model_dir else Path.home() / ".cache" / "kokoro-onnx"
        folder.mkdir(parents=True, exist_ok=True)
        for name in MODEL_FILES:
            if not (folder / name).exists():
                print(f"음성 합성 모델 내려받는 중: {name}")
                part = folder / (name + ".part")
                urllib.request.urlretrieve(MODEL_URL + name, part)
                part.rename(folder / name)
        import onnxruntime
        from kokoro_onnx import Kokoro
        from phonemizer.backend import EspeakBackend
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = self.threads
        session = onnxruntime.InferenceSession(str(folder / MODEL_FILES[0]), options, providers=["CPUExecutionProvider"])
        tts = Kokoro.from_session(session, str(folder / MODEL_FILES[1]))
        # 글자를 발음 기호로 바꾸는 도구. kokoro-onnx에 맡기면 문장마다 새로 켜느라 0.5초씩 걸려서, 한 번만 켜 두고 쓴다
        self.speller = EspeakBackend("en-us", preserve_punctuation=True, with_stress=True)
        self.tts = tts

    def path(self, text, speed):
        return self.cache / (hashlib.md5(f"{self.voice}|{speed:.2f}|{text}".encode("utf-8")).hexdigest()[:16] + ".wav")

    def length(self, text, speed):
        """이미 만들어 둔 음성의 길이(초). 아직 없으면 None."""
        path = self.path(text, speed)
        if path not in self.lengths and path.exists():
            self.lengths[path] = sf.info(str(path)).frames / SR
        return self.lengths.get(path)

    def say(self, text, speed):
        path = self.path(text, speed)
        if path.exists():
            return sf.read(str(path), dtype="float32")[0]
        with self.lock:                        # 모델은 한 번만 읽고, 발음 기호 도구는 한 번에 한 문장씩만 쓴다
            if self.tts is None:
                self.load()
            sounds = "".join(self.speller.phonemize([text.strip()]))
        sounds = "".join(c for c in sounds if c in self.tts.tokenizer.vocab).strip()
        samples, sr = self.tts.create(sounds, voice=self.voice, speed=speed, is_phonemes=True)
        samples = np.asarray(samples, dtype=np.float32)
        if sr != SR:
            raise SystemExit(f"모델의 표본화 주파수가 예상과 다릅니다: {sr}")
        fade = min(len(samples) // 2, SR // 100)
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            samples[:fade] *= ramp
            samples[-fade:] *= ramp[::-1]
        part = path.with_suffix(f".{threading.get_ident()}.part")     # 쓰다가 멈춘 파일이 남아 다음 실행에서 쓰이지 않게 한다
        sf.write(str(part), samples, SR, subtype="PCM_16", format="WAV")
        os.replace(part, path)
        with self.lock:
            self.made += 1
        return samples


def level(samples):
    """문장마다 소리 크기를 맞춘다. 순간적으로 튀는 부분은 부드럽게 눌러 넘치지 않게 한다."""
    rms = float(np.sqrt(np.mean(samples ** 2))) if len(samples) else 0.0
    if rms == 0:
        return samples
    x = samples * (LOUDNESS / rms)
    over = np.abs(x) > KNEE
    x[over] = np.sign(x[over]) * (KNEE + (0.95 - KNEE) * np.tanh((np.abs(x[over]) - KNEE) / (0.95 - KNEE)))
    return x


UNITS = {"KB": "kilobyte", "MB": "megabyte", "GB": "gigabyte", "TB": "terabyte", "Kbps": "kilobits per second", "Mbps": "megabits per second", "Gbps": "gigabits per second"}
SPELLED = {"OSI", "KCAB", "ADR", "AFKN", "UTP"}    # 한 낱말처럼 읽히지만(kay-cab) 글자로 읽어야 하는 이름
SOUNDS = {"ICSID": "Iksid", "DRAM": "D-ram", "OSes": "operating systems"}
ROMAN = {"I": "One", "II": "Two", "III": "Three", "IV": "Four", "V": "Five", "VI": "Six"}
TEENS = ["eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"] + TEENS
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


NAMED_A = re.compile(r"^A(?=[,;)'’]|\s?[=+]|\s(?:(?:and|or|not|bar|sub) [A-Z\d]\b|[A-Z](?:[,.;:?!)]|$|\s(?:and|or|plus|minus|times|equals|is|squared|[A-Z]\b))"
                     r"|(?:plus|minus|equals|times|over|cubed|sub|is|gets|has|had|was|must|sold|sells|sent|sends|pays|paid|owes|sues|sued|wants|wins)\b"
                     r"|(?:bar|squared)(?:[,.;:?!)]|$|\s(?:and|or|plus|minus|times|equals|is|over)\b)))")


def letters(name):
    """글자 이름으로 읽는 표기. A는 관사로 읽히지 않게 eh로 적는다."""
    return " ".join("eh" if c == "A" else c for c in name)


def year(n, plural=False):
    """1976 → nineteen seventy-six, 1920s → nineteen twenties"""
    head, rest = TEENS[n // 100 - 11], n % 100
    tail = "hundred" if rest == 0 else f"oh {ONES[rest]}" if rest < 10 else ONES[rest] if rest < 20 else "-".join(filter(None, (TENS[rest // 10], ONES[rest % 10])))
    return f"{head} {tail[:-1] + 'ies' if plural and tail.endswith('y') else tail + 's' if plural else tail}"


def aloud(text):
    """발음 기호 도구가 잘못 읽는 표기를 풀어 쓴다. 소수점에서 문장을 끊고(0.1 → zero, one), 이름으로 쓴 A를 관사로 읽고(program uh),
    줄임말의 점에서 쉬는 것들이다. 자막 문장은 바뀌지 않고 음성에만 쓰인다."""
    def start(m, word):              # 문장 첫머리의 줄임말은 대문자로
        return word[0].upper() + word[1:] if m.group(0)[0].isupper() else word
    text = re.sub(r"\be\.\s?g\.,?", lambda m: start(m, "for example,"), text, flags=re.I)
    text = re.sub(r"\bi\.\s?e\.,?", lambda m: start(m, "that is,"), text, flags=re.I)
    text = re.sub(r"\bvs\.?(?=\s)", "versus", text)
    text = re.sub(r"\bcomm\.(?=\s+[a-z])", "communication", text); text = re.sub(r"\bcomm\.", "communication.", text)
    text = re.sub(r"\b(?:%s)\b" % "|".join(SOUNDS), lambda m: SOUNDS[m.group()], text)
    text = re.sub(r"\b(?:%s)\b" % "|".join(SPELLED), lambda m: letters(m.group()), text)
    text = re.sub(r"\b(?:[A-Z]\.){2,}(?=(\s*$)?)", lambda m: letters(m.group().replace(".", "")) + ("." if m.group(1) is not None else ""), text)   # U.S. → U S
    text = re.sub(r"\b(War|Part|Chapter|Section|Unit|Volume|Phase|Stage|Level|Type|Class)(\s)(%s)\b(?!['’])" % "|".join(ROMAN), lambda m: m.group(1) + m.group(2) + ROMAN[m.group(3)], text)
    # 연도: 1920s, 그리고 in 1976처럼 앞뒤 말로 보아 연도인 것 (1500 bytes 같은 수는 그대로 둔다)
    text = re.sub(r"(?<![\d.,$])(1[1-9]\d0)['’]?s\b", lambda m: year(int(m.group(1)), True), text)
    text = re.sub(r"(?:(?<=^)|(?<=[.?!]\s)|(?<=\b(?:[Ii]n|of|[Bb]y|to|or)\s)|(?<=\b(?:[Tt]he|and|was)\s)|(?<=\b(?:[Ff]rom|year|late)\s)|(?<=\b(?:[Ss]ince|[Uu]ntil|[Aa]fter|early)\s)|(?<=\b(?:[Bb]efore|[Dd]uring|[Aa]round)\s)|(?<=\bbetween\s))"
                  r"(1[1-9]\d\d)(?=[,;:?!)]|\.(?!\d)|\s*$|\s(?:[A-Z]|(?:so|that|and|to|or|when|as|by|with|for|was|were|is|the|in|because|but|which|after|before|until|on|at|it|there|an?|from)\b))",
                  lambda m: year(int(m.group(1))), text)
    def unit(m):                     # 16GB → 16 gigabytes, 1 GB → 1 gigabyte, a 4KB page → a 4 kilobyte page
        before, after = text[:m.start()], text[m.end():]
        one = re.search(r"(?:^|\s)(?:1|a|one|per)\s?$", before) or m.group().endswith("bps")
        noun = before[-1:].isdigit() and re.match(r"\s(?!(?:of|or|and|in|per|to|is|are|was|were|for|on|at|from|with|by|as|so|but|that|than|then|when|while|if|each|here|now)\b)[a-z]+", after)
        return (" " if before[-1:].isdigit() else "") + UNITS[m.group()] + ("" if one or noun else "s")
    text = re.sub(r"(?<![A-Za-z])(?:%s)\b" % "|".join(UNITS), unit, text)
    text = re.sub(r"(?<![\d.])(\d+)\.(\d+)(?![\d.]*\d)", lambda m: f"{m.group(1)} point {' '.join(m.group(2))}", text)
    # 이름으로 쓴 A: 문장 가운데의 대문자 A, 또는 문장 첫머리에서 글자 이름이나 수식이 뒤따르는 A
    parts = re.split(r"((?:^|[.?!:…][\"'”’)\]]*\s+)[\"'“‘(\[]*)", text)         # 문장 첫머리마다 나눈다
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"(?<=\s)A(?=[\s,.;:?!)'’]|$)", "eh", re.sub(NAMED_A, "Eh", parts[i]))
    return "".join(parts)


def load_texts(src, say_file):
    """문장 목록을 읽는다. 읽을 문장(say.json)이 있고 자막 문장이 그대로이면 그것을, 아니면 자막 문장을 쓴다."""
    units = [u for u in json.load(open(src, encoding="utf-8"))["units"] if u.get("en")]
    say = json.load(open(say_file, encoding="utf-8")) if Path(say_file).exists() else {}
    used = 0
    for u in units:
        entry = say.get(str(u["id"]))
        if entry and entry.get("en") == u["en"] and entry.get("say"):
            u["text"] = entry["say"]
            used += 1
        else:
            u["text"] = u["en"]
        u["text"] = aloud(u["text"])
    return units, used


def speed_for(length, room):
    """length초짜리 말을 room초 안에 넣으려면 몇 배로 읽어야 하는지. 0.05 단위로 올림하고 MAX_SPEED를 넘지 않는다."""
    if length <= room + TOLERANCE:
        return 1.0
    return min(MAX_SPEED, math.ceil(length / max(room, 0.5) * 20 - 1e-6) / 20)


def schedule(units, length_of, start, end):
    """문장마다 놓을 시각과 읽는 속도를 앞에서부터 정해 하나씩 돌려준다 (report.csv의 한 줄).
    length_of(text, speed, guess)는 그 음성의 길이(초). guess는 글자 수로 짐작한 길이다."""
    free = start          # 앞 문장의 음성이 끝나는 시각
    rate = 12.8           # 1배속에서 1초에 읽는 글자 수 (합성해 보면서 계속 고쳐 잡는다)
    seen_chars = seen_sec = 0.0
    for i, u in enumerate(units):
        nxt = units[i + 1]["start"] if i + 1 < len(units) else end
        at = max(u["start"], free + GAP)        # 이 문장을 놓을 시각
        room = nxt - GAP - at                   # 다음 문장이 시작하기 전까지 남은 시간
        text = u["text"]
        guess = len(text) / rate
        row = {"id": u["id"], "start": u["start"], "at": at, "lag": round(at - u["start"], 2),
               "speed": "", "sec": "", "chars": len(text), "state": "skip", "text": text}
        if len(text) > SKIP_CHARS or guess <= room + TOLERANCE:
            speed = speed_for(guess, room)
            sec = length_of(text, speed, guess / speed)
            if sec > room + TOLERANCE and speed < MAX_SPEED:   # 짐작보다 길게 나왔으면 한 번 더 빠르게
                faster = speed_for(sec * speed, room)
                if faster > speed:
                    sec = length_of(text, faster, sec * speed / faster)
                    speed = faster
            seen_chars += len(text)
            seen_sec += sec * speed
            rate = seen_chars / seen_sec
            free = at + sec
            row.update(speed=speed, sec=sec, state="fast" if speed > 1 else "ok")
        yield row


def prepare(units, voice, start, end, workers, tell=print):
    """필요한 음성을 workers개씩 동시에 만들어 둔다.
    아직 없는 음성은 길이를 짐작해 놓아 보고, 거기에 필요한 음성을 만든 뒤, 실제 길이로 다시 놓아 본다. 새로 필요한 것이 없으면 끝난다."""
    t0 = time.time()
    with ThreadPoolExecutor(workers) as pool:
        for part in [units[:FIRST]] + [units] * 6:
            todo = {}

            def length_of(text, speed, guess):
                sec = voice.length(text, speed)
                if sec is None:
                    todo[(text, speed)] = True
                return guess if sec is None else sec

            for _ in schedule(part, length_of, start, end):
                pass
            for n, _ in enumerate(pool.map(lambda job: voice.say(*job), todo), 1):
                if n % 20 == 0 or n == len(todo):
                    tell(f"  음성 만드는 중 {n} / {len(todo)} ({clock(time.time() - t0)} 지남)", flush=True)
            if not todo and part is units:
                break


def place_all(units, voice, start, end):
    """문장을 차례로 놓는다. 돌려주는 것: (영어 음성 전체, 문장별 기록)"""
    track = np.zeros(int((end - start) * SR) + SR, dtype=np.float32)
    rows = []
    for i, row in enumerate(schedule(units, lambda text, speed, _: len(voice.say(text, speed)) / SR, start, end)):
        rows.append(row)
        if row["state"] != "skip":
            a = int((row["at"] - start) * SR)
            clip = voice.say(row["text"], row["speed"])[:max(0, len(track) - a)]
            track[a:a + len(clip)] += level(clip)
            row["sec"] = round(row["sec"], 2)
            print(f"[{i + 1} / {len(units)}] {clock(row['at'])} 속도 {row['speed']:.2f} 밀림 {row['lag']:.1f}초 | {row['text'][:60]}", flush=True)
        row["at"] = round(row["at"], 2)
    return track[:int((end - start) * SR)], rows


def original_audio(video, start, end):
    """원래 영상의 소리를 같은 형식(한 채널, SR)으로 꺼낸다."""
    cmd = ["ffmpeg", "-loglevel", "error", "-ss", str(start), "-to", str(end), "-i", str(video),
           "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, dtype=np.float32)


def summarize(rows):
    done = [r for r in rows if r["state"] in ("ok", "fast")]
    fast = [r for r in done if r["state"] == "fast"]
    lags = sorted(r["lag"] for r in done)
    print(f"\n문장 {len(rows)}개: 그대로 {len(done) - len(fast)}개, 빠르게 {len(fast)}개, 건너뜀 {len(rows) - len(done)}개")
    if fast:
        print(f"빠르게 읽은 문장의 평균 배율 {sum(r['speed'] for r in fast) / len(fast):.2f}, "
              f"최대 배율({MAX_SPEED})로 읽은 문장 {sum(1 for r in fast if r['speed'] >= MAX_SPEED)}개")
    if lags:
        late = [x for x in lags if x > 0.5]
        print(f"밀림: 0.5초 넘게 밀린 문장 {len(late)}개, 1초 넘게 {sum(1 for x in lags if x > 1)}개, "
              f"가장 많이 밀린 시간 {lags[-1]:.1f}초")
    print(f"영어 음성 합계 {clock(sum(r['sec'] for r in done))}")


def main():
    ap = argparse.ArgumentParser(description="영어 음성 합성과 더빙")
    ap.add_argument("--src", default="subs/en.json", help="translate_subs.py가 만든 번역 결과")
    ap.add_argument("--say", default="dub/say.json", help="speech_text.py가 만든 읽을 문장 (없어도 된다)")
    ap.add_argument("--video", default="lecture01.mp4", help="소리를 바꿀 영상 (자막까지 넣은 영상은 out\\out_en_subs.mp4)")
    ap.add_argument("--out", default="out/out_en_dub.mp4")
    ap.add_argument("--start", type=float, default=0, help="처리할 구간 시작(초)")
    ap.add_argument("--end", type=float, default=None, help="처리할 구간 끝(초). 빼면 영상 끝까지")
    ap.add_argument("--voice", default="am_michael", help="목소리 이름. 남성 am_michael, am_adam / 여성 af_heart, af_bella 등")
    ap.add_argument("--bg", type=float, default=0.0, help="원래 소리를 깔아 둘 크기 (0은 없음, 0.15 정도면 작게 들림)")
    ap.add_argument("--sound-only", action="store_true", help="영상에 입히지 않고 소리 파일만 만든다 (dub\\en.m4a, --bg를 주면 dub\\en_bg.m4a도)")
    ap.add_argument("--workers", type=int, default=WORKERS, help=f"동시에 합성할 문장 수 (기본 {WORKERS})")
    ap.add_argument("--model-dir", default=None, help="음성 합성 모델을 둘 폴더 (기본: 사용자 폴더의 .cache\\kokoro-onnx)")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")

    for p in (args.src, args.video):
        if not Path(p).exists():
            raise SystemExit(f"파일을 찾지 못했습니다: {p}")
    whole = args.start == 0 and args.end is None
    end = args.end if args.end is not None else duration_of(args.video)
    units, used = load_texts(args.src, args.say)
    units = [u for u in units if args.start <= u["start"] < end]
    print(f"문장 {len(units)}개 ({clock(args.start)} ~ {clock(end)}), 읽을 문장으로 바꾼 것 {used}개 사용")

    voice = Voice(args.voice, args.model_dir, "work/dub", threads=1 if args.workers > 1 else 0)
    t0 = time.time()
    prepare(units, voice, args.start, end, args.workers)
    track, rows = place_all(units, voice, args.start, end)
    print(f"음성 합성 {voice.made}개, {clock(time.time() - t0)} 걸림")
    summarize(rows)

    Path("dub").mkdir(exist_ok=True)
    tag = "" if whole else "_part"
    with open(f"dub/report{tag}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["id", "start", "at", "lag", "speed", "sec", "chars", "state", "text"])
        w.writeheader()
        w.writerows(rows)

    sounds = [("en", track)]
    if args.bg > 0:   # 원래 소리를 작게 깔고 그 위에 영어 음성을 얹는다
        bg = original_audio(args.video, args.start, end)
        n = min(len(bg), len(track))
        mixed = track.copy()
        mixed[:n] += bg[:n] * args.bg
        sounds = [("en", track), ("en_bg", mixed)] if args.sound_only else [("en", mixed)]
    for name, sound in sounds:
        sf.write(f"dub/{name}{tag}.wav", np.clip(sound, -1, 1), SR, subtype="PCM_16")
    if args.sound_only:   # 두 가지 소리를 동시에 압축한다
        jobs = [subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-i", f"dub/{name}{tag}.wav",
                                  "-c:a", "aac", "-b:a", "160k", f"dub/{name}{tag}.m4a"]) for name, _ in sounds]
        if any([job.wait() for job in jobs]):
            raise SystemExit("소리 파일을 만들지 못했습니다.")
        if args.bg > 0:
            Path(f"dub/en_bg{tag}.wav").unlink()   # 압축하려고 잠깐 만든 것
        print("결과: " + ", ".join(f"dub/{name}{tag}.m4a" for name, _ in sounds) + f", dub/report{tag}.csv")
        return

    wav = f"dub/en{tag}.wav"
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    if not whole:
        cmd += ["-ss", str(args.start), "-to", str(end)]
    cmd += ["-i", args.video, "-i", wav, "-map", "0:v", "-map", "1:a"]
    # 전체를 만들 때는 화면을 다시 만들지 않고 그대로 옮긴다. 구간만 자를 때는 정확히 자르려고 다시 만든다
    cmd += ["-c:v", "copy"] if whole else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest", args.out]
    subprocess.run(cmd, check=True)
    print(f"결과: {args.out}, {wav}, dub/report{tag}.csv")


if __name__ == "__main__":
    main()
