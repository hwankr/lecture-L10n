"""
수업 중에 미리 만들기: 녹화되고 있는 파일을 따라가며 전사, 번역, 음성, 필기 옮기기를 그때그때 해 둔다.
수업이 끝났을 때는 마지막 1분 남짓만 남아 있으므로 완성 영상이 바로 나온다. (녹화가 끝난 영상을 한꺼번에 처리하는 것은 run_all.py)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\live_lesson.py D:\\녹화\\오늘.mkv     녹화하는 파일 (아직 없으면 생길 때까지 기다린다)
    python ..\\..\\scripts\\live_lesson.py D:\\녹화              폴더를 주면, 지금부터 거기에 새로 생기는 영상을 녹화 파일로 본다
  1) 수업 전에 켠다. 강의자료 번역과 모델 불러오기를 마치면 "준비됐습니다"라고 나온다
  2) 녹화를 시작하고 수업을 한다
  3) 녹화를 멈춘다. 멈춘 것을 스스로 알아채고 남은 것을 마저 한다

필요한 것: slides_ko.pptx (한국어 강의자료), 있으면 terms_ko.txt. 프로그램과 API 키는 run_all.py와 같다
           녹화는 mkv로 한다 (OBS: 설정 > 출력 > 녹화 형식). mp4는 녹화가 끝나야 읽을 수 있어서, 끝난 뒤에 한꺼번에 처리하게 된다
결과: run_all.py와 같다 (out\\out_en_ink_dub.mp4, out\\out_en_ink_dub_bg.mp4, out\\out_en_ink_subs.mp4와 중간 결과들)
      녹화한 것은 lecture01.mp4로도 옮겨 담으므로, 고칠 것이 있으면 그 뒤로는 run_all.py로 이어서 하면 된다
      work\\live\\   progress.csv (수업 중에 어디까지 만들었는지), summary.txt (수업이 끝난 뒤 무엇이 몇 초에 끝났는지), log.txt

하는 일:
    녹화 파일을 10초짜리 화면 조각과 소리로 나눠 받는다
    화면: 몇 페이지인지 보고, 처음 보는 페이지면 영문 화면과 구 짝을 만든다 → 필기를 따라가며 옮겨 그려 1분짜리 영상 조각으로 둔다
    소리: 18~30초마다 말이 쉬는 곳에서 끊어 받아쓴다 → 1분마다 번역하고 읽을 문장으로 바꾼다 → 음성을 만들어 소리 파일에 이어 쓴다
    자막: 그 1분에 나올 자막이 다 정해지면 영상 조각에 입힌다
    수업이 끝나면 남은 것을 마저 하고, 영상 조각을 이어 붙여 소리와 합친다
  단계마다 쓰는 방법은 run_all.py가 돌리는 스크립트들과 같다. 순서만 "앞에서부터 조금씩"으로 바뀐다.
"""
import argparse
import contextlib
import csv
import ctypes
import io
import json
import multiprocessing
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
from collections import deque
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "screen")]

import align_phrases            # noqa: E402
import build_timeline           # noqa: E402
import burn_subs                # noqa: E402
import dub                      # noqa: E402
import ink_events               # noqa: E402
import make_pairs               # noqa: E402
import move_ink                 # noqa: E402
import render_en                # noqa: E402
import run_all                  # noqa: E402
import speech_text              # noqa: E402
import transcribe               # noqa: E402
import translate_subs as ts     # noqa: E402
import view                     # noqa: E402
from frames import color_args, open_video, read_frames, read_times, video_info  # noqa: E402

WORK = Path("work/live")
RATE = 16000              # 받아쓰기에 쓰는 소리의 표본화 주파수
PIECE_SEC = 10            # 화면 조각 하나의 길이(초)
PART_SEC = 60             # 옮겨 그린 영상 조각 하나의 길이(초)
LISTEN = (18, 30)         # 한 번에 받아쓰는 길이(초): 이 사이에서 말이 가장 오래 쉬는 곳까지
ASK_SEC = 60              # 말이 이만큼(초) 모이면 번역을 맡긴다
ASK_LAST = 8              # 수업이 끝난 뒤 남은 문장은 이만큼씩 나눠 동시에 맡긴다 (응답이 빨리 오게)
SPEAK_AT_ONCE = 3         # 수업 중에 동시에 합성하는 문장 수 (끝난 뒤에는 코어 수만큼)
QUIET_SEC = 1.5           # 녹화 파일이 이만큼(초) 그대로이고, 쓰고 있는 프로그램도 없으면 끝난 것으로 본다
RETRY_SEC = (10, 30, 60, 60, 60)   # 요청이 실패하면 (인터넷이 잠깐 끊긴 때 등) 이만큼씩 쉬었다가 다시 한다
DELAY, BG = float(run_all.DELAY), float(run_all.BG)   # 옮길 자리를 몇 초 뒤까지 보고 정할지, 원래 강의 소리를 깔아 두는 크기
VIDEO_TYPES = (".mkv", ".ts", ".flv", ".mp4", ".mov")
clock = transcribe.clock


class Stopped(Exception):
    """다른 스레드가 오류로 멈춰서 함께 멈춘다."""


def ffmpeg(*args, **more):
    return subprocess.Popen(["ffmpeg", "-y", "-v", "error", *map(str, args)], **more)


def finish(proc, what):
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg가 실패했습니다: {what}")


