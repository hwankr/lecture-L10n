"""
작업 목록: 차시 폴더들의 상태를 읽고, 전체 실행을 한 번에 하나씩 차례로 돌린다. (app.py가 쓴다)

차시 하나 = 차시들을 두는 폴더(기본 lessons) 아래의 폴더 하나. run_all.py가 쓰는 차시 폴더 그대로다.
상태는 모두 파일에서 읽는다. 웹 서버가 기억하는 것은 대기 줄뿐이고, 그것도 차시 폴더에 표시를 남겨 서버를 다시 켜면 되살린다.

    <차시>/work/run_all/status.json   run_all.py가 적는 단계별 상태
    <차시>/work/run_all/NN_이름.log    단계별 출력
    <차시>/work/web/job.json          감독 프로세스(runner.py)가 적는 실행 상태
    <차시>/work/web/run.log           run_all.py가 화면에 찍는 내용 전체
    <차시>/work/web/queued            대기 줄에 있다는 표시 (넣은 시각)
    <차시>/work/web/stop              멈추라는 표시
    <차시>/work/web/link.json         유튜브 링크로 받는 차시: 링크, 제목, 받은 결과
    <차시>/work/web/fixes.json        "확인할 곳"에서 고쳤지만 아직 영상에 넣지 않은 것 (다시 만들기를 누르면 차시 폴더의 fixes.json으로 옮긴다)

실행 중이 아닐 때 단계가 어디까지 됐는지는 run_all.py --list와 같은 방법으로 판단한다 (run_all.py의 함수를 그대로 부른다).
그래서 웹을 거치지 않고 명령줄에서 돌린 차시도 같은 상태로 보인다.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from datetime import datetime
from pathlib import Path

import youtube

HERE = Path(__file__).resolve().parent
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)}   # 윈도우에서 폴더 이름으로 못 쓰는 것
STALE = 10.0      # 감독 프로세스의 살아 있음 표시(beat)가 이보다 오래되면 죽은 것으로 본다 (초)
PLAN_TTL = 2.0    # 단계 판단을 다시 하지 않고 쓰는 시간 (초)
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
PPTX = "slides_ko.pptx"
TERMS = "terms_ko.txt"

OUTPUT_LABELS = {
    "slides_en.pptx": ("영문 강의자료", "PPTX"),
    "slides_ko_video.pptx": ("한국어 강의자료", "PPTX"),
    "out/out_en_ink_dub.mp4": ("영어 음성", ""),
    "out/out_en_ink_dub_bg.mp4": ("영어 음성 + 원래 소리", ""),
    "out/out_en_ink_subs.mp4": ("자막만", ""),
}


# 단계마다 화면에서 펼쳐 볼 수 있는 결과: (차시 폴더 안의 경로나 무늬, 이름, 그림을 읽는 데 꼭 필요한 설명). 없는 파일은 화면에 나오지 않는다.
STEP_RESULTS = {
    "view": [("work/view/check.jpg", "찾은 영역과 펜 색", "초록: 슬라이드 · 왼쪽 위 네모: 펜 색"),
             ("work/view/frame.jpg", "확인한 화면", "")],
    "deck": [("slides_en.pptx", "영문 강의자료", ""),
             ("slides_ko_video.pptx", "한국어 강의자료", "")],
    "pptx": [("slides_en.pptx", "영문 강의자료", ""),
             ("work/pptx/translate.csv", "문단별 번역", ""),
             ("work/pptx/fix.csv", "레이아웃 보정 기록", "")],
    "slides": [("ko/*", "한국어 슬라이드", "")],
    "timeline": [("timeline.csv", "페이지 시간표", ""),
                 ("work/check/*.jpg", "구간별 확인 그림", "")],
    "pages": [("pages/*.png", "페이지별 화면", "")],
    "lines": [("work/lines/*.json", "글자 줄 위치", "")],
    "spec": [("work/spec/*_en.png", "써넣어 본 화면", ""),
             ("work/spec/*_lines.png", "줄 번호를 표시한 화면", ""),
             ("screen_spec.json", "화면 번역 사양", "")],
    "render": [("prepared_en/*.png", "영문 화면", ""),
               ("pages_ko/*.png", "한국어 화면", "")],
    "transcribe": [("subs/ko.srt", "한국어 전사", "")],
    "translate": [("subs/en.srt", "영어 자막", "")],
    "say": [("dub/say.json", "읽을 문장", "")],
    "dub": [("dub/en.wav", "영어 음성", ""),
            ("dub/report.csv", "음성 배치 기록", "")],
    "ink": [("ink/check/*.jpg", "필기 확인 그림", ""),
            ("ink/summary.txt", "요약", "")],
    "ink_table": [("ink/events.csv", "획 목록", "")],
    "pairs": [("align_spec.json", "짝 목록", ""),
              ("work/pairs/*_lines.png", "줄 그림", "")],
    "align": [("align/check/*.jpg", "대응 확인 그림", "같은 번호와 색이 한 짝"),
              ("align/page_??.csv", "대응표", "")],
    "move": [("out/out_en_ink.mp4", "필기를 옮긴 영상", ""),
             ("out/move_ink_report.csv", "옮긴 필기 목록", ""),
             ("fixes.json", "고친 것", "")],
    "ink_subs": [("out/out_en_ink_subs.mp4", *OUTPUT_LABELS["out/out_en_ink_subs.mp4"])],
    "merge": [("out/out_en_ink_dub.mp4", *OUTPUT_LABELS["out/out_en_ink_dub.mp4"]),
              ("out/out_en_ink_dub_bg.mp4", *OUTPUT_LABELS["out/out_en_ink_dub_bg.mp4"])],
}
KINDS = {".mp4": "video", ".wav": "audio", ".png": "image", ".jpg": "image", ".jpeg": "image",
         ".csv": "table", ".srt": "text", ".txt": "text", ".json": "text"}   # 그 밖의 것은 내려받기만 한다


def step_groups(lesson, step):
    """한 단계가 남긴 결과 파일을 STEP_RESULTS의 묶음대로 모은다. 파일이 없는 묶음은 뺀다."""
    groups = []
    for pattern, label, note in STEP_RESULTS.get(step, []):
        found = sorted(p for p in lesson.glob(pattern) if has_file(p) and not p.name.startswith("."))
        if found:
            groups.append({"label": label, "note": note, "kind": KINDS.get(found[0].suffix.lower(), "file"),
                           "files": [{"file": p.relative_to(lesson).as_posix(), "size": p.stat().st_size} for p in found]})
    return groups


DRAFT = "work/web/fixes.json"        # 확인할 곳에서 고쳤지만 아직 영상에 넣지 않은 것


class Refused(Exception):
    """받아들일 수 없는 요청. code는 HTTP 상태 코드, extra는 응답에 함께 넣을 것."""

    def __init__(self, message, code=409, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra


def now():
    return datetime.now().isoformat(timespec="seconds")


def seconds_between(start, end=None):
    """ISO 시각 문자열 사이의 초. end를 빼면 지금까지."""
    try:
        a = datetime.fromisoformat(start)
        b = datetime.fromisoformat(end) if end else datetime.now()
    except (TypeError, ValueError):
        return None
    return max(0.0, round((b - a).total_seconds(), 1))


def read_bytes(path, last=None):
    """파일을 읽는다 (last를 주면 끝의 그만큼만)."""
    with open(path, "rb") as f:
        if last:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - last))
        return f.read()


def read_json(path):
    """상태 파일(status.json, job.json)을 읽는다. 없으면 None.
    윈도우에서는 읽으려고 열어 둔 순간에 쓰는 쪽이 파일을 바꿔 넣지(os.replace) 못하고, 바꿔 넣는 순간에는 읽지 못한다.
    그래서 쓰는 쪽(run_all.py의 Status.save, runner.py의 write_json)도, 읽는 이쪽도 잠깐 뒤에 다시 한다."""
    for _ in range(5):
        try:
            return json.loads(read_bytes(path).decode("utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            time.sleep(0.03)
    return None


def tail(path, lines):
    """로그 파일의 끝 몇 줄."""
    try:
        text = read_bytes(path, last=64_000).decode("utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def has_file(path):
    return path.is_file() and path.stat().st_size > 0


def check_upload(kind, path):
    """올린 파일이 맞는 종류인지 본다. 아니면 이유를 돌려준다. 용어 힌트는 UTF-8로 고쳐 쓴다."""
    if kind == "video":
        with open(path, "rb") as f:
            if f.read(12)[4:8] != b"ftyp":
                return "MP4 영상이 아닙니다."
    elif kind == "slides":
        try:
            with zipfile.ZipFile(path) as z:
                if "ppt/presentation.xml" not in z.namelist():
                    return "PowerPoint(.pptx) 파일이 아닙니다."
        except zipfile.BadZipFile:
            return "PowerPoint(.pptx) 파일이 아닙니다."
    elif kind == "terms":
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "cp949"):   # 메모장에서 ANSI로 저장한 파일도 받는다
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            return "용어 힌트를 읽지 못했습니다 (UTF-8만 가능)."
        path.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
    return ""


class Jobs:
    def __init__(self, lessons, scripts, video="lecture01.mp4"):
        self.lessons = Path(lessons).resolve()
        self.scripts = Path(scripts).resolve()
        self.video = video
        self.lessons.mkdir(parents=True, exist_ok=True)
        sys.path.insert(0, str(self.scripts))
        import run_all   # 단계 목록과, 어디까지 됐는지의 판단을 run_all.py의 것 그대로 쓴다
        self.run_all = run_all
        self.inputs = [
            dict(kind="video", file=video, label="강의 영상", accept=".mp4", required=True),
            dict(kind="slides", file=PPTX, label="한국어 강의자료", accept=".pptx", required=False),   # 없으면 영상 화면에서 만든다
            dict(kind="terms", file=TERMS, label="용어 힌트", accept=".txt", required=False),
        ]
        self.lock = threading.RLock()        # 대기 줄과 지금 띄운 감독 프로세스
        self.plan_lock = threading.Lock()
        self.plans = {}                      # 차시 이름 → (판단한 시각, 결과)
        self.lengths = {}                    # 영상 파일 → 길이(초)
        self.queue = []
        self.proc, self.proc_name = None, None
        self.fetches = {}                    # 유튜브에서 영상을 받고 있는 차시 → 진행 (받는 일은 이 서버 안에서 한다)
        self.fetch_turn = threading.Lock()   # 한 번에 하나씩 받는다
        self.checks = {}                     # 차시 이름 → (파일의 표시, 확인할 곳, 불확실한 자막)
        self.fix_lock = threading.RLock()    # 고친 것을 읽고 적는 동안
        self.drawing = threading.Semaphore(2)     # 확인할 곳의 그림은 한꺼번에 둘까지 만든다

    # ---------- 차시 폴더 ----------

    def names(self):
        return sorted(p.name for p in self.lessons.iterdir() if p.is_dir() and NAME_RE.fullmatch(p.name))

    def dir(self, name):
        if not NAME_RE.fullmatch(name) or not (self.lessons / name).is_dir():
            raise Refused(f"없는 차시입니다: {name}", 404)
        return self.lessons / name

    def create(self, name):
        if not NAME_RE.fullmatch(name or "") or name.lower() in RESERVED:
            raise Refused("차시 이름은 영문, 숫자, -, _ 로 40자까지입니다.", 400)
        try:
            (self.lessons / name).mkdir()
        except FileExistsError:
            raise Refused(f"이미 있는 차시 이름입니다: {name}") from None

    def save_input(self, name, kind, stream):
        """올린 파일을 차시 폴더에 정해진 이름으로 저장한다. 다 받고 확인한 뒤에야 제 이름이 된다."""
        lesson = self.dir(name)
        spec = next((s for s in self.inputs if s["kind"] == kind), None)
        if spec is None:
            raise Refused(f"없는 입력 종류입니다: {kind}", 404)
        dest = lesson / spec["file"]

        def check():
            if self.run_state(name)[0] or name in self.queue:
                raise Refused("실행 중이거나 대기 중인 차시의 입력은 바꿀 수 없습니다.")
            if name in self.fetches:
                raise Refused("유튜브에서 영상을 받는 중에는 입력을 올릴 수 없습니다.")
            if kind == "slides" and self.run_all.from_video(lesson) and self.run_all.exists(lesson, "timeline.csv"):
                raise Refused("강의자료 없이 만들기 시작한 차시입니다. 새 차시를 만들어 주세요.")
            if dest.exists():
                raise Refused(f"{spec['label']}은(는) 이미 있습니다.")
        check()
        part = dest.with_name(dest.name + ".part")
        size = 0
        try:
            with open(part, "wb") as f:
                while chunk := stream.read(1 << 20):
                    f.write(chunk)
                    size += len(chunk)
            why = "빈 파일입니다." if size == 0 else check_upload(kind, part)
            if why:
                raise Refused(why, 400)
            with self.lock:                # 올리는 사이에 실행이 시작됐을 수 있다
                check()
                os.replace(part, dest)
        finally:
            part.unlink(missing_ok=True)   # 올리다 끊겼거나 맞지 않는 파일
        self.plans.pop(name, None)
        return dest.stat().st_size

    # ---------- 유튜브 링크 ----------

    def check_link(self, url):
        """받을 수 있는 링크인지 본다. 맞으면 영상 번호를 돌려준다."""
        vid = youtube.video_id(url)
        if not vid:
            raise Refused("유튜브 영상 링크가 아닙니다.", 400)
        why = youtube.problem()
        if why:
            raise Refused(why)
        return vid

    def fetch(self, name, url, autorun):
        """유튜브 영상을 받기 시작한다. 다 받으면 올린 것과 같은 이름으로 두고, autorun이면 바로 실행한다."""
        lesson = self.dir(name)
        vid = self.check_link(url)
        with self.lock:
            if name in self.fetches:
                raise Refused("이미 영상을 받고 있습니다.")
            if (lesson / self.video).exists():
                raise Refused("강의 영상은 이미 있습니다.")
            if self.run_state(name)[0] or name in self.queue:
                raise Refused("실행 중이거나 대기 중인 차시의 입력은 바꿀 수 없습니다.")
            link = {"url": youtube.page(vid), "run": bool(autorun), "state": "fetching",
                    "title": None, "channel": None, "length": None, "error": None}
            self.save_link(lesson, link)
            self.fetches[name] = {"link": link, "waiting": True, "got": 0, "total": None, "stop": threading.Event()}
        threading.Thread(target=self._fetch, args=(name, vid), daemon=True).start()

    def _fetch(self, name, vid):
        lesson, mine = self.lessons / name, self.fetches[name]
        link, stop, folder = mine["link"], mine["stop"], lesson / "work" / "web" / "fetch"

        def report(got=None, total=None, **about):
            if got is not None:
                mine["got"] = got
            if total is not None:
                mine["total"] = total
            if about:
                link.update(about)
                self.save_link(lesson, link)

        try:
            while not self.fetch_turn.acquire(timeout=0.5):
                if stop.is_set():
                    raise youtube.Stopped
            try:
                mine["waiting"] = False
                path = youtube.download(vid, folder, report, stop.is_set)
            finally:
                self.fetch_turn.release()
            why = check_upload("video", path)
            if why:
                raise youtube.Failed(why)
            with self.lock:
                if stop.is_set():
                    raise youtube.Stopped
                os.replace(path, lesson / self.video)
            link.update(state="done", error=None)
        except youtube.Stopped:
            link.update(state="stopped", error="영상 받기를 그만뒀습니다.")
        except youtube.Failed as e:
            link.update(state="failed", error=str(e))
        except Exception as e:   # noqa: BLE001  (까닭을 화면에 보여 준다)
            traceback.print_exc()
            link.update(state="failed", error=f"영상을 받지 못했습니다: {e}")
        try:
            if link["state"] != "failed":   # 실패했을 때는 다시 받을 때 이어서 받게 남겨 둔다
                shutil.rmtree(folder, ignore_errors=True)
            self.save_link(lesson, link)
        except OSError:
            traceback.print_exc()
        with self.lock:
            self.fetches.pop(name, None)
            self.plans.pop(name, None)
        if link["state"] == "done" and link["run"]:
            try:
                self.enqueue(name)
            except Refused:
                pass   # 시작하지 못한 이유는 차시 화면에 나온다

    @staticmethod
    def save_link(lesson, link):
        web = lesson / "work" / "web"
        web.mkdir(parents=True, exist_ok=True)
        tmp = web / "link.json.tmp"
        tmp.write_text(json.dumps(link, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for again in range(5):   # 읽는 순간과 겹치면 바꿔 넣지 못한다 (read_json 참고)
            try:
                return os.replace(tmp, web / "link.json")
            except PermissionError:
                if again == 4:
                    raise
                time.sleep(0.03)

    def link(self, name, lesson):
        """유튜브 링크로 받는 차시면 그 상태, 아니면 None."""
        going = self.fetches.get(name)
        data = dict(going["link"]) if going else read_json(lesson / "work" / "web" / "link.json")
        if not data:
            return None
        if not going and data.get("state") == "fetching":
            data.update(state="failed", error="영상을 받다가 멈췄습니다.")
        data.update(waiting=bool(going and going["waiting"]), got=going["got"] if going else None, total=going["total"] if going else None)
        return data

    def missing_inputs(self, lesson):
        """실행하려면 더 올려야 하는 입력의 이름. 강의자료가 없으면 영상 화면에서 만들므로 영상만 있으면 된다."""
        return [] if self.run_all.exists(lesson, self.video) else ["강의 영상"]

    def steps(self, lesson):
        """이 차시의 단계 목록. 강의자료가 있는지에 따라 다르다."""
        return self.run_all.steps_for(self.video, (lesson / TERMS).is_file(), video_only=self.run_all.from_video(lesson))

    # ---------- 화면 영역과 펜 색 (view.json) ----------

    def length(self, lesson):
        """강의 영상의 길이(초). 알 수 없으면 None."""
        p = lesson / self.video
        if not has_file(p):
            return None
        key = (str(p), p.stat().st_size)
        if key not in self.lengths:
            try:
                got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                     capture_output=True, text=True, timeout=20, **NO_WINDOW)
                self.lengths[key] = float(got.stdout.strip())
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.lengths[key] = None
        return self.lengths[key]

    def frame(self, name, t, made=False):
        """영상의 한 장면 (JPEG). 영역과 펜 색, 자막 위치를 고칠 때 보여 준다. made: 강의 영상 대신 자막을 입히기 전의 영문 화면 영상에서"""
        lesson = self.dir(name)
        video = lesson / ("out/out_en_ink.mp4" if made else self.video)
        try:
            got = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(video), "-frames:v", "1",
                                  "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", "-"], capture_output=True, timeout=30, **NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            got = None
        if not got or not got.stdout:
            raise Refused("영상에서 이 시각의 장면을 읽지 못했습니다.", 404)
        return got.stdout

    def view_json(self, lesson):
        """view.json의 내용. 손으로 쓴 파일에 빠진 항목은 단계들(view.load)과 똑같이 채운다. 없거나 잘못된 파일이면 None."""
        path, view = lesson / "view.json", self.view_module()
        if not path.is_file() or view.problem(path):
            return None
        return {**view.DEFAULT, **json.loads(read_bytes(path).decode("utf-8-sig"))}

    def view_module(self):
        """scripts/view.py. 불러올 때 지금 폴더의 view.json을 읽는 모듈이라 쓸 때 불러온다."""
        import view
        return view

    def screen(self, lesson, steps):
        """화면 영역과 펜 색. view 단계가 아직 끝나지 않았거나, 이 단계가 생기기 전에 만든 차시면 None."""
        data = self.view_json(lesson)
        if data is None or next((s["state"] for s in steps if s["name"] == "view"), "") != "done":
            return None
        image = lesson / "work" / "view" / "frame.jpg"
        return {"frame": data["frame"], "slide": data["slide"], "cover": data.get("cover", []), "pens": data.get("pens", []),
                "checked": bool(data.get("checked")), "length": self.length(lesson), "mark": image.stat().st_mtime_ns if has_file(image) else None}

    def save_screen(self, name, new):
        """사람이 확인하거나 고친 영역과 펜 색을 적는다. 값이 바뀌었으면 다음 실행에서 그 값을 쓰는 단계들을 다시 한다."""
        lesson = self.dir(name)
        if self.run_state(name)[0] or name in self.queue:
            raise Refused("실행 중이거나 대기 중에는 고칠 수 없습니다.")
        data = self.view_json(lesson)
        if data is None:
            raise Refused("아직 영역을 찾지 않았거나 view.json을 읽을 수 없습니다.")
        W, H = data["frame"]

        def rect(r, least):
            x, y, w, h = (int(round(float(v))) for v in r)
            x, y = min(max(0, x), W), min(max(0, y), H)
            w, h = min(w, W - x), min(h, H - y)
            if w < least or h < least:
                raise ValueError
            return [x, y, w, h]

        try:
            slide = rect(new["slide"], 100)
            cover = [rect(r, 8) for r in new.get("cover", [])][:8]
            colors = [[min(255, max(0, int(v))) for v in p["color"]] for p in new.get("pens", [])][:6]
            if any(len(c) != 3 for c in colors):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise Refused("영역이나 펜 색의 값이 맞지 않습니다.", 400) from None
        named = {tuple(p["color"]): p.get("name") for p in data.get("pens", [])}
        if any(tuple(c) not in named for c in colors):
            view = self.view_module()
            named.update({tuple(c): view.color_name(c) for c in colors if tuple(c) not in named})
        self.run_all.remember_view(lesson, [st["name"] for st in self.steps(lesson) if st.get("view") and all(self.run_all.exists(lesson, m) for m in st["makes"])],
                                   missing_only=True)
        data.update(slide=slide, cover=cover, pens=[{"name": named[tuple(c)], "color": c} for c in colors], checked=True)
        tmp = lesson / "view.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, lesson / "view.json")
        self.plans.pop(name, None)

    # ---------- 자막 위치 (captions.json) ----------

    def captions(self, lesson, steps, active):
        """자막 위치와, 화면에서 미리 보는 데 필요한 것. 강의 영상이 없는 차시(결과만 옮겨 온 것 등)면 None."""
        if not has_file(lesson / self.video):
            return None
        burn, state = self.run_all.burn_subs, {s["name"]: s["state"] for s in steps}
        spot = burn.DEFAULT if burn.problem(lesson / burn.FILE) else burn.load(lesson)   # 파일이 없거나 틀렸으면 화면 아래
        try:
            made = int((lesson / "out/out_en_ink.mp4").stat().st_mtime) if state.get("move") == "done" else 0
        except OSError:
            made = 0
        return dict(spot, editable=not active or state.get("ink_subs") == "pending",      # 도는 중에도 자막을 입히기 전이면 바꿀 수 있다
                    made=made, length=self.length(lesson),
                    size=burn.SIZE, usual=burn.MARGIN, gap=burn.BAND_GAP, most=burn.MOST)

    def save_captions(self, name, new):
        """자막 위치를 적는다. 바뀌었으면 다음 실행에서 자막 입히기부터 다시 한다. 돌려주는 값: 바뀌었는지"""
        lesson, burn = self.dir(name), self.run_all.burn_subs
        now_ = self.view(name)["captions"]
        if now_ is None:
            raise Refused("강의 영상이 없습니다.")
        if not now_["editable"]:
            raise Refused("자막을 입히기 시작한 뒤에는 실행이 끝나야 바꿀 수 있습니다.")
        before, tmp = self.run_all.place_mark(lesson), lesson / (burn.FILE + ".tmp")
        try:
            tmp.write_text(json.dumps({"place": new.get("place"), "margin": new.get("margin")}) + "\n", encoding="utf-8")
            if burn.problem(tmp):
                raise Refused("자막 위치의 값이 맞지 않습니다.", 400)
            os.replace(tmp, lesson / burn.FILE)
        finally:
            tmp.unlink(missing_ok=True)
        self.plans.pop(name, None)
        return self.run_all.place_mark(lesson) != before

    # ---------- 확인할 곳 (out/ink_check.json, subs/en.json의 메모)과 고친 것 (fixes.json) ----------

    def made_fixes(self, lesson):
        """웹에서 고친 것 (없으면 fixes.json), 그것이 아직 영상에 넣지 않은 것인지, 읽을 수 없으면 그 까닭."""
        fixes = self.run_all.fixes
        with self.fix_lock:
            for path, waiting in ((lesson / DRAFT, True), (lesson / fixes.FILE, False)):
                if not path.is_file(): continue
                why = fixes.problem(path)
                return ({"ink": [], "subs": []}, waiting, f"{path.name}을 읽을 수 없습니다: {why}") if why else (fixes.load(lesson, path.relative_to(lesson)), waiting, "")
        return {"ink": [], "subs": []}, False, ""

    def picture_mark(self, lesson, made):
        """확인할 곳의 그림이 달라졌는지 보는 표시. "그대로 맞음"과 자막은 그림을 바꾸지 않고, 필기를 다시 만들면 바뀐다."""
        return hashlib.sha1(f"{self.run_all.fixes.key(made, 'ink')} {(lesson / 'out' / 'ink_check.json').stat().st_mtime_ns}".encode()).hexdigest()[:12]

    def check(self, lesson, steps, active, full=False):
        """확인할 곳의 수와 고친 수. full이면 화면에서 고치는 데 필요한 것 전부. 볼 것이 없는 차시면 None."""
        state = {s["name"]: s["state"] for s in steps}
        if active or not has_file(lesson / self.video):
            return None
        fixes, path, subs, events = self.run_all.fixes, lesson / "out" / "ink_check.json", lesson / "subs" / "en.json", lesson / "ink" / "events.json"
        if not has_file(path):       # 목록이 생기기 전에 만든 차시
            return {"old": True} if not full and state.get("move") == "done" and has_file(events) else None
        key = (str(path), path.stat().st_mtime_ns, subs.stat().st_mtime_ns if subs.is_file() else 0)
        if self.checks.get(lesson.name, (None,))[0] != key:
            units = (read_json(subs) or {}).get("units", [])
            self.checks[lesson.name] = key, read_json(path), [{"id": u["id"], "start": u["start"], "end": u["end"], "ko": u["ko"], "en": u.get("en_ai") or u.get("en", ""), "note": u["note"]}
                                                              for u in units if u.get("note")]
        _, data, notes = self.checks[lesson.name]
        # 고친 것을 넣는 실행을 멈췄거나 실패했어도 목록은 그대로 보고 되돌릴 수 있다. 필기나 짝의 자리를 다시 만들었으면 낡은 목록이라 보이지 않는다
        if not data or state.get("move") != "done" and (any(state.get(s) != "done" for s in ("ink", "align")) or data.get("source") != fixes.source(lesson)):
            return None
        made, waiting, bad = self.made_fixes(lesson)
        fixed = fixes.of_strokes(made["ink"], [dict(m, bbox=m["box"]) for m in data["marks"]])
        said = {(f["id"], f["ko"]): f for f in made["subs"]}
        seen = [any(i in fixed for i in p["marks"]) for p in data["places"]]
        heard = [said.get((u["id"], u["ko"])) for u in notes]
        changed = sum(f["do"] != "ok" for f in made["ink"] + made["subs"])
        out = {"old": False, "places": len(seen), "left": len(seen) - sum(seen), "notes": len(notes), "notes_left": sum(f is None for f in heard), "changed": changed,
               "waiting": waiting, "bad": bad}      # waiting: 고쳤지만 아직 영상에 넣지 않은 것이 있는지
        if full:
            out.update({k: data[k] for k in ("slide", "visits", "marks", "words")}, spots=[dict(p, seen=s) for p, s in zip(data["places"], seen)],
                       lines=[dict(u, fix=f and {"do": f["do"], "en": f.get("en", "")}) for u, f in zip(notes, heard)],
                       fixed={i: {"do": f["do"], "words": f.get("words", [])} for i, f in fixed.items()}, version=self.picture_mark(lesson, made))
        return out

    def check_list(self, name):
        lesson = self.dir(name)
        view = self.view(name)
        got = self.check(lesson, view["steps"], view["state"] in ("running", "queued"), full=True)
        if got is None:
            raise Refused("지금은 확인할 곳을 볼 수 없습니다.")
        return got

    def save_fix(self, name, new):
        """고친 것을 적는다. 영상에는 다시 만들기를 눌러야 들어간다.
        new: {"marks": [{"id": 획 번호, "do": move, keep, hide, ok 또는 null(되돌리기), "words": 고른 낱말의 번호들}]} 또는 {"line": 문장 번호, "do": text, ok 또는 null, "en": 문장}"""
        with self.fix_lock:
            now_, lesson, fixes = self.check_list(name), self.dir(name), self.run_all.fixes
            made, waiting, why = self.made_fixes(lesson)
            if why: raise Refused(why)
            final = self.final_fixes(lesson)
            base = (read_json(lesson / DRAFT) or {}).get("base", final) if waiting else final       # 웹에서 고치기 시작할 때의 fixes.json
            try:
                if "line" in new:
                    unit = next(u for u in now_["lines"] if u["id"] == new["line"])
                    made["subs"] = [f for f in made["subs"] if f["id"] != unit["id"]]
                    if new["do"]: made["subs"].append({"id": unit["id"], "ko": unit["ko"], "do": new["do"], **({"en": " ".join(new["en"].split())} if new["do"] == "text" else {})})
                else:
                    strokes = [dict(m, bbox=m["box"]) for m in now_["marks"]]
                    for one in new["marks"]:
                        mark = next(m for m in now_["marks"] if m["id"] == one["id"])
                        while old := fixes.of_strokes(made["ink"], strokes).get(mark["id"]):       # 손으로 적은 것까지 있으면 이 획에 여럿일 수 있다
                            made["ink"] = [f for f in made["ink"] if f is not old]
                        if not one["do"]: continue
                        entry = {"page": mark["page"], "t0": mark["t0"], "box": mark["box"], "do": one["do"]}
                        if one["do"] == "move":
                            row = now_["words"][str(mark["page"])]
                            picked = [row[i] for i in range(min(one["words"]), max(one["words"]) + 1) if i >= 0]
                            entry.update(to=fixes.rows_of([{"line": (w[1], w[2]), "box": w[3]} for w in picked]), words=[w[0] for w in picked])
                        made["ink"].append(entry)
            except (KeyError, IndexError, TypeError, ValueError, AttributeError, StopIteration):
                raise Refused("고친 값이 맞지 않습니다.", 400) from None
            if fixes.wrong(made):
                raise Refused("고친 값이 맞지 않습니다.", 400)
            both = fixes.merge(made, base, final)
            if all(fixes.key(both, part) == fixes.key(final, part) for part in ("ink", "subs")):     # 영상이 달라지지 않는 것(그대로 맞음)은 바로 적는다
                if both != final: self.write_fixes(lesson / fixes.FILE, both)
                (lesson / DRAFT).unlink(missing_ok=True)
            else:
                self.write_fixes(lesson / DRAFT, {**made, "base": base})
            return self.check_list(name)

    def final_fixes(self, lesson):
        """영상에 넣는 고친 것 (fixes.json)."""
        fixes = self.run_all.fixes
        why = fixes.problem(lesson / fixes.FILE) if (lesson / fixes.FILE).exists() else ""
        if why:
            raise Refused(f"{fixes.FILE}을 읽을 수 없습니다: {why}")
        return fixes.load(lesson)

    @staticmethod
    def write_fixes(path, made):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(made, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for left in (4, 3, 2, 1, 0):
            try:
                return os.replace(tmp, path)
            except PermissionError:      # 윈도우에서는 다른 프로세스가 읽고 있는 동안 바꿀 수 없다
                if not left: raise
                time.sleep(0.05)

    def apply_fixes(self, name):
        """고친 것을 넣어 영상을 다시 만든다. 목록이 없는 예전 차시면 필기부터 다시 만들어 목록까지 만든다."""
        lesson = self.dir(name)
        now_ = self.view(name)["check"]
        if now_ is None:
            raise Refused("지금은 다시 만들 수 없습니다.")
        if now_["old"]:
            self.run_all.ask_again(lesson, self.run_all.LIST_STEPS)
        else:
            with self.fix_lock:
                made, waiting, why = self.made_fixes(lesson)
                if why: raise Refused(why)
                if not waiting: raise Refused("새로 고친 것이 없습니다.")
                final = self.final_fixes(lesson)
                self.write_fixes(lesson / self.run_all.fixes.FILE, self.run_all.fixes.merge(made, (read_json(lesson / DRAFT) or {}).get("base", final), final))
                (lesson / DRAFT).unlink()
        self.plans.pop(name, None)
        if self.plan(name, lesson)[2]:       # 넣다가 멈춘 것을 되돌렸으면 다시 만들 것이 없다
            self.enqueue(name)

    def check_picture(self, name, page, t, mark):
        """한 순간의 원본(위)과 고친 대로 그린 결과(아래)를 붙인 그림 (JPEG)과, 그것이 화면이 달라고 한 상태(mark)의 그림인지."""
        lesson = self.dir(name)
        made = self.made_fixes(lesson)[0]
        fits = has_file(lesson / "out" / "ink_check.json") and self.picture_mark(lesson, made) == mark
        cmd = [sys.executable, str(self.run_all.SCRIPTS / "ink_check.py"), "--page", str(page), "--at", f"{t:.2f}", "--video", self.video, "--delay", self.run_all.DELAY, "--fixes", "-"]
        with self.drawing:
            try:
                got = subprocess.run(cmd, cwd=str(lesson), input=json.dumps(made).encode(), capture_output=True, timeout=60, **NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                got = None
        if not got or got.returncode or not got.stdout:
            raise Refused("이 순간의 그림을 만들지 못했습니다.", 500)
        return got.stdout, fits

    def sound(self, name, start, end):
        """강의의 한 부분의 원래 소리 (MP3). 받아쓴 것이 맞는지 들어 볼 때"""
        start = max(0.0, start)
        try:
            got = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.2f}", "-t", f"{min(60.0, max(0.5, end - start)):.2f}", "-i", str(self.dir(name) / self.video),
                                  "-vn", "-ac", "1", "-b:a", "96k", "-f", "mp3", "-"], capture_output=True, timeout=30, **NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            got = None
        if not got or not got.stdout:
            raise Refused("소리를 읽지 못했습니다.", 404)
        return got.stdout

    # ---------- 실행 ----------

    def run_state(self, name):
        """(실행 중인지, 지금 도는 실행의 job.json, 마지막으로 남은 job.json)"""
        job = read_json(self.lessons / name / "work" / "web" / "job.json")
        with self.lock:
            mine = self.proc is not None and self.proc_name == name and self.proc.poll() is None
            same = bool(mine and job and job.get("pid") == self.proc.pid)
        if job and job.get("state") == "running" and (same or time.time() - job.get("beat", 0) < STALE):
            return True, job, job
        if mine and not same:
            return True, None, job   # 감독 프로세스가 막 떠서 아직 job.json을 쓰지 않았다
        return False, None, job

    def enqueue(self, name):
        lesson = self.dir(name)
        with self.lock:
            if self.run_state(name)[0] or name in self.queue:
                raise Refused("이미 실행 중이거나 대기 중입니다.")
            self.plans.pop(name, None)
            missing = self.missing_inputs(lesson)
            if missing:
                raise Refused("먼저 올려 주세요: " + ", ".join(missing))
            _, problems, todo = self.plan(name, lesson)
            if not todo:
                raise Refused("이미 모두 끝났습니다.")
            if problems:
                raise Refused("고쳐야 할 것이 있습니다.", problems=problems)
            web = lesson / "work" / "web"
            web.mkdir(parents=True, exist_ok=True)
            (web / "queued").write_text(now(), encoding="utf-8")
            self.queue.append(name)

    def stop(self, name):
        lesson = self.dir(name)
        with self.lock:
            if name in self.fetches:
                self.fetches[name]["stop"].set()   # 받는 쪽이 보고 그만둔다
                return
            if name in self.queue:   # 아직 시작하지 않았으면 줄에서만 뺀다
                self.queue.remove(name)
                (lesson / "work" / "web" / "queued").unlink(missing_ok=True)
                return
        if not self.run_state(name)[0]:
            raise Refused("실행 중이 아닙니다.")
        (lesson / "work" / "web" / "stop").write_text(now(), encoding="utf-8")   # 감독 프로세스가 보고 끈다

    def start(self):
        """서버를 끄기 전에 대기 중이던 차시를 다시 줄에 세우고, 줄을 돌리기 시작한다."""
        marks = []
        for name in self.names():
            mark = self.lessons / name / "work" / "web" / "queued"
            if mark.is_file():
                marks.append((mark.read_text(encoding="utf-8").strip(), name))
        self.queue = [name for _, name in sorted(marks)]
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while True:
            time.sleep(0.5)
            try:
                self._start_next()
            except Exception:   # noqa: BLE001  (한 번 실패해도 줄은 계속 돌린다)
                traceback.print_exc()

    def _start_next(self):
        with self.lock:
            if self.proc is not None and self.proc.poll() is None:
                return
            self.proc = None
            if not self.queue:
                return
            if any(self.run_state(n)[0] for n in self.names()):
                return   # 서버를 다시 켜기 전에 시작된 실행이 아직 돌고 있다
            name = self.queue.pop(0)
            lesson = self.lessons / name
            web = lesson / "work" / "web"
            web.mkdir(parents=True, exist_ok=True)
            (web / "queued").unlink(missing_ok=True)
            (web / "stop").unlink(missing_ok=True)   # 지난 실행에서 남은 표시
            cmd = [sys.executable, str(HERE / "runner.py"), "--lesson", str(lesson),
                   "--scripts", str(self.scripts), "--video", self.video]
            if os.name == "nt":   # 웹 서버 창을 닫거나 Ctrl+C로 꺼도 실행은 계속되게, 창 없는 따로 된 프로세스로 띄운다
                detached = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
            else:
                detached = {"start_new_session": True}
            with open(web / "runner.log", "w", encoding="utf-8") as log:   # 감독 프로세스 자체가 못 뜬 경우를 보려고
                self.proc = subprocess.Popen(cmd, cwd=str(lesson), stdin=subprocess.DEVNULL,
                                             stdout=log, stderr=subprocess.STDOUT, **detached)
            self.proc_name = name

    # ---------- 상태 읽기 ----------

    def plan(self, name, lesson, compute=True):
        """단계마다 끝났는지, 이번에 돌 것인지를 run_all.py --list와 같은 방법으로 판단한다.
        (단계 행 목록, 시작하기 전에 고쳐야 할 것, 실행할 단계 이름)을 돌려준다.
        실행 중에는 새로 판단하지 않는다(compute=False). 그때는 run_all.py가 적는 status.json이 기준이고,
        단계가 쓰고 있는 결과 파일을 여기서 열어 보지 않는 편이 안전하다."""
        hit = self.plans.get(name)
        if hit and (not compute or time.time() - hit[0] < PLAN_TTL):
            return hit[1]
        ra = self.run_all

        def row(st, state, reason):
            return {"name": st["name"], "title": st["title"], "api": bool(st.get("api")), "state": state, "reason": reason}

        with self.plan_lock:
            steps = self.steps(lesson)
            if not compute:   # 서버를 다시 켠 뒤 처음 보는, 실행 중인 차시: 단계 목록만 안다
                return [row(st, "pending", "") for st in steps], [], [st["name"] for st in steps]
            args = argparse.Namespace(from_=None, to=None, only=None, force=False, redo_api=False)
            todo = ra.plan(lesson, steps, args)
            problems = ra.preflight(lesson, steps, todo, self.video) if todo else []
            sys.path[:] = list(dict.fromkeys(sys.path))   # run_all.pairs_pending이 부를 때마다 같은 경로를 sys.path에 더한다
        rows = []
        for st in steps:
            if st.get("off"):
                rows.append(row(st, "off", st["reason"]))
            elif any(st is t for t in todo):   # 결과가 없어서 도는 단계는 이유를 따로 적지 않는다
                rows.append(row(st, "pending", "" if st["kind"] == "missing" else st["reason"]))
            elif st["done"]:
                rows.append(row(st, "done", ""))
            else:
                rows.append(row(st, "skipped", st["reason"] or st["why"]))
        result = (rows, problems, [st["name"] for st in todo])
        self.plans[name] = (time.time(), result)
        return result

    def step_log(self, lesson, step):
        """단계의 로그 파일. 앞에 붙은 번호는 돌릴 때의 순서라서 (단계 목록이 바뀌면 달라진다) 이름으로 찾는다. 없으면 None."""
        found = [p for p in (lesson / "work" / "run_all").glob(f"??_{step}.log") if p.is_file()]
        return max(found, key=lambda p: p.stat().st_mtime) if found else None

    def view(self, name, detail=True):
        """차시 하나의 지금 상태. 화면이 이것만 보고 그린다."""
        lesson = self.dir(name)
        active, job, last_job = self.run_state(name)
        with self.lock:
            position = self.queue.index(name) + 1 if name in self.queue else None
        status = read_json(lesson / "work" / "run_all" / "status.json")
        # 실행 중일 때, status.json이 이번 실행이 쓴 것인지 (시작 직후에는 지난 실행의 것이 남아 있다)
        fresh = bool(job and status and status.get("started", "") >= job.get("started", "~"))
        last = {s["name"]: s for s in (status or {}).get("steps", [])}
        missing = [] if active else self.missing_inputs(lesson)
        rows, problems, todo = self.plan(name, lesson, compute=not active)

        steps = []
        for n, row in enumerate(rows, 1):
            s = last.get(row["name"]) or {}
            step = dict(row, n=n, seconds=None, elapsed=None)
            if active and fresh and s:      # 실행 중: run_all.py가 적는 그대로
                told = s["state"] in ("failed", "stopped", "off", "skipped")   # 그 밖의 상태에서는 "결과 없음" 같은 실행 이유라 보이지 않는다
                step.update(state=s["state"], reason=(s.get("reason") or "") if told else "", seconds=s.get("seconds"))
                if s["state"] == "running":
                    step["elapsed"] = seconds_between(s.get("started"))
            elif not active:                # 실행 중이 아님: 지금 폴더에 있는 것으로 판단하고, 지난 실행의 기록을 덧붙인다
                if row["state"] == "pending" and s.get("state") in ("failed", "stopped", "running"):
                    failed = s["state"] == "failed"
                    step.update(state="failed" if failed else "stopped",
                                reason=(s.get("reason") or "실패") if failed else "중간에 멈춤")
                if step["state"] in ("done", "failed"):
                    step["seconds"] = s.get("seconds")
            step["log"] = self.step_log(lesson, row["name"]) is not None
            step["results"] = detail and step["state"] == "done" and bool(step_groups(lesson, row["name"]))
            steps.append(step)

        by_state = lambda state: next((s for s in steps if s["state"] == state), None)   # noqa: E731
        running = [s for s in steps if s["state"] == "running"]   # 여러 단계가 동시에 돌 수 있다
        current, failed, halted = by_state("running"), by_state("failed"), by_state("stopped")
        counted = [s for s in steps if s["state"] not in ("off", "skipped")]
        done = sum(1 for s in counted if s["state"] == "done")
        link = self.link(name, lesson)
        crashed = bool(last_job and last_job.get("state") == "failed" and last_job.get("returncode") not in (0, 2))

        if active:
            state = "running"
            message = "" if current else ("시작하는 중" if not fresh else "다음 단계로 넘어가는 중")
        elif position:
            state = "queued"
            message = f"{position}번째로 대기"
        elif link and link["state"] == "fetching":
            state = "fetching"
            if link["waiting"]:
                message = "앞의 영상을 받는 중"
            elif not link["got"]:
                message = "유튜브에 연결하는 중"
            else:
                part = f" {min(99, link['got'] * 100 // link['total'])}%" if link["total"] else ""
                message = f"유튜브에서 받는 중{part}"
        elif not todo:   # 입력보다 먼저 본다. 결과만 옮겨 온 차시(pack.py)에는 강의 영상이 없다
            state, message = "done", ""
        elif missing:
            state, message = "need_input", (link or {}).get("error") or "필요한 입력: " + ", ".join(missing)
            problems = [p for p in problems if "입력이 없음" not in p]   # 위의 말과 같은 내용이다
        elif problems:
            state, message = "blocked", ""
        elif failed:
            state, message = "failed", f"{failed['name']} 단계에서 멈췄습니다: {failed['reason']}"
        elif crashed:
            state, message = "failed", f"실행이 실패했습니다 (종료 코드 {last_job.get('returncode')})."
        elif halted or (last_job and last_job.get("state") in ("stopped", "running")):
            state, message = "stopped", ""
        else:
            state, message = "ready", ""

        out = {"name": name, "state": state, "message": message, "done": done, "total": len(counted),
               "bar": [s["state"] for s in steps],
               "running": [{k: s[k] for k in ("n", "name", "title", "elapsed")} for s in running]}
        if not detail:
            return out

        the_job = job or last_job
        run = None
        if the_job and the_job.get("started"):
            run = {"started": the_job["started"], "finished": None if active else the_job.get("finished"),
                   "seconds": seconds_between(the_job["started"], None if active else the_job.get("finished"))}

        inputs = []
        for spec in self.inputs:
            p = lesson / spec["file"]
            present = has_file(p)
            inputs.append(dict(spec, present=present, size=p.stat().st_size if present else None))

        # 결과 파일은 그것을 만드는 단계가 끝난 뒤에만 내준다 (쓰다 만 영상을 내주지 않게)
        step_state = {s["name"]: s["state"] for s in steps}
        maker = {m: st["name"] for st in self.steps(lesson) for m in st["makes"] + st.get("also", [])}
        outputs = []
        for rel in self.run_all.FINAL:
            if rel not in maker:   # 이 차시에서는 만들지 않는 것
                continue
            p = lesson / rel
            ready = has_file(p) and step_state.get(maker[rel]) == "done"
            label, note = OUTPUT_LABELS.get(rel, (rel, ""))
            outputs.append({"file": rel, "label": label, "note": note, "kind": "video" if rel.endswith(".mp4") else "file",
                            "ready": ready, "size": p.stat().st_size if ready else None})

        log = None
        shown = current if active else (failed if state == "failed" else None)
        if shown and shown["log"]:
            log = {"which": shown["name"], "title": f"{shown['name']} 단계의 출력",
                   "text": tail(self.step_log(lesson, shown["name"]), 14 if active else 40)}
        elif (active or state == "failed") and (lesson / "work" / "web" / "run.log").is_file():
            log = {"which": "run", "title": "전체 실행 로그", "text": tail(lesson / "work" / "web" / "run.log", 14 if active else 40)}

        out.update(steps=steps, problems=[] if active or state == "fetching" else problems, missing=missing, inputs=inputs, outputs=outputs,
                   run=run, log=log, editable=not active and not position and state != "fetching", link=link, screen=self.screen(lesson, steps),
                   captions=self.captions(lesson, steps, active), check=self.check(lesson, steps, bool(active or position)),
                   from_video=self.run_all.from_video(lesson),
                   has_run_log=(lesson / "work" / "web" / "run.log").is_file())
        return out

    def summaries(self):
        out = []
        for name in self.names():
            try:
                out.append(self.view(name, detail=False))
            except Exception as e:   # noqa: BLE001  (폴더 하나가 이상해도 목록은 보여 준다)
                out.append({"name": name, "state": "error", "message": f"상태를 읽지 못했습니다: {e}",
                            "done": 0, "total": 0, "bar": [], "running": []})
        return out

    def log_path(self, name, which):
        """which: 단계 이름, 또는 run (전체 실행 로그)."""
        lesson = self.dir(name)
        if which == "run":
            path = lesson / "work" / "web" / "run.log"
        else:
            if which not in [st["name"] for st in self.steps(lesson)]:
                raise Refused(f"없는 단계입니다: {which}", 404)
            path = self.step_log(lesson, which)
        if path is None or not path.is_file():
            raise Refused("아직 로그가 없습니다.", 404)
        return path

    def step_results(self, name, step):
        """단계 하나의 결과 묶음. 최종 결과와 마찬가지로 그 단계가 끝난 뒤에만 내준다."""
        found = next((s for s in self.view(name)["steps"] if s["name"] == step), None)
        if found is None:
            raise Refused(f"없는 단계입니다: {step}", 404)
        if found["state"] != "done":
            raise Refused("이 단계가 아직 끝나지 않았습니다.", 404)
        return step_groups(self.dir(name), step)

    def output_path(self, name, rel):
        """내줄 수 있는 파일은 최종 결과와, 끝난 단계의 결과 목록에 있는 것뿐이다."""
        view = self.view(name)
        out = next((o for o in view["outputs"] if o["file"] == rel), None)
        if out is None:
            lesson = self.dir(name)
            if any(f["file"] == rel for s in view["steps"] if s["results"]
                   for g in step_groups(lesson, s["name"]) for f in g["files"]):
                return lesson / rel
            raise Refused(f"내려받을 수 없는 파일입니다: {rel}", 404)
        if not out["ready"]:
            raise Refused("아직 만들어지지 않았습니다.", 404)
        return self.dir(name) / rel
