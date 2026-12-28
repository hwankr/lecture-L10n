"""
강의 영상의 말소리를 한국어 글로 옮긴다(전사). 단어마다 시작·끝 시각을 함께 남긴다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\transcribe.py --end 120 --out subs\\ko_test     처음 2분만 (동작 확인)
    python ..\\..\\scripts\\transcribe.py --terms terms_ko.txt               영상 전체 (용어 힌트 사용)

필요한 것: lecture01.mp4, ffmpeg, faster-whisper (pip install faster-whisper)
           terms_ko.txt는 없어도 된다. 한 줄에 용어 하나씩 적으면 그 표기대로 받아쓸 가능성이 높아진다.
           처음 실행할 때 음성 인식 모델을 내려받는다 (large-v3-turbo 약 1.6GB).
           NVIDIA 그래픽카드가 있고 pip install nvidia-cublas-cu12 nvidia-cudnn-cu12 를 해 두면 그래픽카드로 한다 (47분 강의: CPU 8분 → 1분).
           없거나 메모리가 모자라면 CPU로 한다.
결과: subs\\ko.json        구간별 문장과 단어별 시각 (번역, 더빙, 필기 대응에 사용)
      subs\\ko.srt         한국어 자막 (영상에 띄워 시간이 맞는지 확인하는 용도)
      work\\audio_16k.wav  영상에서 뽑은 음성
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

MAX_CHARS = 38    # 자막 하나에 넣을 글자 수 (두 줄 분량)
MAX_SEC = 6.0     # 자막 하나가 덮는 최대 시간(초)
PAUSE = 0.7       # 말이 이만큼(초) 끊기면 자막을 나눈다
MIN_SHOW = 0.8    # 자막 하나가 떠 있는 최소 시간(초)
SENT_END = (".", "?", "!")


def clock(t):
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"


def duration_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def extract_audio(video, wav, start, end):
    """음성만 뽑아 16kHz 한 채널 wav로 저장한다. (음성 인식 모델이 받는 형식)"""
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    if start:
        cmd += ["-ss", str(start)]
    if end is not None:
        cmd += ["-to", str(end)]
    cmd += ["-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)]
    subprocess.run(cmd, check=True)


def load_wav(path):
    """wav를 -1~1 범위의 숫자 배열로 읽는다. 파일 경로 대신 이 배열을 모델에 넘긴다.
    (경로를 넘기면 faster-whisper가 PyAV로 파일을 여는데, PyAV 최신판과 맞지 않아 오류가 난다.)"""
    with wave.open(str(path), "rb") as f:
        pcm = f.readframes(f.getnframes())
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def read_terms(path):
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    return ", ".join(t.strip() for t in lines if t.strip())


def find_gpu():
    """그래픽카드로 할 수 있는지 본다. 할 수 있으면 필요한 파일(cuBLAS, cuDNN)을 모델이 찾을 수 있게 해 둔다. 할 수 없으면 이유를 돌려준다."""
    import ctypes
    import importlib.util
    import ctranslate2
    if ctranslate2.get_cuda_device_count() == 0:
        return "NVIDIA 그래픽카드가 없음"
    windows = os.name == "nt"
    spec = importlib.util.find_spec("nvidia")   # pip으로 설치하면 site-packages\\nvidia 아래에 들어간다
    folders = [d for root in (spec.submodule_search_locations if spec else []) for d in Path(root).glob("*/bin" if windows else "*/lib")]
    if windows:
        os.environ["PATH"] = os.pathsep.join([str(d) for d in folders] + [os.environ["PATH"]])
        folders += [Path(d) for d in os.environ["PATH"].split(os.pathsep) if d]   # 윈도우에서는 PATH에 있는 것도 직접 찾아야 한다
    for name in ("cublas64_12.dll", "cudnn64_9.dll") if windows else ("libcublas.so.12", "libcudnn.so.9"):
        path = next((d / name for d in folders if (d / name).exists()), name)
        try:
            ctypes.CDLL(str(path)) if windows else ctypes.CDLL(str(path), mode=ctypes.RTLD_GLOBAL)
        except OSError:
            return f"{name} 없음 (pip install nvidia-cublas-cu12 nvidia-cudnn-cu12)"
    return ""


def load_model(model_name, device):
    """음성 인식 모델을 불러온다. device가 auto이면 그래픽카드로 해 보고, 안 되면 CPU로 한다. cuda이면 안 될 때 이유를 알리고 멈춘다."""
    if device != "cpu":
        why = find_gpu()
        if not why:
            try:
                return open_model(model_name, "cuda")
            except RuntimeError as e:   # 다른 프로그램이 그래픽카드 메모리를 많이 쓰고 있을 때 등
                why = str(e)
        if device == "cuda":
            raise RuntimeError(f"그래픽카드를 쓰지 못합니다: {why}")
        print(f"그래픽카드를 쓰지 못해 CPU로 합니다: {why}", flush=True)
    return open_model(model_name, "cpu")


def open_model(model_name, device):
    from faster_whisper import WhisperModel

    n = os.cpu_count() or 4
    print(f"모델 불러오는 중: {model_name} ({device})", flush=True)
    return WhisperModel(
        model_name, device=device,
        compute_type="float16" if device == "cuda" else "int8",
        cpu_threads=min(n, max(4, n // 2)))


def recognize(model, audio, hotwords, offset):
    """소리를 글로 옮겨, 알아들은 구간부터 하나씩 돌려준다. offset은 이 소리가 시작하는 시각(초)."""
    # condition_on_previous_text=False: 앞 구간에서 틀린 말이 뒤 구간으로 번지거나 같은 말을 되풀이하는 것을 막는다.
    # hotwords: 용어 힌트. 30초 단위로 끊어 인식할 때마다 매번 함께 넣어 준다.
    found, _ = model.transcribe(
        audio, language="ko", beam_size=5, word_timestamps=True,
        vad_filter=True, condition_on_previous_text=False, hotwords=hotwords)
    for s in found:   # 인식이 끝난 구간부터 하나씩 넘어온다
        words = [
            {"start": round(w.start + offset, 2), "end": round(w.end + offset, 2),
             "word": w.word, "prob": round(w.probability, 3)}
            for w in (s.words or [])]
        yield {"start": round(s.start + offset, 2), "end": round(s.end + offset, 2), "text": s.text.strip(), "words": words}


def transcribe(wav, model_name, device, hotwords, offset, total):
    segments = []
    try:
        for seg in recognize(load_model(model_name, device), load_wav(wav), hotwords, offset):
            seg = {"id": len(segments) + 1, **seg}
            segments.append(seg)
            print(f"[{clock(seg['end'])} / {clock(total)}] {seg['text']}", flush=True)
    except RuntimeError as e:   # 전사하는 도중에 그래픽카드 메모리가 모자라게 된 경우
        if device != "auto":
            raise
        print(f"그래픽카드로 하다가 멈춰 CPU로 처음부터 다시 합니다: {e}", flush=True)
        return transcribe(wav, model_name, "cpu", hotwords, offset, total)
    return segments


def split_even(words, n):
    """단어 묶음을 글자 수가 비슷한 n개로 나눈다. (끝에 한두 단어만 남는 자막이 생기지 않게)"""
    total = sum(len(w["word"]) for w in words)
    parts, cur, used = [], [], 0
    for i, w in enumerate(words):
        cur.append(w)
        used += len(w["word"])
        if len(parts) < n - 1 and i < len(words) - 1 and used >= total * (len(parts) + 1) / n:
            parts.append(cur)
            cur = []
    parts.append(cur)
    return parts


def make_cues(segments):
    """구간을 자막 길이로 다시 나눈다. 말이 끊긴 곳과 문장이 끝난 곳에서 자르고, 그래도 길면 비슷한 길이로 나눈다."""
    cues = []
    for seg in segments:
        if not seg["words"]:
            cues.append([seg["start"], seg["end"], seg["text"]])
            continue
        chunks, cur = [], []
        for w in seg["words"]:
            if cur and (w["start"] - cur[-1]["end"] >= PAUSE or cur[-1]["word"].strip().endswith(SENT_END)):
                chunks.append(cur)
                cur = []
            cur.append(w)
        chunks.append(cur)
        for chunk in chunks:
            chars = sum(len(w["word"]) for w in chunk)
            n = max(math.ceil(chars / MAX_CHARS), math.ceil((chunk[-1]["end"] - chunk[0]["start"]) / MAX_SEC))
            for part in split_even(chunk, n):
                cues.append([part[0]["start"], part[-1]["end"], "".join(w["word"] for w in part).strip()])

    merged = []   # "그렇죠?"처럼 짧게 스치는 자막은 바로 이어지는 앞뒤 자막에 붙인다
    for c in (c for c in cues if c[2]):
        prev = merged[-1] if merged else None
        joinable = prev and c[0] - prev[1] < 0.3 and len(prev[2]) + len(c[2]) < MAX_CHARS
        if joinable and (prev[1] - prev[0] < MIN_SHOW or c[1] - c[0] < MIN_SHOW):
            prev[1], prev[2] = c[1], prev[2] + " " + c[2]
        else:
            merged.append(c)
    cues = merged
    for i, c in enumerate(cues):   # 그래도 짧은 자막은 다음 자막 전까지 늘린다
        want = max(c[1], c[0] + MIN_SHOW)
        nxt = cues[i + 1][0] if i + 1 < len(cues) else want
        c[1] = min(want, nxt) if nxt > c[0] else want
    return cues


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, (start, end, text) in enumerate(cues, 1):
            f.write(f"{i}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n\n")


def main():
    ap = argparse.ArgumentParser(description="강의 영상 한국어 전사")
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--start", type=float, default=0, help="처리할 구간 시작(초)")
    ap.add_argument("--end", type=float, default=None, help="처리할 구간 끝(초). 빼면 영상 끝까지")
    ap.add_argument("--model", default="large-v3-turbo", help="large-v3-turbo(빠름) 또는 large-v3(느림)")
    ap.add_argument("--device", default=os.environ.get("L10N_WHISPER_DEVICE", "auto"), choices=["auto", "cpu", "cuda"],
                    help="auto(기본): NVIDIA 그래픽카드(cuda)를 쓸 수 있으면 쓰고, 아니면 cpu. 환경변수 L10N_WHISPER_DEVICE가 있으면 그것이 기본")
    ap.add_argument("--terms", default=None, help="용어 힌트 파일 (한 줄에 용어 하나)")
    ap.add_argument("--out", default="subs/ko", help="결과 파일 이름 (확장자 제외)")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")   # 콘솔이 못 찍는 글자가 있어도 멈추지 않게

    video = Path(args.video)
    if not video.exists():
        raise SystemExit(f"영상을 찾지 못했습니다: {video}")
    end = args.end if args.end is not None else duration_of(video)
    whole = args.start == 0 and args.end is None

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    Path("work").mkdir(exist_ok=True)
    wav = Path("work") / ("audio_16k.wav" if whole else "audio_16k_part.wav")

    print(f"음성 뽑는 중: {video} ({clock(args.start)} ~ {clock(end)})")
    extract_audio(video, wav, args.start, args.end)

    t0 = time.time()
    hotwords = read_terms(args.terms) if args.terms else None
    segments = transcribe(wav, args.model, args.device, hotwords, args.start, end)
    took = time.time() - t0

    # 시각은 모두 원본 영상 기준(초)이다. 구간만 처리해도 영상의 시각과 그대로 맞는다.
    result = {"video": video.name, "model": args.model, "terms": args.terms,
              "start": args.start, "end": round(end, 2), "segments": segments}
    out.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    cues = make_cues(segments)
    write_srt(cues, out.with_suffix(".srt"))

    length = end - args.start
    print(f"\n음성 {clock(length)} 처리에 {clock(took)} 걸림 (음성 길이의 {took / length:.2f}배)")
    print(f"구간 {len(segments)}개, 자막 {len(cues)}개")
    print(f"결과: {out.with_suffix('.json')}, {out.with_suffix('.srt')}")


if __name__ == "__main__":
    main()