def being_written(path):
    """다른 프로그램이 이 파일에 쓰려고 열어 두고 있는지. 알아볼 수 없는 시스템이면 None."""
    if os.name != "nt":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    # 읽기로 열면서 "쓰는 프로그램과는 함께 열지 않겠다"고 하면, 쓰는 프로그램이 있을 때만 거절당한다. 파일은 바뀌지 않는다
    handle = kernel.CreateFileW(str(path), 0x80000000, 0x1 | 0x4, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        return ctypes.get_last_error() == 32
    kernel.CloseHandle(ctypes.c_void_p(handle))
    return False


def longest_pause(audio):
    """LISTEN 사이에서 말이 가장 오래 쉬는 곳의 가운데 (표본 번호)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    said = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=100, speech_pad_ms=0))
    edges = [0] + [v for s in said for v in (s["start"], s["end"])] + [len(audio)]
    lo = LISTEN[0] * RATE
    pauses = [(max(a, lo), b) for a, b in zip(edges[::2], edges[1::2]) if b > lo]
    a, b = max(pauses, key=lambda p: p[1] - p[0])
    return (a + b) // 2 if b > a else len(audio)


# ---------- 필기를 따라가며 옮겨 그리기 (따로 도는 프로세스) ----------

def draw(inbox, outbox, video):
    """화면 조각을 차례로 받아 영문 화면에 필기를 옮겨 그리고, 1분짜리 영상 조각으로 내놓는다.
    추적은 ink_events.Tracker, 그리기는 move_ink.PageInk를 그대로 쓴다. DELAY초 늦게 그리므로 그 사이에 대상이 정해진 획은 처음부터 영어 자리에 그려진다."""
    x, y, w, h = ink_events.RECT
    pages, inks, tables, plan_of = [], {}, {}, {}   # 추적할 페이지 / 페이지 → 그릴 화면 / 페이지 → 대응표 / 획 → 옮길 계획
    held = deque()                          # 아직 그리지 않은 프레임: (시각, 프레임, 페이지 번호)
    tr, first_t, count, drawn, tagged = None, None, 0, 0, []   # tagged: 영상으로 만들 때 줄 색 설정
    enc, part, in_part, known, habits = None, "", 0, {}, move_ink.PenHabits()

    def next_job():
        """할 일을 하나 받는다. 이 프로세스를 띄운 프로그램이 꺼졌으면 여기서도 끝낸다."""
        while True:
            try:
                return inbox.get(timeout=2)
            except queue.Empty:
                if not multiprocessing.parent_process().is_alive(): os._exit(1)

    def add_page(no):
        name = f"page_{no:02d}"
        ko, en, lines, align = (Path(p) for p in (f"pages_ko/{name}.png", f"prepared_en/{name}.png", f"work/lines/{name}.json", f"align/{name}.json"))
        if ko.exists() and en.exists():
            ko, en = ink_events.imread_any(ko), ink_events.imread_any(en)
        else:                               # 영어로 바꿀 글이 없거나 준비하지 못한 페이지는 원래 화면을 그대로 쓴다
            ko = en = render_en.clean_ink(ink_events.imread_any(f"pages/{name}.png"))
        pages.append(ink_events.Page(no, ko, en, json.loads(lines.read_text(encoding="utf-8")) if lines.exists() else []))
        inks[no] = move_ink.PageInk(no, ko, en, None, [])
        if align.exists():
            paras = json.loads(align.read_text(encoding="utf-8"))["paras"]
            tables[no] = paras, {p["id"]: p for pa in paras for p in pa["pairs"]}

    def collect():
        """대상이 정해진 획은 옮길 계획을 세우고, 지워진 획은 지워진 시각을 적는다."""
        for st in tr.closed:
            if st["page"] in inks:          # 펜의 굵기와, 글자가 필기 위로 비치는지를 획마다 배운다
                habits.learn(st, inks[st["page"]]); move_ink.UNDER[:] = habits.under()
            if st["page"] not in tables: continue
            paras, by_id = tables[st["page"]]
            for r in align_phrases.strokes_on_pairs([st], st["page"], paras):
                if r["move"] and r["pairs"] and not r["drawing"]:
                    pg = inks[st["page"]]
                    plan_of[st["id"]] = move_ink.plan_stroke(st, [by_id[i] for i in r["pairs"]], (h, w), pg.text, habits.width(st["pen"]))
                    pg.plans.append(plan_of[st["id"]])
                    pg.measure_width(pg.plans)
        for st in tr.erased:
            if st["id"] in plan_of: plan_of[st["id"]]["erased"] = st["erased"]
        tr.closed.clear(); tr.erased.clear()

    def close_part():
        nonlocal enc, in_part
        if enc is None: return
        enc.stdin.close(); finish(enc, part)
        outbox.put(("part", part, (drawn - in_part) / tr.fps, drawn / tr.fps))
        enc, in_part = None, 0

    def emit(t, frame, no):
        nonlocal enc, part, in_part, drawn
        pg = inks.get(no)
        if pg is not None:
            crop = frame[y:y + h, x:x + w]
            for n, color in move_ink.pen_colors(pg, crop, known).items():   # 펜 색을 영상에서 잰다
                known[n] = move_ink.COLORS[n] = color
            frame[y:y + h, x:x + w] = pg.compose(crop, pg.alpha(crop), t, DELAY)
        if enc is None:
            part = str(WORK / "ink" / f"{round(drawn / tr.fps / PART_SEC):04d}.mp4")
            enc = ffmpeg("-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{frame.shape[1]}x{frame.shape[0]}", "-r", tr.fps, "-i", "-",
                         *tagged, "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, "-pix_fmt", "yuv420p", "-threads", 4, part, stdin=subprocess.PIPE)
        enc.stdin.write(frame.data)
        in_part += 1; drawn += 1
        if in_part == round(PART_SEC * tr.fps):
            close_part()

    try:
        while True:
            what, *job = next_job()
            if what == "page":
                add_page(*job)
            elif what == "piece":
                path, start = job
                if tr is None:
                    tr, tagged = ink_events.Tracker(pages, video_info(path)[0]), color_args(path)
                for rel, frame in read_frames(path):
                    t = start + rel
                    if first_t is None: first_t = t
                    count += 1
                    if pages: tr.feed(t, frame[y:y + h, x:x + w])
                    collect()
                    held.append((t, frame, tr.cur.no if tr.cur else None))
                    while held[0][0] <= t - DELAY + 1e-6: emit(*held.popleft())
                outbox.put(("at", t))
            else:
                break
        t_end = first_t + count / tr.fps
        tr.finish(t_end); collect()
        while held: emit(*held.popleft())
        close_part()
        outbox.put(("drawn",))
        with contextlib.redirect_stdout(io.StringIO()):      # 집계는 ink\summary.txt에 남는다
            ink_events.save_results(tr, sorted(pages, key=lambda p: p.no), ink_events.Speech("", ""), video, first_t, count, t_end, Path("ink"), table=False)
        outbox.put(("saved",))
    except BaseException:   # noqa: BLE001
        outbox.put(("error", traceback.format_exc()))


# ---------- 영어 음성을 앞에서부터 소리 파일에 이어 쓰기 ----------

class SoundTrack:
    """문장을 놓는 대로 소리 파일을 앞에서부터 만들어 간다: 영어 음성(en), 거기에 원래 소리를 작게 깐 것(en_bg).
    다 놓은 뒤에 한꺼번에 압축하면 47분 강의에서 20초쯤 걸리므로, 압축도 그때그때 해 둔다."""

    def __init__(self, original):
        Path("dub").mkdir(exist_ok=True)
        self.original = original                            # 원래 강의 소리 (16비트, dub.SR)
        self.done, self.tail = 0, np.zeros(0, np.float32)   # 파일에 쓴 데까지(표본 번호), 그 뒤에 놓인 소리
        self.wav = dub.sf.SoundFile("dub/en.wav", "w", dub.SR, 1, subtype="PCM_16")
        self.encoders = {name: ffmpeg("-f", "s16le", "-ar", dub.SR, "-ac", 1, "-i", "-", "-c:a", "aac", "-b:a", "160k", f"dub/{name}.m4a",
                                      stdin=subprocess.PIPE) for name in ("en", "en_bg")}

    def reach(self, n):
        """아직 쓰지 않은 소리를 n표본까지 늘려 둔다 (빈 곳은 조용하다)."""
        if n > len(self.tail):
            self.tail = np.concatenate([self.tail, np.zeros(n - len(self.tail), np.float32)])

    def place(self, at, clip):
        a = int(at * dub.SR) - self.done
        self.reach(a + len(clip))
        self.tail[a:a + len(clip)] += clip

    def write_until(self, t):
        """t초까지는 더 놓을 소리가 없다. 거기까지 파일에 쓴다."""
        n = int(t * dub.SR) - self.done
        if n <= 0: return
        self.reach(n)
        voice, self.tail = self.tail[:n], self.tail[n:].copy()
        under = np.zeros(n, np.float32)
        got = np.fromfile(self.original, np.int16, n, offset=self.done * 2)
        under[:len(got)] = got / 32768
        self.done += n
        for name, sound in (("en", voice), ("en_bg", voice + under * BG)):
            data = np.round(np.clip(sound, -1, 1) * 32767).astype(np.int16)
            self.encoders[name].stdin.write(data.tobytes())
            if name == "en": self.wav.write(data)

    def close(self, length):
        self.write_until(length)
        self.wav.close()
        for enc in self.encoders.values(): enc.stdin.close()
        for name, enc in self.encoders.items(): finish(enc, f"dub/{name}.m4a")


# ---------- 수업 하나 ----------

class Lesson:
    """수업 하나를 따라가는 동안 여러 스레드가 함께 보는 것. 새로 생긴 것이 있으면 알리고(tell), 필요한 것이 생길 때까지 기다린다(wait)."""

    def __init__(self, args):
        self.args = args
        self.news, self.files = threading.Condition(), threading.Lock()   # files: screen_spec.json처럼 여러 페이지가 함께 쓰는 파일을 고칠 때
        self.error, self.began, self.marks = None, time.time(), {}
        self.recording, self.ended, self.length = None, False, None       # 녹화 파일, 녹화가 끝났는지, 전체 길이(초)
        self.pieces, self.first = [], None                                # 화면 조각 (파일, 시작 시각), 첫 프레임의 시각
        self.rows, self.crops, self.timeline = [], {}, []                 # 1초마다 본 결과, 줄인 화면, 페이지가 떠 있던 구간 (시작, 끝, 페이지)
        self.pages, self.worded = {}, set()                               # 페이지 → 준비가 끝났는지 / 영어 문장이 정해진 페이지
        self.released, self.scanned = [], False                           # 어느 페이지인지 정해진 조각, 화면을 끝까지 봤는지
        self.parts, self.burned, self.drawn_to = [], [], 0.0              # 옮겨 그린 영상 조각, 자막까지 입힌 것, 어디까지 그렸는지(초)
        self.drawn = self.saved = False                                   # 끝까지 그렸는지, 필기 기록까지 남겼는지
        self.segments, self.heard_to = [], 0.0                            # 받아쓴 구간, 어디까지 받아썼는지(초)
        self.units, self.asked, self.all_units = [], 0, False             # 문장, 그중 번역을 맡긴 수, 문장이 더 없는지
        self.got, self.spoken, self.say = set(), set(), {}                # 번역이 끝난 문장, 읽을 문장까지 정해진 문장, 읽을 문장
        self.voiced_to = 0.0                                              # 어디까지 음성을 놓았는지(초)

    # ----- 알리고 기다리기 -----

    def tell(self, **changes):
        with self.news:
            for name, value in changes.items(): setattr(self, name, value)
            self.news.notify_all()

    def wait(self, ready):
        """ready()가 참이 될 때까지 기다린다. 다른 스레드가 오류로 멈췄으면 여기서도 멈춘다."""
        with self.news:
            while True:
                if self.error: raise Stopped()
                if ready(): return
                self.news.wait(0.2)

    def rest(self, sec):
        if self.error: raise Stopped()
        time.sleep(sec)

    def start(self, work, *args):
        def run():
            try:
                work(*args)
            except Stopped:
                pass
            except BaseException as e:   # noqa: BLE001
                self.log(traceback.format_exc())
                self.tell(error=self.error or f"{work.__name__}: {type(e).__name__}: {e}")
        thread = threading.Thread(target=run, name=work.__name__, daemon=True)
        thread.start()
        return thread

    def insist(self, what, ask):
        """인터넷을 쓰는 일을 한다. 실패하면 쉬었다가 다시 한다."""
        for sec in (*RETRY_SEC, None):
            try:
                return ask()
            except Exception as e:   # noqa: BLE001
                if sec is None: raise
                self.say_line(f"[주의] {what} 요청이 실패해 {sec}초 뒤에 다시 합니다: {type(e).__name__}: {e}")
                self.rest(sec)

    def mark(self, what):
        """무엇이 언제 끝났는지 적어 둔다 (summary.txt에 쓴다)."""
        self.marks[what] = time.time()

    def log(self, text, **_):
        with open(WORK / "log.txt", "a", encoding="utf-8") as f: f.write(f"{time.strftime('%H:%M:%S')} {text}\n")

    def say_line(self, text):
        self.log(text)
        print(f"[수업 {clock(self.heard() / RATE)}] {text}", flush=True)

    # ----- 수업 전 -----

    def before_class(self):
        """수업 전에 할 수 있는 것을 해 둔다: 강의자료 번역, 슬라이드 그림, 음성 인식과 합성 모델 불러오기, 필기 프로세스 켜기."""
        if not Path("slides_ko.pptx").is_file():
            raise SystemExit(f"한국어 강의자료(slides_ko.pptx)가 없습니다: {Path.cwd()}  (차시 폴더에서 실행했는지 확인하세요)")
        made = [p for p in (self.args.video, "timeline.csv", "pages", "subs", "ink", "dub", "out") if Path(p).exists()]
        if made:
            raise SystemExit(f"이미 다른 결과가 있는 폴더입니다: {', '.join(made)}\n새 차시 폴더에 slides_ko.pptx를 넣고 시작하세요. (있던 결과를 이어서 만들려면 run_all.py)")
        if subprocess.run([sys.executable, str(HERE / "run_all.py"), "--to", "slides"]).returncode != 0:
            raise SystemExit("강의자료를 준비하지 못했습니다.")
        self.spot, self.place = burn_subs.load(), run_all.place_mark(Path("."))   # 자막 위치 (captions.json). 수업 중에 바꿔도 이대로 끝까지 간다
        shutil.rmtree(WORK, ignore_errors=True)
        for d in (WORK / "pieces", WORK / "pages", WORK / "ink", WORK / "subs", "pages", "work/lines", "subs", "out"):
            Path(d).mkdir(parents=True, exist_ok=True)
        (WORK / "progress.csv").write_text("time,recorded,drawn,transcribed,translated,voiced,pages_waiting\n")
        self.inbox, self.outbox = multiprocessing.Queue(), multiprocessing.Queue()
        self.drawer = multiprocessing.Process(target=draw, args=(self.inbox, self.outbox, self.args.video), daemon=True)
        self.drawer.start()
        self.hotwords = transcribe.read_terms("terms_ko.txt") if Path("terms_ko.txt").exists() else None
        self.model = transcribe.load_model(self.args.model, self.args.device)
        self.translator = ts.ClaudeTranslator(self.args.translator)
        self.voice = dub.Voice(self.args.voice, None, "work/dub", threads=1)
        self.voice.load()

    # ----- 녹화 파일 따라가기 -----

    def find_recording(self):
        """녹화 파일이 생기기를 기다린다. 폴더를 받았으면 이 프로그램을 켠 뒤에 새로 생긴 영상 중 가장 나중 것."""
        given = Path(self.args.recording)
        born = lambda p: getattr(p.stat(), "st_birthtime", p.stat().st_mtime)
        while True:
            files = [given]
            if given.is_dir():
                files = [p for p in given.iterdir() if p.suffix.lower() in VIDEO_TYPES and born(p) >= self.began]
            files = [p for p in files if p.is_file() and p.stat().st_size > 0]
            if files:
                return max(files, key=born)
            self.rest(0.5)

    def new_bytes(self, rec):
        """녹화 파일에 새로 쓰인 것을 쓰이는 대로 돌려준다. 새로 쓰인 것이 없을 때는 빈 값을 돌려주고, 녹화가 끝나면 멈춘다."""
        quiet, over = time.time(), False
        with open(rec, "rb", buffering=0) as f:
            while True:
                data = f.read(1 << 20)
                if data:
                    quiet, over = time.time(), False
                elif over:            # 끝난 것을 확인한 뒤에 한 번 더 읽어도 새로 쓰인 것이 없다
                    return
                elif time.time() - quiet > QUIET_SEC:
                    writing = being_written(rec)
                    over = time.time() - quiet > 10 if writing is None else not writing
                yield data

    def follow(self):
        """녹화 파일에 새로 쓰인 만큼을 ffmpeg에 넘겨, 화면은 10초짜리 조각으로, 소리는 받아쓰기용과 깔아 둘 것으로 나눠 받는다."""
        rec = self.find_recording()
        self.tell(recording=rec)
        print(f"녹화 파일을 찾았습니다: {rec}", flush=True)
        whole = rec.suffix.lower() in (".mp4", ".mov")
        if whole:
            print("mp4는 녹화가 끝나야 읽을 수 있어서, 끝날 때까지 기다렸다가 한꺼번에 처리합니다. 다음에는 mkv로 녹화하세요.", flush=True)
            for data in self.new_bytes(rec): self.rest(0 if data else 0.2)
        pcm = lambda rate, name: ["-map", "0:a:0", "-ac", 1, "-ar", rate, "-f", "s16le", "-flush_packets", 1, WORK / name]
        proc = ffmpeg("-i", rec if whole else "pipe:0",
                      "-map", "0:v:0", "-c", "copy", "-f", "segment", "-segment_time", PIECE_SEC, "-segment_format", "matroska",
                      "-segment_list", WORK / "pieces.csv", "-segment_list_type", "csv", WORK / "pieces" / "%05d.mkv",
                      *pcm(RATE, "sound_16k.pcm"), *pcm(dub.SR, "sound_24k.pcm"), "-map", "0:a:0", "-c", "copy", WORK / "sound.mka",
                      stdin=subprocess.PIPE, stderr=open(WORK / "ffmpeg.log", "w"))
        for data in [] if whole else self.new_bytes(rec):
            if data: proc.stdin.write(data)
            self.look_for_pieces()
            self.rest(0.2 if len(data) < 1 << 20 else 0)     # 한 번에 다 읽지 못했으면 밀린 것이 있으므로 쉬지 않는다
        self.marks["녹화가 끝남"] = rec.stat().st_mtime
        proc.stdin.close()
        while proc.poll() is None:
            self.look_for_pieces(); self.rest(0.1)
        finish(proc, f"녹화 파일 나누기 (이유는 {WORK / 'ffmpeg.log'})")
        self.look_for_pieces()
        self.tell(ended=True, length=self.heard() / RATE)
        print(f"\n녹화가 끝났습니다. 길이 {clock(self.length)}. 남은 것을 마저 합니다.", flush=True)

    def look_for_pieces(self):
        """ffmpeg가 다 쓴 조각을 목록에 더한다. 시각은 첫 프레임을 0초로 센다."""
        listed = WORK / "pieces.csv"
        text = listed.read_text(encoding="utf-8") if listed.exists() else ""
        new = []
        for line in text[:text.rfind("\n") + 1].splitlines()[len(self.pieces):]:
            name, start, _ = line.split(",")
            path = str(WORK / "pieces" / name)
            if self.first is None:
                probe = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=start_time", "-of", "csv=p=0", path]
                start = self.first = float(subprocess.run(probe, capture_output=True, text=True, check=True).stdout.strip(" ,\r\n"))
                size = video_info(path)[2:]
                if size != view.FRAME:
                    print(f"[주의] 녹화 화면이 {size[0]}x{size[1]}입니다. 슬라이드 자리를 {view.FRAME[0]}x{view.FRAME[1]} 기준으로 정해 두어서, 이대로는 페이지를 알아보지 못합니다.", flush=True)
            new.append((path, float(start) - self.first))
        if new: self.tell(pieces=self.pieces + new)

    def heard(self):
        """지금까지 들어온 소리의 길이 (표본 수)."""
        try:
            return os.path.getsize(WORK / "sound_16k.pcm") // 2
        except OSError:
            return 0

    # ----- 화면: 몇 페이지인지, 처음 보는 페이지 준비 -----

    def scan(self):
        """조각마다 1초에 한 장씩 보고 몇 페이지인지 정한다 (build_timeline.py와 같은 방법)."""
        self.numbers, grays, self.slide_colors = build_timeline.load_slides("ko")
        x, y, w, h = build_timeline.RECT
        recent, next_sec, done = {}, 0, 0

        def settle(last):
            """지금까지 본 것으로 페이지 구간을 정한다. 새 페이지는 준비를 시작하고, 앞뒤가 다 보인 조각은 필기 쪽에 넘긴다."""
            visits = [(s["rows"][0][0], s["rows"][-1][0] + 1, self.numbers[s["idx"]], s) for s in build_timeline.merge_rows(self.rows)]
            for a, b, no, s in visits:
                if no in self.pages or not (b - a >= build_timeline.MIN_SEGMENT or last): continue
                secs = [r[0] for r in s["rows"] if r[1] == s["idx"] and r[0] in recent]
                best = None                                  # 넘어온 직후 1초는 빼고, 필기가 가장 적은 화면 (extract_pages.py와 같은 기준)
                for sec in [q for q in secs if q > a] or secs:
                    ink = float((view.pen_mask(recent[sec]) > 0).mean())
                    if best is None or ink < best[0] - 1e-4: best = (ink, sec)
                if best is None: continue
                cv2.imencode(".png", recent[best[1]])[1].tofile(f"pages/page_{no:02d}.png")
                self.say_line(f"{no}페이지가 처음 나옴 ({clock(a)}). 영문 화면과 구 짝을 만드는 중")
                self.pages[no] = False
                self.start(self.prepare_page, no)
            ready = []
            for k in range(len(self.released), done if last else done - 1):
                path, start = self.pieces[k]
                end = self.pieces[k + 1][1] if k + 1 < done else 1e9
                ready.append((path, start, {no for a, b, no, _ in visits if a < end and b > start}))
            self.tell(released=self.released + ready, timeline=[v[:3] for v in visits])

        while True:
            self.wait(lambda: len(self.pieces) > done or self.ended)
            if done == len(self.pieces): break
            path, start = self.pieces[done]
            cap = open_video(path)
            for rel in read_times(cap):
                if start + rel + 1e-3 < next_sec: continue
                ok, frame = cap.retrieve()
                if not ok: break
                sec = max(next_sec, int(start + rel)); next_sec = sec + 1
                crop = frame[y:y + h, x:x + w]
                row, small = build_timeline.look(sec, crop, grays, self.slide_colors)
                self.rows.append(row); self.crops[sec] = cv2.imencode(".jpg", small)[1]
                recent[sec] = crop.copy()
            cap.release()
            done += 1
            settle(False)
            for sec in [q for q in recent if q < next_sec - 30]: del recent[sec]
        settle(True)
        self.tell(scanned=True)

    def run_script(self, log, script, *args):
        """스크립트 하나를 실행한다. 출력은 log에 남긴다."""
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"\n$ {script} {' '.join(map(str, args))}\n"); f.flush()
            code = subprocess.run([sys.executable, "-u", str(HERE / script), *map(str, args)], stdout=f, stderr=subprocess.STDOUT,
                                  env=dict(os.environ, PYTHONIOENCODING="utf-8")).returncode
        if code != 0:
            raise RuntimeError(f"{script} 실패 (이유는 {log})")

    def add_to(self, target, one_page, dump):
        """페이지 하나의 결과를 모든 페이지가 함께 쓰는 파일에 더한다."""
        with self.files:
            whole = json.load(open(target, encoding="utf-8")) if Path(target).exists() else {}
            whole.update(json.load(open(one_page, encoding="utf-8")))
            Path(target).write_text(dump({n: whole[n] for n in sorted(whole)}), encoding="utf-8")

    def prepare_page(self, no):
        """처음 보는 페이지: 글자 줄 → 화면 번역 → 영문 화면 → 구 짝 → 대응표. 페이지마다 따로 돌고, 실패하면 그 페이지만 만들어진 데까지 쓴다."""
        name, t0 = f"page_{no:02d}", time.time()
        spec, align, log = (WORK / "pages" / f"{name}{end}" for end in ("_spec.json", "_align.json", ".log"))
        try:
            try: self.insist(f"{no}페이지 글자 줄", lambda: self.run_script(log, "screen/detect_lines.py", "pages", "work/lines", name, "--ask"))
            except RuntimeError: self.run_script(log, "screen/detect_lines.py", "pages", "work/lines", name)      # 끝내 물어보지 못하면 글자 인식만으로 찾는다
            self.insist(f"{no}페이지 화면 번역", lambda: self.run_script(log, "screen/make_spec.py", name, "--spec", spec))
            if spec.exists() and name in json.loads(spec.read_text(encoding="utf-8")):   # 영어로 바꿀 문단이 없는 페이지면 비어 있다
                self.add_to("screen_spec.json", spec, lambda d: json.dumps(d, ensure_ascii=False, indent=1) + "\n")
                self.worded.add(no); self.tell()
                self.run_script(log, "screen/render_en.py", "pages", "work/lines", spec, "prepared_en", name)
                self.insist(f"{no}페이지 구 짝", lambda: self.run_script(log, "screen/make_pairs.py", name, "--spec", spec, "--align", align))
            if align.exists():       # 표지처럼 파란 배경인 페이지는 짝을 만들지 않는다
                self.add_to("align_spec.json", align, make_pairs.dump_spec)
                self.run_script(log, "screen/align_phrases.py", name, "--spec", spec, "--align", align)
            self.say_line(f"{no}페이지 준비됨 ({time.time() - t0:.0f}초)")
        except Exception as e:   # noqa: BLE001
            if self.error: raise Stopped()
            self.say_line(f"[주의] {no}페이지를 끝까지 준비하지 못함: {e}")
        self.pages[no] = True
        self.worded.add(no); self.tell()

    # ----- 화면: 필기 옮겨 그리기, 자막 입히기 -----

    def send(self):
        """조각을 차례대로 필기 프로세스에 넘긴다. 그 조각에 나오는 페이지가 모두 준비된 뒤에 넘긴다."""
        n, sent = 0, set()
        while True:
            self.wait(lambda: len(self.released) > n or self.scanned)
            if n == len(self.released): break
            path, start, needed = self.released[n]
            self.wait(lambda: all(self.pages.get(no, True) for no in needed))
            for no in sorted(needed - sent):
                if no in self.pages: self.inbox.put(("page", no)); sent.add(no)
            self.inbox.put(("piece", path, start))
            n += 1
        self.inbox.put(("end",))

    def receive(self):
        """필기 프로세스가 내놓는 것을 받는다."""
        while not self.saved:
            try:
                what, *got = self.outbox.get(timeout=0.5)
            except queue.Empty:
                self.rest(0)
                if not self.drawer.is_alive(): raise RuntimeError("필기를 옮기는 프로세스가 꺼졌습니다")
                continue
            if what == "part": self.tell(parts=self.parts + [got])
            elif what == "at": self.tell(drawn_to=got[0])
            elif what == "drawn": self.mark("필기 옮겨 그리기"); self.tell(drawn=True)
            elif what == "saved": self.tell(saved=True)
            else: raise RuntimeError(got[0])

    def subs_ready(self, t):
        """t초 앞에 뜨는 자막이 모두 정해졌는지."""
        return (self.all_units or self.heard_to >= t) and all(u["id"] in self.got for u in self.units if u["start"] < t)

    def burn(self):
        """옮겨 그린 영상 조각에 자막을 입힌다 (burn_subs.py와 같은 모양과 위치)."""
        while True:
            self.wait(lambda: len(self.parts) > len(self.burned) or self.drawn)
            if len(self.burned) == len(self.parts): break
            path, start, end = self.parts[len(self.burned)]
            self.wait(lambda: self.subs_ready(end))
            ass, out = (f"{WORK.as_posix()}/subs/{Path(path).stem}{kind}" for kind in (".ass", ".mp4"))
            cues = [(a, b, "\n".join(lines)) for a, b, lines in ts.make_cues(list(self.units))]
            _, look = burn_subs.write_ass(cues, ass, *burn_subs.video_size(path), "Arial", burn_subs.SIZE, *self.spot.values(), start, end)
            finish(ffmpeg("-i", path, "-vf", look, "-c:v", "libx264", "-preset", "veryfast", "-crf", 20, out), out)
            self.tell(burned=self.burned + [out])
        self.mark("자막 입히기")

    # ----- 소리: 받아쓰기, 번역, 음성 -----

    def listen(self):
        """소리가 쌓이는 대로 말이 쉬는 곳에서 끊어 받아쓴다."""
        done, most = 0, LISTEN[1] * RATE
        while True:
            self.wait(lambda: self.heard() - done >= most or self.ended)
            last = self.ended and self.heard() - done <= most
            audio = np.fromfile(WORK / "sound_16k.pcm", np.int16, most, offset=done * 2).astype(np.float32) / 32768
            audio = audio[:len(audio) if last else longest_pause(audio)]
            hear = lambda: list(transcribe.recognize(self.model, audio, self.hotwords, done / RATE)) if len(audio) > RATE // 10 else []
            try:
                found = hear()
            except RuntimeError as e:   # 도중에 그래픽카드 메모리가 모자라게 된 경우
                self.say_line(f"[주의] 그래픽카드로 받아쓰지 못해 CPU로 바꿉니다: {e}")
                self.model = transcribe.load_model(self.args.model, "cpu")
                found = hear()
            done += len(audio)
            self.segments += [{"id": k, **seg} for k, seg in enumerate(found, len(self.segments) + 1)]
            self.hand_over(done / RATE, last)
            if last: break
        self.mark("받아쓰기")

    def hand_over(self, heard_to, last):
        """받아쓴 것을 문장으로 묶고, 말이 ASK_SEC만큼 모였으면 번역을 맡긴다. 마지막 문장은 뒤에 말이 더 붙을 수 있어서, 말이 끊긴 뒤에 맡긴다."""
        with self.news:
            for k, u in enumerate(ts.build_units(self.segments)):
                if k == len(self.units): self.units.append(u)
                elif self.units[k]["ko"] != u["ko"]: self.units[k].update(u)
            final = last or (self.units and heard_to - self.units[-1]["end"] > 1)
            ready = [u["id"] for u in self.units[self.asked:len(self.units) if final else -1]]
            if ready and (last or heard_to - self.units[self.asked]["start"] >= ASK_SEC):
                self.asked += len(ready)
                size = ASK_LAST if last else len(ready)
                for k in range(0, len(ready), size): self.start(self.translate, set(ready[k:k + size]))
            self.tell(heard_to=heard_to, all_units=last)

    def translate(self, ids):
        """문장들을 번역하고, 숫자나 기호가 있는 문장은 읽을 문장으로 바꾼다. 그동안 보인 페이지의 영어 문장을 함께 보낸다."""
        mine = [u for u in self.units if u["id"] in ids]
        a, b = mine[0]["start"], mine[-1]["end"]
        self.wait(lambda: self.scanned or (self.timeline and self.timeline[-1][1] >= b))
        self.wait(lambda: all(no in self.worded for s, e, no in self.timeline if s < b and e > a and no in self.pages))
        with self.files: slides = ts.load_slides("screen_spec.json")
        system = ts.build_system(slides, "terms_ko.txt")
        self.insist("자막 번역", lambda: ts.translate_all(list(self.units), self.translator, system, self.timeline, lambda: None, ids=ids, tell=self.log))
        self.got.update(ids); self.mark("번역"); self.tell()
        todo = [u for u in mine if u.get("en") and speech_text.NEEDS_REWRITE.search(u["en"])]
        if todo: self.insist("읽을 문장", lambda: speech_text.rewrite(todo, self.translator, self.say, lambda: None))
        self.spoken.update(ids); self.mark("읽을 문장"); self.tell()

    def speak(self):
        """읽을 문장이 정해지는 대로 음성을 만들어 차례로 놓는다. 놓는 규칙은 dub.py의 schedule 그대로다."""
        said, rows, n, last = [], [], 0, False        # 읽을 문장, 놓은 기록, 여기까지 받은 문장 수, 문장을 다 받았는지
        sound = SoundTrack(WORK / "sound_24k.pcm")
        places = dub.schedule(said, lambda text, speed, _: len(self.voice.say(text, speed)) / dub.SR, 0.0, 0.0)
        while not last:
            self.wait(lambda: self.units[n]["id"] in self.spoken if n < len(self.units) else self.all_units)
            while n < len(self.units) and self.units[n]["id"] in self.spoken:
                u, n = self.units[n], n + 1
                if u.get("en"): said.append(dict(u, text=dub.aloud(self.say.get(str(u["id"]), {}).get("say") or u["en"])))
            last = self.all_units and n == len(self.units)
            if last: said.append({"id": None, "start": self.length, "text": ""})      # 마지막 문장은 강의가 끝나기 전까지 읽는다
            if len(said) < 2: continue
            # 문장을 얼마나 빨리 읽을지는 다음 문장의 시각을 알아야 정해지므로, 지금 있는 마지막 문장은 남겨 둔다
            dub.prepare(said[:-1], self.voice, 0.0, said[-1]["start"], dub.WORKERS if self.ended else SPEAK_AT_ONCE, tell=self.log)
            while len(rows) < len(said) - 1:
                row = next(places); rows.append(row)
                if row["state"] != "skip":
                    sound.place(row["at"], dub.level(self.voice.say(row["text"], row["speed"])))
                    sound.write_until(min(row["at"] + row["sec"], self.length or self.heard() / RATE - 1))   # 깔아 둘 소리가 들어온 데까지만
                    row["sec"] = round(row["sec"], 2)
                row["at"] = round(row["at"], 2)
            self.tell(voiced_to=rows[-1]["at"])
        sound.close(self.length)
        self.mark("음성")
        with open("dub/report.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["id", "start", "at", "lag", "speed", "sec", "chars", "state", "text"])
            w.writeheader(); w.writerows(rows)

    # ----- 수업이 끝난 뒤 -----

    def join(self, parts, sounds):
        """영상 조각을 이어 붙여 소리와 합친다. 화면은 다시 만들지 않고 그대로 옮긴다. sounds: [(소리 파일, 결과), ...]"""
        names = WORK / f"{Path(parts[0]).parent.name}.txt"
        names.write_text("".join(f"file '{Path(p).relative_to(WORK).as_posix()}'\n" for p in parts), encoding="utf-8")
        jobs = [(ffmpeg("-f", "concat", "-safe", 0, "-i", names, "-i", sound, "-map", "0:v", "-map", "1:a", "-c", "copy", out), out) for sound, out in sounds]
        for proc, out in jobs: finish(proc, out)

    def after_class(self):
        """완성 영상이 나온 뒤에 하는 정리: run_all.py가 만드는 다른 결과들도 같은 이름으로 남긴다."""
        video = self.args.video
        self.join([p for p, _, _ in self.parts], [(WORK / "sound.mka", "out/out_en_ink.mp4")])
        finish(ffmpeg("-i", self.recording, "-map", "0:v:0", "-map", "0:a:0", "-c", "copy", video), video)
        build_timeline.save_table(build_timeline.merge_rows(self.rows), self.numbers, self.slide_colors, self.crops, "timeline.csv", "work/check")
        write = lambda path, data: Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        write("subs/ko.json", {"video": video, "model": self.args.model, "terms": "terms_ko.txt" if self.hotwords else None,
                               "start": 0, "end": round(self.length, 2), "segments": self.segments})
        transcribe.write_srt(transcribe.make_cues(self.segments), "subs/ko.srt")
        write("subs/en.json", {"source": "subs/ko.json", "model": self.args.translator, "effort": None, "units": self.units,
                               "usage": {"input_tokens": self.translator.input_tokens, "output_tokens": self.translator.output_tokens, "seconds": 0.0}})
        ts.write_srt(ts.make_cues(self.units), "subs/en.srt")
        write("dub/say.json", {k: self.say[k] for k in sorted(self.say, key=int)})
        run_all.remember_place(Path("."), "ink_subs", self.place)
        spec = run_all.load_json(Path("screen_spec.json")) or {}
        logs = {f"page_{no:02d}": run_all.load_json(Path(f"work/spec/page_{no:02d}.json")) or {"error": ""} for no in sorted(self.pages)}
        Path("work/spec").mkdir(parents=True, exist_ok=True)
        write("work/spec/skipped.json", [name for name, log in logs.items() if name not in spec and "error" not in log])   # 영어로 바꿀 문단이 없던 페이지
        self.wait(lambda: self.saved)
        self.run_script(WORK / "after.log", "ink_events.py", "--table-only")
        if Path("align_spec.json").exists(): self.run_script(WORK / "after.log", "screen/align_phrases.py")   # 획마다 어느 구를 가리키는지까지 적는다
        # 파일 시각을 run_all.py의 단계 순서로 맞춘다. 나중에 run_all.py로 이어서 할 때 "입력이 더 새것"으로 보이지 않게 하려는 것이다
        t = time.time() - 60
        os.utime(video, (t, t))
        for k, step in enumerate(run_all.steps_for(video, bool(self.hotwords)), 1):
            for made in [] if step.get("keep") else map(Path, step["makes"]):
                for p in made.iterdir() if made.is_dir() else [made]:
                    if p.is_file(): os.utime(p, (t + k, t + k))
        if not self.args.keep:
            for d in ("pieces", "ink", "subs"): shutil.rmtree(WORK / d, ignore_errors=True)
            for name in ("sound_16k.pcm", "sound_24k.pcm", "sound.mka"): (WORK / name).unlink(missing_ok=True)

    def progress(self):
        """지금 어디까지 만들었는지 한 줄로 알리고, 표(progress.csv)에도 남긴다."""
        waiting = [no for no, ready in list(self.pages.items()) if not ready]
        with self.news: translated = next((u["start"] for u in self.units if u["id"] not in self.got), self.heard_to)
        at = self.drawn_to, self.heard_to, translated, self.voiced_to
        self.say_line("필기 {}, 받아쓰기 {}, 번역 {}, 음성 {}까지".format(*map(clock, at)) + (f" | 준비 중인 페이지 {waiting}" if waiting else ""))
        with open(WORK / "progress.csv", "a") as f:
            f.write(",".join([time.strftime("%H:%M:%S"), *(f"{v:.1f}" for v in (self.heard() / RATE, *at)), str(len(waiting))]) + "\n")

    def later(self):
        """도중에 멈췄을 때, 녹화한 것으로 나중에 만드는 방법. (만들다 만 것과 섞이지 않게 새 폴더에서 한다)"""
        return ("녹화 파일은 그대로 있습니다. 녹화가 끝난 뒤, 새 차시 폴더에 slides_ko.pptx를 넣고 거기서 이렇게 만들 수 있습니다:\n"
                f"  ffmpeg -i \"{self.recording.resolve() if self.recording else '녹화 파일'}\" -c copy lecture01.mp4\n  python ..\\..\\scripts\\run_all.py")

    def run(self):
        works = [self.start(w) for w in (self.follow, self.scan, self.send, self.receive, self.listen, self.speak, self.burn)]
        told = 0.0
        while not self.error and any(t.is_alive() for t in works if t.name in ("speak", "burn")):
            if self.heard() and time.time() - told > 60:
                self.progress(); told = time.time()
            time.sleep(0.1)
        if self.error:
            raise SystemExit(f"\n멈췄습니다: {self.error}\n{self.later()}")
        self.join(self.burned, [("dub/en.m4a", "out/out_en_ink_dub.mp4"), ("dub/en_bg.m4a", "out/out_en_ink_dub_bg.mp4"), (WORK / "sound.mka", "out/out_en_ink_subs.mp4")])
        self.mark("소리와 합치기")
        end = self.marks.pop("녹화가 끝남")
        lines = [f"강의 길이 {clock(self.length)}. 녹화가 끝나고 {time.time() - end:.0f}초 만에 완성 영상이 나왔습니다.", "", "녹화가 끝난 뒤 몇 초에 끝났는지:"]
        lines += [f"  {at - end:5.1f}초  {what}" for what, at in sorted(self.marks.items(), key=lambda q: q[1])]
        (WORK / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n" + "\n".join(lines) + "\n\n결과:\n  out/out_en_ink_dub.mp4\n  out/out_en_ink_dub_bg.mp4\n  out/out_en_ink_subs.mp4\n\n중간 결과를 정리하는 중입니다.", flush=True)
        self.after_class()
        print(f"정리까지 끝났습니다. (자막 번역과 읽을 문장: 입력 {self.translator.input_tokens:,} 토큰, 출력 {self.translator.output_tokens:,} 토큰)", flush=True)


def main():
    ap = argparse.ArgumentParser(description="녹화되고 있는 강의를 따라가며 완성 영상을 미리 만든다.")
    ap.add_argument("recording", help="녹화하고 있는 파일 (mkv), 또는 녹화 파일이 생길 폴더")
    ap.add_argument("--video", default="lecture01.mp4", help="녹화가 끝난 뒤 차시 폴더에 둘 이름 (기본 lecture01.mp4)")
    ap.add_argument("--model", default="large-v3-turbo", help="음성 인식 모델")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"], help="음성 인식을 할 곳 (기본: 그래픽카드를 쓸 수 있으면 그래픽카드)")
    ap.add_argument("--translator", default="claude-opus-5-5", help="번역 모델")
    ap.add_argument("--voice", default="am_michael", help="영어 음성의 목소리")
    ap.add_argument("--keep", action="store_true", help="수업 중에 쓴 조각들을 지우지 않는다")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr): stream.reconfigure(errors="replace")
    if os.name == "nt":   # 녹화 프로그램보다 우선순위를 낮춰, 바쁠 때도 녹화가 끊기지 않게 한다 (여기서 띄우는 프로그램들도 따라간다)
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), subprocess.BELOW_NORMAL_PRIORITY_CLASS)

    lesson = Lesson(args)
    lesson.before_class()
    print(f"\n준비됐습니다 ({time.time() - lesson.began:.0f}초). 녹화를 시작하세요: {args.recording}", flush=True)
    try:
        lesson.run()
    except KeyboardInterrupt:
        raise SystemExit(f"\n멈췄습니다. {lesson.later()}")
    finally:
        lesson.drawer.terminate()


if __name__ == "__main__":
    main()
