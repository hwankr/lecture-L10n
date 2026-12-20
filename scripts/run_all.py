"""
전체 실행: 한국어 강의자료와 강의 영상에서 영문 강의자료와 합본 영상까지, 미팅마다 따로 만든 단계를 순서대로 돌린다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\run_all.py --list             단계와 지금 상태만 본다 (아무것도 실행하지 않음)
    python ..\\..\\scripts\\run_all.py --dry-run          실행할 명령만 출력
    python ..\\..\\scripts\\run_all.py                    결과가 없는 단계와, 그 결과를 쓰는 뒤 단계를 실행
    python ..\\..\\scripts\\run_all.py --from render      render부터 끝까지 다시 실행 (앞 단계 입력을 고쳤을 때)
    python ..\\..\\scripts\\run_all.py --to screen        screen까지만
    python ..\\..\\scripts\\run_all.py --only ink move    고른 단계만 다시 실행
    python scripts\\run_all.py --lesson lessons\\w01-2     다른 폴더에서 실행할 때

차시 폴더에 넣는 것 (입력):
    lecture01.mp4      한국어 강의 영상 (이름이 다르면 --video)
    slides_ko.pptx     한국어 강의자료. 이것이 있으면 영문 강의자료(slides_en.pptx), 슬라이드 그림(ko\\),
                       화면 번역 사양(screen_spec.json)을 여기서부터 만든다
    terms_ko.txt       전사할 때 주는 용어 힌트 (없어도 된다)
  slides_ko.pptx가 없으면 pptx, slides, spec 단계는 하지 않고, 손으로 준비한 것을 쓴다:
    ko\\                한국어 강의자료를 슬라이드마다 그림으로 내보낸 것
    screen_spec.json   화면에 써넣을 영어 문장 (render_en.py 설명 참고)

끝나면 생기는 것:
    slides_en.pptx              영문 강의자료 (slides_ko.pptx가 있을 때)
    out\\out_en_ink_dub.mp4      영문 화면 + 옮긴 필기 + 영어 자막 + 영어 음성
    out\\out_en_ink_dub_bg.mp4   위와 같고, 원래 강의 소리를 작게 깐 것
    out\\out_en_ink_subs.mp4     영문 화면 + 옮긴 필기 + 영어 자막, 소리는 원래 강의

실행 규칙:
    - 결과가 이미 있는 단계는 건너뛴다. 어떤 단계의 결과가 바뀌면 그 결과를 쓰는 뒤 단계도 다시 실행한다.
      (다시 실행했는데 결과가 전과 같으면 뒤 단계는 건드리지 않는다)
    - API를 쓰는 단계(pptx, spec, translate, say, pairs)는 이미 받은 결과를 그대로 쓰고, 빠진 것만 새로 요청한다.
      처음부터 다시 받으려면 --redo-api를 붙인다. (사람이 고친 screen_spec.json, align_spec.json도 다시 만들어지니 주의)
    - 영문 강의자료(slides_en.pptx)와 ko\\ 폴더의 그림은 이미 있으면 --from, --force로도 다시 만들지 않는다.
      사람이 고친 번역과 손으로 내보낸 그림을 덮어쓰지 않기 위해서다. 다시 만들려면 --only pptx (그림은 폴더를 비운 뒤 --only slides).
    - 한 단계가 실패하면 거기서 멈춘다. 고친 뒤 같은 명령을 다시 실행하면 그 단계부터 이어서 한다.

진행 상태: work\\run_all\\status.json (단계마다 상태, 걸린 시간, 명령). 단계별 출력은 work\\run_all\\NN_이름.log
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

DELAY = "4"      # move_ink: 학생 화면을 늦춰 내보내는 시간(초). 4차 미팅에서 정한 값
BG = "0.15"      # dub: 원래 강의 소리를 깔아 두는 크기. 4차 미팅에서 쓴 값
PPTX = "slides_ko.pptx"


def steps_for(video, has_terms):
    """단계 목록. needs는 이 단계가 읽는 것, makes는 만드는 것 (폴더는 끝에 /).
    optional: 이 입력이 없으면 단계를 하지 않는다. api: Claude API를 쓴다. keep: 결과가 있으면 --from/--force로도 다시 하지 않는다."""
    v = video
    return [
        dict(name="pptx", title="강의자료를 영어로 번역하고 레이아웃 보정",
             script="translate_slides.py", args=[],
             needs=[PPTX], makes=["slides_en.pptx"], api=True, optional=PPTX, keep=True, modules=["lxml"]),
        dict(name="slides", title="강의자료를 슬라이드마다 그림으로 내보내기",
             script="export_slides.py", args=[],
             needs=[PPTX], makes=["ko/"], optional=PPTX, keep=True),
        dict(name="timeline", title="몇 초에 몇 페이지가 떠 있는지 표 만들기",
             script="build_timeline.py", args=["--video", v, "--slides", "ko"],
             needs=[v, "ko/"], makes=["timeline.csv"]),
        dict(name="pages", title="페이지마다 필기가 가장 적은 화면 뽑기",
             script="extract_pages.py", args=["--video", v],
             needs=[v, "timeline.csv"], makes=["pages/"]),
        dict(name="lines", title="화면에서 글자 줄 위치 찾기",
             script="screen/detect_lines.py", args=["pages", "work/lines"],
             needs=["pages/"], makes=["work/lines/"], tools=["tesseract"], mkdirs=["work"]),
        dict(name="spec", title="영문 강의자료의 문장을 화면 줄 자리에 맞춘 번역 사양 만들기",
             script="screen/make_spec.py", args=[],
             needs=["pages/", "work/lines/", PPTX, "slides_en.pptx"], makes=["screen_spec.json"],
             api=True, optional=PPTX, modules=["anthropic", "lxml"]),
        dict(name="render", title="번역을 원본 줄 자리에 써넣은 영문 화면 만들기",
             script="screen/render_en.py", args=["pages", "work/lines", "screen_spec.json", "prepared_en"],
             needs=["pages/", "work/lines/", "screen_spec.json"], makes=["prepared_en/", "pages_ko/"]),
        dict(name="screen", title="영상의 슬라이드 화면을 영문 화면으로 교체",
             script="realtime_sim.py", args=["--video", v, "--translator", "prepared"],
             needs=[v, "pages_ko/", "prepared_en/"], makes=["runs/rt_prepared/out.mp4"], tools=["ffmpeg"]),
        dict(name="transcribe", title="말소리를 한국어 글로 옮기기 (전사)",
             script="transcribe.py", args=["--video", v] + (["--terms", "terms_ko.txt"] if has_terms else []),
             needs=[v], makes=["subs/ko.json", "subs/ko.srt"], tools=["ffmpeg"], modules=["faster_whisper"]),
        dict(name="translate", title="전사 결과를 영어로 번역해 영어 자막 만들기",
             script="translate_subs.py", args=[],
             needs=["subs/ko.json"], makes=["subs/en.json", "subs/en.srt"], api=True, modules=["anthropic"]),
        dict(name="subs", title="영문 화면 영상에 영어 자막 입히기",
             script="burn_subs.py", args=["--subs", "subs/en.srt", "--video", "runs/rt_prepared/out.mp4", "--out", "out/out_en_subs.mp4"],
             needs=["subs/en.srt", "runs/rt_prepared/out.mp4"], makes=["out/out_en_subs.mp4"], tools=["ffmpeg"]),
        dict(name="say", title="자막 문장을 소리 내어 읽을 문장으로 바꾸기",
             script="speech_text.py", args=[],
             needs=["subs/en.json"], makes=["dub/say.json"], api=True, modules=["anthropic"]),
        dict(name="dub", title="영어 음성을 합성해 입히기",
             script="dub.py", args=["--video", "out/out_en_subs.mp4", "--out", "out/out_en_dub.mp4"],
             needs=["subs/en.json", "dub/say.json", "out/out_en_subs.mp4"], makes=["out/out_en_dub.mp4"],
             tools=["ffmpeg"], modules=["kokoro_onnx", "soundfile"]),
        dict(name="dub_bg", title="영어 음성 + 작게 깐 원래 강의 소리",
             script="dub.py", args=["--video", "out/out_en_subs.mp4", "--out", "out/out_en_dub_bg.mp4", "--bg", BG],
             needs=["subs/en.json", "dub/say.json", "out/out_en_subs.mp4", "out/out_en_dub.mp4"], makes=["out/out_en_dub_bg.mp4"],
             tools=["ffmpeg"], modules=["kokoro_onnx", "soundfile"]),
        dict(name="ink", title="필기를 획 단위로 떼어 표 만들기",
             script="ink_events.py", args=["--video", v],
             needs=[v, "pages_ko/", "prepared_en/", "work/lines/"], makes=["ink/events.json", "ink/events.csv"]),
        dict(name="pairs", title="한국어 구와 영어 구 짝 목록 만들기",
             script="screen/make_pairs.py", args=[],
             needs=["pages/", "work/lines/", "screen_spec.json"], makes=["align_spec.json"], api=True, modules=["anthropic"]),
        dict(name="align", title="짝마다 양쪽 화면에서의 위치 기록 (대응표)",
             script="screen/align_phrases.py", args=[],
             needs=["pages/", "work/lines/", "screen_spec.json", "align_spec.json"], makes=["align/"]),
        dict(name="move", title="필기를 영어 구 자리로 옮겨 그리기",
             script="move_ink.py", args=["--video", v, "--delay", DELAY],
             needs=[v, "pages_ko/", "prepared_en/", "ink/events.json", "align/"], makes=["out/out_en_ink.mp4"], tools=["ffmpeg"]),
        dict(name="merge", title="합본: 필기 영상에 영어 자막과 영어 음성 입히기",
             script="merge_all.py", args=[],
             needs=["out/out_en_ink.mp4", "subs/en.srt", "out/out_en_dub.mp4", "out/out_en_dub_bg.mp4"],
             makes=["out/out_en_ink_subs.mp4", "out/out_en_ink_dub.mp4", "out/out_en_ink_dub_bg.mp4"], tools=["ffmpeg"]),
    ]


FINAL = ["slides_en.pptx", "out/out_en_ink_dub.mp4", "out/out_en_ink_dub_bg.mp4", "out/out_en_ink_subs.mp4"]


# ---------- 상태 확인 ----------

def exists(lesson, rel):
    """파일은 있고 비어 있지 않은지, 폴더(끝이 /)는 안에 파일이 하나라도 있는지."""
    p = lesson / rel
    if rel.endswith("/"):
        return p.is_dir() and any(q.is_file() for q in p.iterdir())
    return p.is_file() and p.stat().st_size > 0


def page_names(folder, suffix):
    return {p.stem for p in folder.glob("page_*" + suffix)} if folder.is_dir() else set()


def load_json(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pairs_pending(lesson):
    """짝 목록을 아직 받지 않은 페이지를 (받아야 하는 페이지, 아직 알 수 없는 페이지)로 돌려준다.
    표지처럼 파란 배경인 페이지는 make_pairs.py가 건너뛰므로 뺀다. 화면 그림(pages)이 아직 없으면 알 수 없다."""
    spec = load_json(lesson / "screen_spec.json")
    if spec is None:
        return [], []
    align = load_json(lesson / "align_spec.json") or {}
    left = [n for n in spec if n not in align]
    if not left:
        return [], []
    try:
        import cv2
        import numpy as np
        sys.path.insert(0, str(SCRIPTS / "screen"))
        from make_pairs import is_blue_page
    except Exception:   # noqa: BLE001
        return left, []
    todo, unknown = [], []
    for n in left:
        f = lesson / "pages" / f"{n}.png"
        img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR) if f.is_file() else None
        if img is None:
            unknown.append(n)
        elif not is_blue_page(img):
            todo.append(n)
    return todo, unknown


def spec_pending(lesson):
    """화면 번역 사양에 아직 없는 페이지. (영어로 바꿀 문단이 없어 건너뛴 페이지는 뺀다)"""
    spec = load_json(lesson / "screen_spec.json") or {}
    skipped = set(load_json(lesson / "work/spec/skipped.json") or [])
    return sorted(page_names(lesson / "pages", ".png") - set(spec) - skipped)


def needs_api(lesson, st):
    """이 단계가 지금 API를 새로 불러야 하는지. (이미 받은 결과가 다 있으면 부르지 않는다)"""
    if st["name"] == "pairs":
        return not exists(lesson, "align_spec.json") or bool(pairs_pending(lesson)[0])
    if st["name"] == "spec":
        return not exists(lesson, "screen_spec.json") or bool(spec_pending(lesson))
    return not all(exists(lesson, m) for m in st["makes"])


def unfinished(lesson):
    """지난 실행에서 끝까지 가지 못한 단계. 결과 파일이 있어도 쓰다 만 것일 수 있으므로 다시 실행한다."""
    prev = load_json(lesson / "work" / "run_all" / "status.json") or {}
    return {s["name"]: s["state"] for s in prev.get("steps", []) if s.get("state") in ("running", "failed", "stopped")}


def step_done(lesson, st, broken=()):
    """이 단계의 결과가 모두 있는지. (있다, 없으면 이유)"""
    if st["name"] in broken:
        return False, "지난 실행에서 끝나지 않음"
    for rel in st["makes"]:
        if not exists(lesson, rel):
            return False, f"{rel} 없음"
    name = st["name"]
    if name == "lines":     # 페이지마다 줄 위치 파일이 있어야 한다
        miss = page_names(lesson / "pages", ".png") - page_names(lesson / "work/lines", ".json")
        if miss:
            return False, f"줄 위치가 없는 페이지: {', '.join(sorted(miss))}"
    if name == "render":    # 번역 사양에 있는 페이지마다 영문 화면이 있어야 한다
        spec = load_json(lesson / "screen_spec.json") or {}
        miss = set(spec) - page_names(lesson / "prepared_en", ".png")
        if miss:
            return False, f"영문 화면이 없는 페이지: {', '.join(sorted(miss))}"
    if name == "spec" and exists(lesson, PPTX):
        left = spec_pending(lesson)
        if left:
            return False, f"번역 사양에 없는 페이지: {', '.join(left)}"
    if name == "pairs":
        todo, unknown = pairs_pending(lesson)
        if todo:
            return False, f"짝 목록이 없는 페이지: {', '.join(todo)}"
        if unknown:
            return False, f"화면을 뽑은 뒤 확인: {', '.join(unknown)}"
    if name == "align":     # 짝 목록에 있는 페이지마다 대응표가 있어야 한다
        al = load_json(lesson / "align_spec.json") or {}
        miss = set(al) - page_names(lesson / "align", ".json")
        if miss:
            return False, f"대응표가 없는 페이지: {', '.join(sorted(miss))}"
    return True, ""


def newest(lesson, rel):
    p = lesson / rel
    if rel.endswith("/"):
        ts = [q.stat().st_mtime for q in p.iterdir() if q.is_file()] if p.is_dir() else []
        return max(ts) if ts else None
    return p.stat().st_mtime if p.is_file() else None


def stale_inputs(lesson, st):
    """결과보다 나중에 바뀐 입력 (알려 주기만 하고, 이것 때문에 다시 실행하지는 않는다)."""
    made = [t for t in (newest(lesson, r) for r in st["makes"]) if t]
    if not made:
        return []
    return [r for r in st["needs"] if (newest(lesson, r) or 0) > max(made) + 2]


def file_mark(p):
    """파일이 같은지 비교하는 표시. 작은 파일은 내용으로, 큰 파일(영상)은 크기와 수정 시각으로."""
    st = p.stat()
    if st.st_size <= 20_000_000:
        return hashlib.sha1(p.read_bytes()).hexdigest()
    return f"{st.st_size}:{st.st_mtime_ns}"


def outputs_mark(lesson, st):
    """이 단계가 만든 것 전체의 표시. 실행 전후로 비교해 결과가 실제로 바뀌었는지 본다."""
    mark = {}
    for rel in st["makes"]:
        p = lesson / rel
        if rel.endswith("/"):
            for q in sorted(p.rglob("*")) if p.is_dir() else []:
                if q.is_file():
                    mark[str(q.relative_to(lesson))] = file_mark(q)
        elif p.is_file():
            mark[rel] = file_mark(p)
    return mark


def depends(a, b):
    """단계 a가 단계 b의 결과를 읽는지."""
    for n in a["needs"]:
        for m in b["makes"]:
            if n == m or (m.endswith("/") and n.startswith(m)) or (n.endswith("/") and m.startswith(n)):
                return True
    return False


# ---------- 실행 계획 ----------

def plan(lesson, steps, args):
    """실행할 단계를 고른다. 단계마다 run(실행 여부), kind(이유의 종류), reason(이유 설명)을 적는다.
    kind가 upstream인 단계는 실제로 앞 단계의 결과가 바뀌었을 때만 실행한다 (실행 중에 다시 확인)."""
    names = [s["name"] for s in steps]
    for val in [args.from_, args.to] + list(args.only or []):
        if val and val not in names:
            raise SystemExit(f"없는 단계: {val}\n단계 이름: {', '.join(names)}")
    i_from = names.index(args.from_) if args.from_ else None
    i_to = names.index(args.to) if args.to else len(steps) - 1

    todo = []
    broken = unfinished(lesson)
    for i, st in enumerate(steps):
        done, why = step_done(lesson, st, broken)
        st.update(done=done, why=why, run=False, kind="", reason="", up=[])
        if st.get("optional") and not exists(lesson, st["optional"]):
            st["off"] = True
            st["reason"] = f"{st['optional']} 없음"
            continue
        if args.only:
            if st["name"] in args.only:
                st.update(run=True, kind="only", reason="--only")
        elif i <= i_to:
            forced = args.force or (i_from is not None and i >= i_from)
            if forced and not (st.get("keep") and done):
                st.update(run=True, kind="forced", reason="--force" if args.force else f"--from {args.from_}")
            elif not done:
                st.update(run=True, kind="missing", reason=why)
            else:
                up = [b["name"] for b in todo if depends(st, b)]
                if up and not st.get("keep"):
                    st.update(run=True, kind="upstream", up=up, reason=f"앞 단계({', '.join(up)})의 결과가 바뀌면")
        if st["run"]:
            todo.append(st)
    return todo


def nothing_to_request(lesson, st, args):
    """짝 목록: 받을 페이지가 없으면 부르지 않는다. (make_pairs.py는 받을 것이 없어도 API 키를 찾는다)"""
    if st["name"] != "pairs" or args.redo_api or not exists(lesson, "align_spec.json"):
        return False
    todo, unknown = pairs_pending(lesson)
    return not todo and not unknown


def preflight(lesson, steps, todo, video, redo_api=False):
    """실행하기 전에 빠진 것을 한꺼번에 알려 준다. (긴 단계를 돌린 뒤에야 멈추는 일을 막는다)"""
    problems = []
    made_before = set()
    hints = {"ko/": f"한국어 강의자료를 슬라이드마다 그림으로 내보내 ko 폴더에 넣거나, {PPTX}를 넣는다",
             "screen_spec.json": f"화면에 써넣을 영어 문장을 적은 파일이 필요하다. {PPTX}를 넣으면 만들어 준다",
             video: "강의 영상이 필요하다 (이름이 다르면 --video)"}
    for st in steps:
        if st in todo:
            for rel in st["needs"]:
                produced = any(rel == m or (m.endswith("/") and rel.startswith(m)) for m in made_before)
                if not produced and not exists(lesson, rel):
                    problems.append(f"[{st['name']}] 입력이 없음: {rel}" + (f" ({hints[rel]})" if rel in hints else ""))
            for tool in st.get("tools", []):
                if not shutil.which(tool):
                    problems.append(f"[{st['name']}] 프로그램이 없음: {tool} (설치하고 PATH에 넣어야 한다)")
            calls_api = st.get("api") and (redo_api or needs_api(lesson, st))
            for mod in st.get("modules", []):
                if mod == "anthropic" and not calls_api:
                    continue   # 이미 받은 결과가 다 있으면 새로 요청하지 않는다
                if importlib.util.find_spec(mod) is None:
                    problems.append(f"[{st['name']}] 파이썬 모듈이 없음: {mod} (pip install -r requirements.txt)")
            if calls_api:
                try:
                    from apikey import api_key, ENV_FILE, NAME
                    if not api_key():
                        problems.append(f"[{st['name']}] API 키가 없음: {ENV_FILE} 파일의 {NAME}= 뒤에 키를 적어야 한다")
                except Exception as e:   # noqa: BLE001
                    problems.append(f"[{st['name']}] API 키를 확인하지 못함: {e}")
        if st in todo or st["done"]:
            made_before.update(st["makes"])
    return list(dict.fromkeys(problems))


def command(st, args):
    cmd = [sys.executable, "-u", str(SCRIPTS / st["script"])] + list(st["args"])
    if st.get("api") and args.redo_api and st["name"] != "pptx":   # pptx는 부를 때마다 전체를 다시 번역한다
        cmd.append("--redo")
    return cmd


def show(cmd, base=None):
    """명령을 사람이 읽기 쉽게: python ../../scripts/x.py 인자... (경로는 차시 폴더 기준)"""
    try:
        rel = os.path.relpath(cmd[2], base or Path.cwd())
    except ValueError:   # 윈도우에서 드라이브가 다르면 상대 경로를 만들 수 없다
        rel = cmd[2]
    return " ".join(["python", rel.replace("\\", "/")] + [(f'"{a}"' if " " in a else a) for a in cmd[3:]])


# ---------- 실행 ----------

def clock(sec):
    sec = int(round(sec))
    return f"{sec // 60}분 {sec % 60:02d}초" if sec >= 60 else f"{sec}초"


def now():
    return datetime.now().isoformat(timespec="seconds")


class Status:
    """work/run_all/status.json에 진행 상태를 적는다. (웹 화면이나 다른 프로그램이 읽을 수 있게)"""

    def __init__(self, lesson, steps, todo, args):
        broken = unfinished(lesson)
        self.dir = lesson / "work" / "run_all"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "status.json"

        def state(s):
            if s in todo:
                return "pending"
            if s.get("off"):
                return "off"
            # 이번에 실행하지 않는 단계가 지난번에 끝나지 않은 것이면 그 상태를 그대로 둔다 (다음 실행에서 다시 하도록)
            return broken.get(s["name"]) or ("done" if s["done"] else "skipped")

        self.data = {
            "lesson": str(lesson), "started": now(), "finished": None, "state": "running",
            "options": {k: getattr(args, k) for k in ("video", "from_", "to", "only", "force", "redo_api")},
            "steps": [{"name": s["name"], "title": s["title"], "state": state(s),
                       "reason": s["reason"], "command": show(command(s, args), lesson) if s in todo else None,
                       "started": None, "finished": None, "seconds": None, "returncode": None, "log": None}
                      for s in steps],
            "outputs": [],
        }
        self.save()

    def step(self, name):
        return next(s for s in self.data["steps"] if s["name"] == name)

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        for _ in range(40):   # 윈도우: 다른 프로그램(웹 화면 등)이 status.json을 읽고 있는 순간에는 바꿔 넣지 못한다. 잠깐 뒤에 다시 한다
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                time.sleep(0.05)
        os.replace(tmp, self.path)


def run_step(lesson, st, cmd, log_path):
    """한 단계를 실행한다. 출력은 화면과 로그 파일에 함께 남긴다."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")   # 단계의 출력을 UTF-8로 받는다 (파일을 읽고 쓰는 방식은 그대로)
    for d in st.get("mkdirs", []):
        (lesson / d).mkdir(parents=True, exist_ok=True)
    with open(log_path, "w", encoding="utf-8") as log:
        log.write("$ " + show(cmd, lesson) + "\n")
        proc = subprocess.Popen(cmd, cwd=str(lesson), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        for line in proc.stdout:
            log.write(line); log.flush()
            print("    " + line.rstrip("\n"), flush=True)
        return proc.wait()


def print_list(lesson, steps, todo):
    print(f"차시 폴더: {lesson}\n")
    for i, st in enumerate(steps, 1):
        if st in todo:
            mark, note = ("실행?" if st["kind"] == "upstream" else "실행"), st["reason"]
        elif st.get("off"):
            mark, note = "안 함", st["reason"]
        elif st["done"]:
            mark, note = "완료", ""
            stale = [] if st.get("keep") else stale_inputs(lesson, st)
            if stale:
                note = "결과보다 나중에 바뀐 입력: " + ", ".join(stale)
        else:
            mark, note = "안 함", st["reason"] or st["why"]
        api = " [API]" if st.get("api") else ""
        print(f"{i:2d}. {st['name']:<10} {mark:<5} {st['title']}{api}" + (f"  ({note})" if note else ""))
    print()


def main():
    ap = argparse.ArgumentParser(description="한국어 강의자료와 강의 영상에서 영문 강의자료와 합본 영상까지 모든 단계를 순서대로 실행한다.")
    ap.add_argument("--lesson", default=".", help="차시 폴더 (기본: 지금 폴더)")
    ap.add_argument("--video", default="lecture01.mp4", help="강의 영상 파일 이름")
    ap.add_argument("--list", action="store_true", help="단계와 지금 상태만 보여 주고 끝낸다")
    ap.add_argument("--dry-run", action="store_true", help="실행할 명령만 출력한다")
    ap.add_argument("--from", dest="from_", default=None, metavar="단계", help="이 단계부터 끝까지 다시 실행한다 (결과가 있어도)")
    ap.add_argument("--to", default=None, metavar="단계", help="이 단계까지만 실행한다")
    ap.add_argument("--only", nargs="+", default=None, metavar="단계", help="고른 단계만 다시 실행한다 (뒤 단계는 건드리지 않는다)")
    ap.add_argument("--force", action="store_true", help="모든 단계를 다시 실행한다")
    ap.add_argument("--redo-api", action="store_true", help="API를 쓰는 단계에서 이미 받은 결과도 다시 받는다")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):   # 윈도우 콘솔이 못 그리는 글자가 있어도 멈추지 않게
        try:
            stream.reconfigure(errors="replace")
        except Exception:   # noqa: BLE001
            pass

    lesson = Path(args.lesson).resolve()
    if not lesson.is_dir():
        raise SystemExit(f"차시 폴더가 없습니다: {lesson}")
    steps = steps_for(args.video, (lesson / "terms_ko.txt").is_file())
    todo = plan(lesson, steps, args)

    print_list(lesson, steps, todo)
    for n in args.only or []:
        st = next(s for s in steps if s["name"] == n)
        if st.get("off"):
            print(f"참고: {n} 단계는 {st['optional']}가 없어 실행하지 않습니다.")
    if args.list:
        return 0
    if not todo:
        upto = f"{args.to} 단계까지의 결과가" if args.to else "모든 결과가"
        print(f"실행할 단계가 없습니다. {upto} 이미 있습니다. (다시 만들려면 --from 단계 또는 --force)")
        return 0
    if args.only:
        later = [s["name"] for s in steps if s not in todo and not s.get("off") and any(depends(s, t) for t in todo)]
        if later:
            print(f"참고: {', '.join(later)} 단계는 방금 고른 단계의 결과를 쓰지만 다시 실행하지 않습니다.\n")

    problems = preflight(lesson, steps, todo, args.video, args.redo_api)
    if problems:
        print("시작하기 전에 고쳐야 할 것:")
        for p in problems:
            print("  " + p)
        if not args.dry_run:
            return 2
        print()

    if args.dry_run:
        print(f"실행할 명령 ({lesson} 에서). '실행?'로 표시된 단계는 앞 단계의 결과가 실제로 바뀌었을 때만 실행한다:")
        for st in todo:
            print("  " + show(command(st, args), lesson))
        return 0

    status = Status(lesson, steps, todo, args)
    t_all = time.time()
    changed = set()   # 이번 실행에서 결과가 실제로 바뀐 단계
    for n, st in enumerate(todo, 1):
        idx = steps.index(st) + 1
        cmd = command(st, args)
        log_path = status.dir / f"{idx:02d}_{st['name']}.log"
        rec = status.step(st["name"])
        skip = ""
        if st["kind"] == "upstream" and not any(u in changed for u in st["up"]) and step_done(lesson, st)[0]:
            skip = "앞 단계의 결과가 그대로임"
        elif nothing_to_request(lesson, st, args):   # 앞 단계가 화면을 뽑은 뒤에야 알 수 있는 경우
            skip = "받을 페이지가 없음"
        if skip:
            rec.update(state="done", reason=skip, command=None); status.save()
            print(f"\n[{n}/{len(todo)}] {st['name']}: 건너뜀 ({skip})", flush=True)
            continue
        rec.update(state="running", started=now(), log=str(log_path.relative_to(lesson)).replace("\\", "/"))
        status.save()
        print(f"\n[{n}/{len(todo)}] {st['name']}: {st['title']}\n    $ {show(cmd, lesson)}", flush=True)
        before = outputs_mark(lesson, st)
        t0 = time.time()
        try:
            code = run_step(lesson, st, cmd, log_path)
        except KeyboardInterrupt:
            rec.update(state="stopped", finished=now(), seconds=round(time.time() - t0, 1))
            status.data.update(state="stopped", finished=now()); status.save()
            print("\n멈췄습니다. 같은 명령을 다시 실행하면 이 단계부터 이어서 합니다.")
            return 130
        took = time.time() - t0
        done, why = step_done(lesson, st)
        ok = code == 0 and done
        rec.update(state="done" if ok else "failed", finished=now(), seconds=round(took, 1), returncode=code)
        if not ok:
            rec["reason"] = f"종료 코드 {code}" if code else f"끝났지만 결과가 없음: {why}"
            status.data.update(state="failed", finished=now()); status.save()
            print(f"\n{st['name']} 단계에서 멈췄습니다: {rec['reason']}\n로그: {log_path}\n고친 뒤 같은 명령을 다시 실행하면 이 단계부터 이어서 합니다.")
            return 1
        if outputs_mark(lesson, st) != before:
            changed.add(st["name"])
        else:
            rec["reason"] = (rec["reason"] + " / " if rec["reason"] else "") + "결과가 전과 같음"
        status.save()
        print(f"    → {clock(took)} 걸림" + ("" if st["name"] in changed else " (결과가 전과 같음)"), flush=True)

    status.data.update(state="done", finished=now(), outputs=[f for f in FINAL if exists(lesson, f)])
    status.save()
    print(f"\n모두 끝났습니다. 전체 {clock(time.time() - t_all)}")
    for s in status.data["steps"]:
        if s["seconds"] is not None:
            print(f"  {s['name']:<10} {clock(s['seconds'])}")
    outs = status.data["outputs"]
    if outs:
        print("결과:")
        for f in outs:
            print("  " + f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
