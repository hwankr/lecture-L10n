"""
영어 번역을 음성으로 합성해 영상에 입힌다(더빙).

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\dub.py --end 200 --out out\\check_en_dub.mp4                      처음 3분 20초만
    python ..\\..\\scripts\\dub.py --video out\\out_en_subs.mp4 --out out\\out_en_dub.mp4     전체 (영문 화면 + 영어 자막 + 영어 음성)

필요한 것: subs\\en.json (translate_subs.py 결과), ffmpeg, pip install kokoro-onnx soundfile
           dub\\say.json이 있으면 그 문장을 읽는다 (speech_text.py 결과). 없으면 자막 문장을 그대로 읽는다.
           처음 실행할 때 음성 합성 모델(약 350MB)을 내려받는다.
결과: --out으로 정한 영상 (화면은 그대로, 소리만 영어 음성으로 바뀜)
      dub\\en.wav       영어 음성
      dub\\report.csv   문장별로 놓인 시각, 읽는 속도, 밀린 시간

하는 일: 문장마다 음성을 합성해, 원래 그 말을 한 시각에 놓는다.
        다음 문장이 시작하기 전에 다 읽지 못하면 더 빠르게 읽고(최대 1.35배), 그래도 넘치면 뒤 문장이 그만큼 밀린다.
        밀린 시간은 말이 쉬는 곳에서 줄어든다. 자리가 없을 때 "Right?" 같은 아주 짧은 문장은 건너뛴다.
합성한 음성은 work\\dub에 남겨 두므로, 다시 실행하면 이미 만든 문장은 다시 합성하지 않는다.
"""
import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 24000          # 합성 모델이 내는 음성의 표본화 주파수
GAP = 0.15          # 문장과 문장 사이에 두는 최소 간격(초)
MAX_SPEED = 1.35    # 가장 빠르게 읽는 배율
TOLERANCE = 0.25    # 이 정도(초) 넘치는 것은 빠르게 읽지 않고 둔다
SKIP_CHARS = 10     # 자리가 없을 때 건너뛰는 문장 길이 ("Right?", "Yes." 등)
LOUDNESS = 0.14     # 문장마다 소리 크기를 이 값(RMS)에 맞춘다. 원래 강의 음성보다 조금 작은 정도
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
    """문장을 음성으로 바꾼다. 한 번 만든 음성은 파일로 남겨 두고 다시 쓴다."""

    def __init__(self, voice, model_dir, cache):
        self.voice, self.model_dir, self.cache = voice, model_dir, Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.tts = None
        self.made = 0

    def load(self):
        folder = Path(self.model_dir) if self.model_dir else Path.home() / ".cache" / "kokoro-onnx"
        folder.mkdir(parents=True, exist_ok=True)
        for name in MODEL_FILES:
            if not (folder / name).exists():
                print(f"음성 합성 모델 내려받는 중: {name}")
                part = folder / (name + ".part")
                urllib.request.urlretrieve(MODEL_URL + name, part)
                part.rename(folder / name)
        from kokoro_onnx import Kokoro
        self.tts = Kokoro(str(folder / MODEL_FILES[0]), str(folder / MODEL_FILES[1]))

    def say(self, text, speed):
        key = hashlib.md5(f"{self.voice}|{speed:.2f}|{text}".encode("utf-8")).hexdigest()[:16]
        path = self.cache / f"{key}.wav"
        if path.exists():
            return sf.read(str(path), dtype="float32")[0]
        if self.tts is None:
            self.load()
        samples, sr = self.tts.create(text, voice=self.voice, speed=speed, lang="en-us")
        samples = np.asarray(samples, dtype=np.float32)
        if sr != SR:
            raise SystemExit(f"모델의 표본화 주파수가 예상과 다릅니다: {sr}")
        fade = min(len(samples) // 2, SR // 100)
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            samples[:fade] *= ramp
            samples[-fade:] *= ramp[::-1]
        sf.write(str(path), samples, SR, subtype="PCM_16")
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
    return units, used


def speed_for(length, room):
    """length초짜리 말을 room초 안에 넣으려면 몇 배로 읽어야 하는지. 0.05 단위로 올림하고 MAX_SPEED를 넘지 않는다."""
    if length <= room + TOLERANCE:
        return 1.0
    return min(MAX_SPEED, math.ceil(length / max(room, 0.5) * 20 - 1e-6) / 20)


def place_all(units, voice, start, end):
    """문장을 차례로 놓는다. 돌려주는 것: (영어 음성 전체, 문장별 기록)"""
    track = np.zeros(int((end - start) * SR) + SR, dtype=np.float32)
    rows = []
    free = start          # 앞 문장의 음성이 끝나는 시각
    rate = 12.8           # 1배속에서 1초에 읽는 글자 수 (합성해 보면서 계속 고쳐 잡는다)
    seen_chars = seen_sec = 0.0
    t0 = time.time()
    for i, u in enumerate(units):
        nxt = units[i + 1]["start"] if i + 1 < len(units) else end
        at = max(u["start"], free + GAP)        # 이 문장을 놓을 시각
        room = nxt - GAP - at                   # 다음 문장이 시작하기 전까지 남은 시간
        text = u["text"]
        guess = len(text) / rate
        row = {"id": u["id"], "start": u["start"], "at": round(at, 2), "lag": round(at - u["start"], 2),
               "speed": "", "sec": "", "chars": len(text), "state": "", "text": text}
        rows.append(row)

        if len(text) <= SKIP_CHARS and guess > room + TOLERANCE:
            row["state"] = "skip"
            continue
        speed = speed_for(guess, room)
        clip = voice.say(text, speed)
        if len(clip) / SR > room + TOLERANCE and speed < MAX_SPEED:   # 짐작보다 길게 나왔으면 한 번 더 빠르게
            faster = speed_for(len(clip) / SR * speed, room)
            if faster > speed:
                speed, clip = faster, voice.say(text, faster)
        seen_chars += len(text)
        seen_sec += len(clip) / SR * speed
        rate = seen_chars / seen_sec

        a = int((at - start) * SR)
        clip = clip[:max(0, len(track) - a)]
        track[a:a + len(clip)] += level(clip)
        free = at + len(clip) / SR
        row.update(speed=speed, sec=round(len(clip) / SR, 2), state="fast" if speed > 1 else "ok")
        print(f"[{i + 1} / {len(units)}] {clock(at)} 속도 {speed:.2f} 밀림 {row['lag']:.1f}초 | {text[:60]}", flush=True)
    print(f"음성 합성 {voice.made}개, {clock(time.time() - t0)} 걸림")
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

    voice = Voice(args.voice, args.model_dir, "work/dub")
    track, rows = place_all(units, voice, args.start, end)
    summarize(rows)

    Path("dub").mkdir(exist_ok=True)
    tag = "" if whole else "_part"
    with open(f"dub/report{tag}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["id", "start", "at", "lag", "speed", "sec", "chars", "state", "text"])
        w.writeheader()
        w.writerows(rows)

    if args.bg > 0:   # 원래 소리를 작게 깔고 그 위에 영어 음성을 얹는다
        bg = original_audio(args.video, args.start, end)
        n = min(len(bg), len(track))
        track[:n] += bg[:n] * args.bg
    wav = f"dub/en{tag}.wav"
    sf.write(wav, np.clip(track, -1, 1), SR, subtype="PCM_16")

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
