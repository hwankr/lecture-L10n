"""
전체 실행: 한국어 강의자료와 강의 영상에서 영문 강의자료와 합본 영상까지, 미팅마다 따로 만든 단계를 이어서 돌린다.
서로 기다릴 필요가 없는 단계는 동시에 돌린다 (예: 전사를 하는 동안 화면 번역과 필기 추적을 한다).

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\run_all.py --list             단계와 지금 상태만 본다 (아무것도 실행하지 않음)
    python ..\\..\\scripts\\run_all.py --dry-run          실행할 명령만 출력
    python ..\\..\\scripts\\run_all.py                    결과가 없는 단계와, 그 결과를 쓰는 뒤 단계를 실행
    python ..\\..\\scripts\\run_all.py --from render      render부터 끝까지 다시 실행 (앞 단계 입력을 고쳤을 때)
    python ..\\..\\scripts\\run_all.py --to render        render까지만
    python ..\\..\\scripts\\run_all.py --only ink move    고른 단계만 다시 실행
    python ..\\..\\scripts\\run_all.py --extra            필기를 옮기지 않은 예전 형태의 영상까지 만든다 (screen, subs, dub_video 단계)
    python ..\\..\\scripts\\run_all.py --jobs 1           한 번에 한 단계씩 차례로 실행
    python scripts\\run_all.py --lesson lessons\\w01-2     다른 폴더에서 실행할 때

차시 폴더에 넣는 것 (입력):
    lecture01.mp4      한국어 강의 영상 (이름이 다르면 --video)
    slides_ko.pptx     한국어 강의자료. 이것이 있으면 영문 강의자료(slides_en.pptx), 슬라이드 그림(ko\\),
                       화면 번역 사양(screen_spec.json)을 여기서부터 만든다
    terms_ko.txt       전사할 때 주는 용어 힌트 (없어도 된다)
  slides_ko.pptx가 없으면 영상만 보고 만든다. 화면에서 페이지를 나누고 글을 읽어 번역한 뒤, 그것으로 강의자료(slides_en.pptx)도 만든다.
    (예전처럼 손으로 준비한 ko\\ 폴더와 screen_spec.json이 있으면 그것을 쓴다)
  view.json            슬라이드가 화면의 어디에 있고 무슨 색 펜을 쓰는지. view 단계가 영상을 보고 만든다.
                       틀렸으면 고친 뒤 다시 실행한다. 영향을 받는 단계만 다시 한다
  captions.json        자막 위치 (burn_subs.py). 없으면 화면 아래. 바꾸고 다시 실행하면 자막 입히기부터 다시 한다
  fixes.json           사람이 고친 필기의 자리와 자막 문장 (fixes.py). 웹의 "확인할 곳"에서 고치면 적힌다.
                       바꾸고 다시 실행하면 그것을 쓰는 단계부터 다시 하고, 필기는 고친 곳이 있는 구간만 다시 그린다

끝나면 생기는 것:
    slides_en.pptx              영문 강의자료
    slides_ko_video.pptx        영상에서 되살린 한국어 강의자료 (slides_ko.pptx 없이 영상만 있을 때)
    out\\out_en_ink_dub.mp4      영문 화면 + 옮긴 필기 + 영어 자막 + 영어 음성
    out\\out_en_ink_dub_bg.mp4   위와 같고, 원래 강의 소리를 작게 깐 것
    out\\out_en_ink_subs.mp4     영문 화면 + 옮긴 필기 + 영어 자막, 소리는 원래 강의
  --extra를 주면 필기가 원래 자리에 있는 영상도 만든다. 위의 결과를 만드는 데는 쓰지 않는다 (47분 강의에서 13분쯤 더 걸린다):
    runs\\rt_prepared\\out.mp4, out\\out_en_subs.mp4, out\\out_en_dub.mp4, out\\out_en_dub_bg.mp4

실행 규칙:
    - 결과가 이미 있는 단계는 건너뛴다. 어떤 단계의 결과가 바뀌면 그 결과를 쓰는 뒤 단계도 다시 실행한다.
      (다시 실행했는데 결과가 전과 같으면 뒤 단계는 건드리지 않는다)
    - API를 쓰는 단계(pptx, spec, translate, say, pairs)는 이미 받은 결과를 그대로 쓰고, 빠진 것만 새로 요청한다.
      처음부터 다시 받으려면 --redo-api를 붙인다. (사람이 고친 screen_spec.json, align_spec.json도 다시 만들어지니 주의)
    - view.json, 강의자료를 번역한 slides_en.pptx, ko\\ 폴더의 그림은 이미 있으면 --from, --force로도 다시 만들지 않는다.
      사람이 고친 번역과 손으로 내보낸 그림을 덮어쓰지 않기 위해서다. 다시 만들려면 --only pptx (그림은 폴더를 비운 뒤 --only slides).
    - 한 단계가 실패하면 새 단계를 시작하지 않고, 이미 돌던 단계가 끝나면 멈춘다. 고친 뒤 같은 명령을 다시 실행하면 그 단계부터 이어서 한다.

진행 상태: work\\run_all\\status.json (단계마다 상태, 걸린 시간, 명령). 단계별 출력은 work\\run_all\\NN_이름.log
"""
import argparse
import hashlib
import importlib.util
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import burn_subs   # noqa: E402  (자막 위치)
import fixes       # noqa: E402  (사람이 고친 필기와 자막)

DELAY = "4"      # move_ink: 학생 화면을 늦춰 내보내는 시간(초). 4차 미팅에서 정한 값
BG = "0.15"      # dub: 원래 강의 소리를 깔아 두는 크기. 4차 미팅에서 쓴 값
PPTX = "slides_ko.pptx"
VIEW_CHANGED = "슬라이드 영역이나 펜 색이 바뀜"
PLACE_CHANGED = "자막 위치가 바뀜"
FIX_CHANGED = "고친 필기나 자막이 바뀜"
ASKED = "다시 만들기로 함"
EXTRA = ("screen", "subs", "dub_video")   # 필기를 옮기지 않은 예전 형태의 영상을 만드는 단계. --extra를 주거나 이름을 골랐을 때만 한다


def from_video(lesson):
    """강의자료 없이 영상만으로 만드는 차시인지. (손으로 준비한 ko 폴더가 있으면 그것을 쓴다)"""
    return not exists(lesson, PPTX) and not exists(lesson, "ko/")


def steps_for(video, has_terms, extra=False, video_only=False):
    """단계 목록. needs는 이 단계가 읽는 것, makes는 만드는 것 (폴더는 끝에 /).
    needs를 만드는 단계가 끝나야 시작한다. after: 결과가 바뀌어도 다시 할 필요는 없지만, 함께 돌 때는 끝나기를 기다릴 단계.
    spare: 다른 단계가 쓰고 남는 코어로 돈다. 나눠서 언제든 할 수 있는 큰 계산을, 순서가 정해진 단계들 사이의 빈 시간에 채워 넣는다.
    also: 함께 만드는 것. 결과가 바뀌었는지는 이것까지 보지만, 없어도 끝난 단계로 친다 (예전 차시에는 없는 것도 있다).
    optional: 이 입력이 없으면 단계를 하지 않는다. api: Claude API를 쓴다. keep: 결과가 있으면 --from/--force로도 다시 하지 않는다.
    view: 슬라이드 영역과 펜 색(view.json)에 따라 결과가 달라진다. 결과를 만든 뒤에 그 값이 바뀌었으면 다시 한다.
    captions: 자막 위치(captions.json)에 따라 결과가 달라진다. 위와 같다.
    fixed: 사람이 고친 것(fixes.json) 가운데 이 단계가 읽는 부분 ("ink" 또는 "subs"). 위와 같다.
    video_only: 강의자료 없이 영상만 있을 때의 단계 (from_video로 정한다)."""
    v = video
    view = dict(name="view", title="슬라이드 영역과 펜 색 찾기",
                script="find_view.py", args=["--video", v, "--redo"],
                needs=[v], makes=["view.json"], keep=True)
    if video_only:      # 화면에서 페이지와 글을 읽어 번역하고, 그것으로 강의자료를 만든다
        front = [
            view,
            dict(name="timeline", title="페이지 시간표 만들기",
                 script="find_pages.py", args=["--video", v],
                 needs=[v], after=["view"], makes=["timeline.csv"], view=True),
            dict(name="pages", title="필기를 지운 화면 만들기",
                 script="extract_pages.py", args=["--video", v, "--builds"],
                 needs=[v, "timeline.csv"], makes=["pages/"], view=True),
        ]
        spec = dict(name="spec", title="화면 글 번역하기",
                    script="screen/make_spec.py", args=["--screen-only"],
                    needs=["pages/", "work/lines/"], makes=["screen_spec.json"], api=True, modules=["anthropic"])
        deck = [dict(name="deck", title="강의자료(PPTX) 만들기",
                     script="build_deck.py", args=[],
                     needs=["pages/", "work/lines/", "screen_spec.json"], makes=["slides_en.pptx"], also=["slides_ko_video.pptx"])]
    else:
        front = [       # pptx, slides는 영상이 없어도 된다. live_lesson.py가 수업 전에 --to slides로 부르므로 view보다 앞에 둔다
            dict(name="pptx", title="강의자료 번역하기",
                 script="translate_slides.py", args=[],
                 needs=[PPTX], makes=["slides_en.pptx"], api=True, optional=PPTX, keep=True, modules=["lxml"]),
            dict(name="slides", title="슬라이드를 그림으로 내보내기",
                 script="export_slides.py", args=[],
                 needs=[PPTX], makes=["ko/"], optional=PPTX, keep=True),
            view,
            dict(name="timeline", title="페이지 시간표 만들기",
                 script="build_timeline.py", args=["--video", v, "--slides", "ko"],
                 needs=[v, "ko/"], after=["view"], makes=["timeline.csv"], view=True),
            dict(name="pages", title="필기를 지운 화면 만들기",
                 script="extract_pages.py", args=["--video", v],
                 needs=[v, "timeline.csv"], makes=["pages/"], view=True),
        ]
        spec = dict(name="spec", title="화면 글 번역하기",
                    script="screen/make_spec.py", args=[],
                    needs=["pages/", "work/lines/", PPTX, "slides_en.pptx"], makes=["screen_spec.json"],
                    api=True, optional=PPTX, modules=["anthropic", "lxml"])
        deck = []
    steps = front + [
        dict(name="lines", title="글자 줄 찾기",
             script="screen/detect_lines.py", args=["pages", "work/lines", "--ask"],
             needs=["pages/"], makes=["work/lines/"], tools=["tesseract"], mkdirs=["work"], api=True, modules=["anthropic"]),
        spec,
        *deck,
        dict(name="render", title="영문 화면 만들기",
             script="screen/render_en.py", args=["pages", "work/lines", "screen_spec.json", "prepared_en"],
             needs=["pages/", "work/lines/", "screen_spec.json"], makes=["prepared_en/", "pages_ko/"]),
        dict(name="transcribe", title="한국어로 받아쓰기",
             script="transcribe.py", args=["--video", v] + (["--terms", "terms_ko.txt"] if has_terms else []),
             needs=[v], makes=["subs/ko.json", "subs/ko.srt"], tools=["ffmpeg"], modules=["faster_whisper"]),
        dict(name="translate", title="영어 자막 만들기",
             script="translate_subs.py", args=[],   # 화면 번역 사양과 페이지 시간표가 있으면 그 순간의 슬라이드 내용을 함께 보낸다
             needs=["subs/ko.json"], after=["spec", "timeline"], makes=["subs/en.json", "subs/en.srt"], api=True, modules=["anthropic"], fixed="subs"),
        dict(name="say", title="읽을 문장 다듬기",
             script="speech_text.py", args=[],
             needs=["subs/en.json"], makes=["dub/say.json"], api=True, modules=["anthropic"]),
        dict(name="dub", title="영어 음성 만들기",
             script="dub.py", args=["--video", v, "--sound-only", "--bg", BG],
             needs=[v, "subs/en.json", "dub/say.json"], makes=["dub/report.csv"], also=["dub/en.wav"], spare=True,
             tools=["ffmpeg"], modules=["kokoro_onnx", "soundfile"]),
        dict(name="ink", title="필기 떼어 내기",
             script="ink_events.py", args=["--video", v, "--no-speech"],
             needs=[v, "pages_ko/", "prepared_en/", "work/lines/"], makes=["ink/events.json"], view=True),
        dict(name="ink_table", title="필기 목록 만들기",
             script="ink_events.py", args=["--table-only"],
             needs=["ink/events.json", "subs/ko.json", "subs/en.json"], makes=["ink/events.csv"]),
        dict(name="pairs", title="한국어와 영어 짝짓기",
             script="screen/make_pairs.py", args=[],
             needs=["pages/", "work/lines/", "screen_spec.json"], makes=["align_spec.json"], api=True, modules=["anthropic"]),
        dict(name="align", title="짝의 위치 찾기",
             script="screen/align_phrases.py", args=[],   # 필기 목록(ink)이 있으면 획마다 어느 구를 가리키는지도 적는다
             needs=["pages/", "work/lines/", "screen_spec.json", "align_spec.json"], after=["ink"], makes=["align/"], view=True),
        dict(name="move", title="필기 옮기기",
             script="move_ink.py", args=["--video", v, "--delay", DELAY],
             needs=[v, "pages_ko/", "prepared_en/", "ink/events.json", "align/"], makes=["out/out_en_ink.mp4"], also=["out/ink_check.json"], tools=["ffmpeg"], view=True, fixed="ink"),
        dict(name="ink_subs", title="자막 입히기",
             script="burn_subs.py", args=["--subs", "subs/en.srt", "--video", "out/out_en_ink.mp4", "--out", "out/out_en_ink_subs.mp4"],
             needs=["subs/en.srt", "out/out_en_ink.mp4"], makes=["out/out_en_ink_subs.mp4"], tools=["ffmpeg"], captions=True),
        dict(name="merge", title="영어 음성 입히기",
             script="merge_all.py", args=["--with-subs", "out/out_en_ink_subs.mp4"],
             needs=["out/out_en_ink_subs.mp4", "dub/report.csv"],
             makes=["out/out_en_ink_dub.mp4", "out/out_en_ink_dub_bg.mp4"], tools=["ffmpeg"]),
    ]
    if extra:
        steps += [
            dict(name="screen", title="영상의 슬라이드 화면을 영문 화면으로 교체 (필기는 원래 자리)",
                 script="realtime_sim.py", args=["--video", v, "--translator", "prepared"],
                 needs=[v, "pages_ko/", "prepared_en/"], makes=["runs/rt_prepared/out.mp4"], tools=["ffmpeg"]),
            dict(name="subs", title="영문 화면 영상에 영어 자막 입히기 (필기는 원래 자리)",
                 script="burn_subs.py", args=["--subs", "subs/en.srt", "--video", "runs/rt_prepared/out.mp4", "--out", "out/out_en_subs.mp4"],
                 needs=["subs/en.srt", "runs/rt_prepared/out.mp4"], makes=["out/out_en_subs.mp4"], tools=["ffmpeg"], captions=True),
            dict(name="dub_video", title="영문 화면 영상에 영어 음성 입히기 (필기는 원래 자리)",
                 script="merge_all.py", args=["--with-subs", "out/out_en_subs.mp4", "--dub", "dub/en.m4a", "--dub-bg", "dub/en_bg.m4a", "--name", "out_en"],
                 needs=["out/out_en_subs.mp4", "dub/report.csv"], makes=["out/out_en_dub.mp4", "out/out_en_dub_bg.mp4"], tools=["ffmpeg"]),
        ]
    return steps


FINAL = ["slides_en.pptx", "slides_ko_video.pptx", "out/out_en_ink_dub.mp4", "out/out_en_ink_dub_bg.mp4", "out/out_en_ink_subs.mp4"]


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
        return json.load(open(path, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


VIEW_MARKS = "work/run_all/view.json"     # 단계마다, 결과를 만들 때의 view.json 값


def view_mark(lesson):
    """view.json에서 결과를 바꾸는 값들. (사람이 확인했는지나 펜 이름은 바뀌어도 다시 할 필요가 없다)"""
    data = load_json(lesson / "view.json") or {}
    return json.dumps([data.get("frame"), data.get("slide"), data.get("cover"), [p.get("color") for p in data.get("pens", [])]])


def remember_view(lesson, names, missing_only=False, mark=None):
    """이 단계들의 결과가 지금의 view.json으로 만든 것이라고 적어 둔다. missing_only: 이미 적힌 단계는 그대로 둔다 (view.json을 고치기 직전에 부른다).
    mark: 단계를 시작할 때의 값. 도는 동안 view.json이 바뀌었으면 결과는 예전 값으로 만든 것이다."""
    path, now_ = lesson / VIEW_MARKS, mark or view_mark(lesson)
    marks = load_json(path) or {}
    marks.update({n: now_ for n in names if not (missing_only and n in marks)})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(marks, indent=1), encoding="utf-8")


PLACE_MARKS = "work/run_all/captions.json"     # 단계마다, 결과를 만들 때의 자막 위치. 적힌 것이 없으면 화면 아래다 (위치를 고를 수 있기 전에 만든 것)


def place_mark(lesson=None):
    """지금의 자막 위치. lesson을 빼면 정하지 않았을 때의 위치. (영상 밖에 놓을 때는 띄우는 거리를 쓰지 않는다)"""
    path = lesson / burn_subs.FILE if lesson else None
    spot = burn_subs.load(lesson) if path and path.is_file() and not burn_subs.problem(path) else burn_subs.DEFAULT
    return json.dumps([spot["place"], None if spot["place"] == "outside" else float(spot["margin"])])


def remember(lesson, marks, name, mark):
    """이 단계의 결과가 이 값(단계를 시작할 때의 값)으로 만든 것이라고 적어 둔다. marks: PLACE_MARKS, FIX_MARKS"""
    path = lesson / marks
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**(load_json(path) or {}), name: mark}, indent=1, ensure_ascii=False), encoding="utf-8")


def remember_place(lesson, name, mark):
    remember(lesson, PLACE_MARKS, name, mark)


FIX_MARKS = "work/run_all/fixes.json"     # 단계마다, 결과를 만들 때의 fixes.json 값. 적힌 것이 없으면 고친 것 없이 만든 것이다
REDO = "work/run_all/redo.json"           # 결과가 있어도 다음 실행에서 다시 할 단계들. 끝나면 하나씩 지운다
LIST_STEPS = ("render", "ink", "align", "move")     # 확인할 곳 목록이 생기기 전에 만든 차시에서, 목록까지 만들려면 다시 할 단계. align이 지금 코드로 영어 자리를 재므로 영문 화면(render)도 지금 코드로 다시 그려야 자리가 맞는다


def ask_again(lesson, names):
    """이 단계들을 다음 실행에서 다시 하라고 적어 둔다."""
    path = lesson / REDO
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted({*(load_json(path) or []), *names})), encoding="utf-8")


def asked_done(lesson, name):
    left = load_json(lesson / REDO) or []
    if name in left: (lesson / REDO).write_text(json.dumps([n for n in left if n != name]), encoding="utf-8")


def line_boxes(lesson, name):
    """한 페이지의 글자 줄 자리."""
    return [[l["x0"], l["y0"], l["x1"], l["y1"]] for l in load_json(lesson / "work/lines" / f"{name}.json") or []]


def moved_lines(lesson):
    """번역 사양을 받은 뒤에 줄 자리가 달라진 페이지. 슬라이드 영역을 고쳤거나 페이지가 다르게 나뉘어, 받아 둔 번역의 줄 번호가 맞지 않는다."""
    out = []
    for name, old in (load_json(lesson / "work/spec/lines.json") or {}).items():
        if not (lesson / "work/lines" / f"{name}.json").is_file(): continue
        new = line_boxes(lesson, name)
        if len(old) != len(new) or any(abs(a - b) > 3 for p, q in zip(old, new) for a, b in zip(p, q)): out.append(name)
    return out


def pairs_pending(lesson):
    """짝 목록을 아직 받지 않은 페이지를 (받아야 하는 페이지, 아직 알 수 없는 페이지)로 돌려준다.
    표지처럼 바탕이 펜과 같은 색인 페이지는 make_pairs.py가 건너뛰므로 뺀다. 화면 그림(pages)이 아직 없으면 알 수 없다."""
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
        import view
        from make_pairs import no_ink_page
        pens = view.pens_of(view.load(lesson))
    except Exception:   # noqa: BLE001
        return left, []
    todo, unknown = [], []
    for n in left:
        f = lesson / "pages" / f"{n}.png"
        img = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR) if f.is_file() else None
        if img is None:
            unknown.append(n)
        elif not no_ink_page(img, pens):
            todo.append(n)
    return todo, unknown


def spec_pending(lesson):
    """화면 번역 사양에 아직 없는 페이지. (영어로 바꿀 문단이 없어 건너뛴 페이지와, 하나씩 나타나는 슬라이드의 덜 나타난 페이지는 뺀다)"""
    spec = load_json(lesson / "screen_spec.json") or {}
    skipped = set(load_json(lesson / "work/spec/skipped.json") or [])
    done = (set(spec) | skipped) - set(moved_lines(lesson))
    return sorted(page_names(lesson / "pages", ".png") - done - set(load_json(lesson / "pages/builds.json") or {}))


def lines_pending(lesson):
    """한글 줄을 아직 물어보지 않은 페이지 (detect_lines.py --ask와 같은 기준: 같은 화면으로 받은 답이 있으면 묻지 않는다)."""
    import cv2
    import numpy as np
    out = []
    for n in sorted(page_names(lesson / "pages", ".png") - set(load_json(lesson / "pages/builds.json") or {})):
        old = load_json(lesson / "work/lines_asked" / f"{n}.json")
        img = cv2.imdecode(np.fromfile(str(lesson / "pages" / f"{n}.png"), dtype=np.uint8), cv2.IMREAD_COLOR) if old else None
        if img is None or old.get("image") != hashlib.sha1(img.tobytes()).hexdigest(): out.append(n)
    return out


def needs_api(lesson, st):
    """이 단계가 지금 API를 새로 불러야 하는지. (이미 받은 결과가 다 있으면 부르지 않는다)"""
    if st["name"] == "pairs":
        return not exists(lesson, "align_spec.json") or bool(pairs_pending(lesson)[0])
    if st["name"] == "spec":
        return not exists(lesson, "screen_spec.json") or bool(spec_pending(lesson))
    if st["name"] == "lines":
        return not exists(lesson, "work/lines/") or bool(lines_pending(lesson))
    return not all(exists(lesson, m) for m in st["makes"])


def unfinished(lesson):
    """지난 실행에서 끝까지 가지 못한 단계. 결과 파일이 있어도 쓰다 만 것일 수 있으므로 다시 실행한다.
    차례가 오기 전에 실행이 멈춘 단계(pending)도, 앞 단계의 결과가 이미 바뀌었으면 넣는다. 다시 실행하면 앞 단계는 그대로라서 바뀐 줄 모르기 때문이다."""
    prev = load_json(lesson / "work" / "run_all" / "status.json") or {}
    steps = [s for s in prev.get("steps", []) if s.get("state")]
    out = {s["name"]: s["state"] for s in steps if s["state"] in ("running", "failed", "stopped")}
    redone = set(out) | {s["name"] for s in steps if s.get("new")}
    out.update({s["name"]: "pending" for s in steps if s["state"] == "pending" and (s.get("owed") or redone & set(s.get("up", [])))})
    return out


def step_done(lesson, st, broken=()):
    """이 단계의 결과가 모두 있는지. (있다, 없으면 이유)"""
    if st["name"] in broken:
        return False, "지난 실행에서 끝나지 않음"
    if st["name"] == "view" and not exists(lesson, "view.json") and exists(lesson, "timeline.csv"):
        # view 단계가 생기기 전에 만든 차시면 그대로 둔다 (1주 1차시의 영역과 파란 펜을 쓴다: view.py의 DEFAULT). 찾은 값으로 만들던 차시에서 지운 것이면 다시 찾는다
        if all(m == view_mark(lesson) for m in (load_json(lesson / VIEW_MARKS) or {}).values()): return True, ""
    for rel in st["makes"]:
        if not exists(lesson, rel):
            return False, f"{rel} 없음"
    name = st["name"]
    if st.get("view") and (load_json(lesson / VIEW_MARKS) or {}).get(name, view_mark(lesson)) != view_mark(lesson):
        return False, VIEW_CHANGED
    if st.get("captions") and (load_json(lesson / PLACE_MARKS) or {}).get(name, place_mark()) != place_mark(lesson):
        return False, PLACE_CHANGED
    if st.get("fixed") and (load_json(lesson / FIX_MARKS) or {}).get(name, "[]") != fixes.mark(lesson, st["fixed"]):
        return False, FIX_CHANGED
    if name in (load_json(lesson / REDO) or []):
        return False, ASKED
    if name == "lines":     # 페이지마다 줄 위치 파일이 있어야 한다
        miss = page_names(lesson / "pages", ".png") - page_names(lesson / "work/lines", ".json")
        if miss:
            return False, f"줄 위치가 없는 페이지: {', '.join(sorted(miss))}"
    if name == "render":    # 번역 사양에 있는 페이지마다 영문 화면이 있어야 한다
        spec = load_json(lesson / "screen_spec.json") or {}
        miss = set(spec) - page_names(lesson / "prepared_en", ".png")
        if miss:
            return False, f"영문 화면이 없는 페이지: {', '.join(sorted(miss))}"
        miss = page_names(lesson / "pages", ".png") - page_names(lesson / "pages_ko", ".png")
        if miss:            # 번역할 글이 없는 페이지도 알아볼 수 있어야, 그 페이지에서 앞 페이지의 영문 화면이 남지 않는다
            return False, f"기준 화면이 없는 페이지: {', '.join(sorted(miss))}"
    if name == "spec" and (exists(lesson, PPTX) or from_video(lesson)):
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
    for rel in st["makes"] + st.get("also", []):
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


def waits_for(a, b):
    """단계 a를 시작하려면 단계 b가 끝나야 하는지."""
    return b["name"] in a.get("after", ()) or depends(a, b) or (b["name"] == "view" and bool(a.get("view")))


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
                st.update(run=True, kind="changed" if why in (VIEW_CHANGED, PLACE_CHANGED, FIX_CHANGED, ASKED) else "missing", reason=why)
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
    hints = {"screen_spec.json": f"화면에 써넣을 영어 문장을 적은 파일이 필요하다. {PPTX}를 넣으면 만들어 준다",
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


def seconds_since(start):
    return round((datetime.now() - datetime.fromisoformat(start)).total_seconds(), 1)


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
                       "up": [b["name"] for b in todo if b is not s and depends(s, b)], "owed": s["name"] in broken, "new": False,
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


def run_step(lesson, st, cmd, log_path, procs):
    """한 단계를 실행한다. 출력은 화면과 로그 파일에 함께 남긴다. 도는 동안 procs에 프로세스를 넣어 둔다 (멈출 때 끄려고)."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")   # 단계의 출력을 UTF-8로 받는다 (파일을 읽고 쓰는 방식은 그대로)
    for d in st.get("mkdirs", []):
        (lesson / d).mkdir(parents=True, exist_ok=True)
    # 여러 단계가 코어를 모두 쓰므로, 그동안 컴퓨터로 다른 일을 해도 느려지지 않게 우선순위를 낮춘다
    low = {}
    if os.name == "nt":
        low["creationflags"] = subprocess.IDLE_PRIORITY_CLASS if st.get("spare") else subprocess.BELOW_NORMAL_PRIORITY_CLASS
    with open(log_path, "w", encoding="utf-8") as log:
        log.write("$ " + show(cmd, lesson) + "\n")
        proc = subprocess.Popen(cmd, cwd=str(lesson), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1, **low)
        procs[st["name"]] = proc
        for line in proc.stdout:
            log.write(line); log.flush()
            print(f"    {st['name']:<10} | " + line.rstrip("\n") + "\n", end="", flush=True)   # 줄바꿈까지 한 번에 써서 다른 단계의 줄과 섞이지 않게 한다
        code = proc.wait()
    procs.pop(st["name"], None)
    return code


def stop_all(procs):
    """돌고 있는 단계를 그 아래에서 도는 프로세스(ffmpeg 등)까지 모두 끈다."""
    for proc in list(procs.values()):
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            proc.terminate()


def run_todo(lesson, steps, todo, args, status):
    """todo의 단계를 실행한다. 필요한 앞 단계가 모두 끝난 단계는 기다리지 않고 바로 시작해 여러 단계가 동시에 돈다.
    돌려주는 값: 실패한 단계들"""
    changed, failed = set(), []      # 이번 실행에서 결과가 실제로 바뀐 단계, 실패한 단계
    waiting, running = list(todo), []
    procs, finished = {}, queue.Queue()
    count = 0

    def work(st, cmd, log_path):
        """따로 도는 스레드에서 한 단계를 끝까지 실행하고 결과를 finished에 넣는다."""
        t0 = time.time()
        try:
            before = outputs_mark(lesson, st)
            code = run_step(lesson, st, cmd, log_path, procs)
            finished.put((st, code, time.time() - t0, outputs_mark(lesson, st) != before, log_path))
        except Exception as e:   # noqa: BLE001  (실행 자체가 안 된 경우)
            print(f"    {st['name']:<10} | 실행하지 못했습니다: {e}\n", end="", flush=True)
            finished.put((st, -1, time.time() - t0, False, log_path))

    try:
        while waiting or running:
            for st in list(waiting):
                if failed or (args.jobs and len(running) >= args.jobs):
                    break
                if any(waits_for(st, b) for b in waiting + running if b is not st):
                    continue
                waiting.remove(st)
                count += 1
                rec = status.step(st["name"])
                skip = ""
                if st["kind"] == "upstream" and not any(u in changed for u in st["up"]) and step_done(lesson, st)[0]:
                    skip = "앞 단계의 결과가 그대로임"
                elif nothing_to_request(lesson, st, args):   # 앞 단계가 화면을 뽑은 뒤에야 알 수 있는 경우
                    skip = "받을 페이지가 없음"
                if skip:
                    rec.update(state="done", reason=skip, command=None); status.save()
                    print(f"\n[{count}/{len(todo)}] {st['name']}: 건너뜀 ({skip})", flush=True)
                    break   # 이 단계를 기다리던 단계가 있을 수 있으므로 처음부터 다시 본다
                cmd = command(st, args)
                log_path = status.dir / f"{steps.index(st) + 1:02d}_{st['name']}.log"
                rec.update(state="running", started=now(), log=str(log_path.relative_to(lesson)).replace("\\", "/"))
                st["mark"], st["place"] = view_mark(lesson), place_mark(lesson)
                if st.get("fixed"): st["fix"] = fixes.mark(lesson, st["fixed"])
                status.save()
                print(f"\n[{count}/{len(todo)}] {st['name']}: {st['title']}\n    $ {show(cmd, lesson)}", flush=True)
                running.append(st)
                threading.Thread(target=work, args=(st, cmd, log_path), daemon=True).start()
            if not running:
                if failed:
                    break
                continue
            try:
                st, code, took, new, log_path = finished.get(timeout=0.5)   # 윈도우에서는 시간을 정하지 않고 기다리면 Ctrl+C가 듣지 않는다
            except queue.Empty:
                continue
            running.remove(st)
            rec = status.step(st["name"])
            if code == 0 and st.get("view"): remember_view(lesson, [st["name"]], mark=st["mark"])
            if code == 0 and st.get("captions"): remember(lesson, PLACE_MARKS, st["name"], st["place"])
            if code == 0 and st.get("fixed"): remember(lesson, FIX_MARKS, st["name"], st["fix"])
            if code == 0: asked_done(lesson, st["name"])
            done, why = step_done(lesson, st)
            ok = code == 0 and (done or why in (PLACE_CHANGED, FIX_CHANGED))   # 도는 사이에 자막 위치나 고친 것을 바꿨으면 실패가 아니다. 다음 실행에서 다시 만든다
            rec.update(state="done" if ok else "failed", finished=now(), seconds=round(took, 1), returncode=code, new=new)
            if ok:
                if new:
                    changed.add(st["name"])
                else:
                    rec["reason"] = (rec["reason"] + " / " if rec["reason"] else "") + "결과가 전과 같음"
                print(f"\n{st['name']} 끝: {clock(took)} 걸림" + ("" if new else " (결과가 전과 같음)"), flush=True)
            else:
                rec["reason"] = f"종료 코드 {code}" if code else f"끝났지만 결과가 없음: {why}"
                failed.append(st)
                print(f"\n{st['name']} 단계가 실패했습니다: {rec['reason']}\n로그: {log_path}"
                      + (f"\n이미 돌고 있는 단계({', '.join(s['name'] for s in running)})가 끝나면 멈춥니다." if running else ""), flush=True)
            status.save()
    except KeyboardInterrupt:
        stop_all(procs)
        for st in running:
            rec = status.step(st["name"])
            rec.update(state="stopped", finished=now(), seconds=seconds_since(rec["started"]))
        status.data.update(state="stopped", finished=now()); status.save()
        raise
    return failed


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
    ap = argparse.ArgumentParser(description="한국어 강의자료와 강의 영상에서 영문 강의자료와 합본 영상까지 모든 단계를 실행한다.")
    ap.add_argument("--lesson", default=".", help="차시 폴더 (기본: 지금 폴더)")
    ap.add_argument("--video", default="lecture01.mp4", help="강의 영상 파일 이름")
    ap.add_argument("--list", action="store_true", help="단계와 지금 상태만 보여 주고 끝낸다")
    ap.add_argument("--dry-run", action="store_true", help="실행할 명령만 출력한다")
    ap.add_argument("--from", dest="from_", default=None, metavar="단계", help="이 단계부터 끝까지 다시 실행한다 (결과가 있어도)")
    ap.add_argument("--to", default=None, metavar="단계", help="이 단계까지만 실행한다")
    ap.add_argument("--only", nargs="+", default=None, metavar="단계", help="고른 단계만 다시 실행한다 (뒤 단계는 건드리지 않는다)")
    ap.add_argument("--force", action="store_true", help="모든 단계를 다시 실행한다")
    ap.add_argument("--redo-api", action="store_true", help="API를 쓰는 단계에서 이미 받은 결과도 다시 받는다")
    ap.add_argument("--extra", action="store_true", help=f"필기를 옮기지 않은 예전 형태의 영상도 만든다 ({', '.join(EXTRA)} 단계)")
    ap.add_argument("--jobs", type=int, default=0, metavar="N", help="동시에 돌릴 단계 수의 한도. 1이면 차례로 (기본: 한도 없음)")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):   # 윈도우 콘솔이 못 그리는 글자가 있어도 멈추지 않게
        try:
            stream.reconfigure(errors="replace")
        except Exception:   # noqa: BLE001
            pass

    lesson = Path(args.lesson).resolve()
    if not lesson.is_dir():
        raise SystemExit(f"차시 폴더가 없습니다: {lesson}")
    if exists(lesson, "view.json"):
        from view import problem
        if problem(lesson / "view.json"): raise SystemExit(f"view.json을 읽을 수 없습니다: {problem(lesson / 'view.json')}. 고치거나, 지우고 다시 실행하면 새로 찾습니다.")
    burn_subs.load(lesson); fixes.load(lesson)   # 틀린 파일이면 긴 단계를 돌리기 전에 멈춘다
    named = [args.from_, args.to] + list(args.only or [])
    steps = steps_for(args.video, (lesson / "terms_ko.txt").is_file(), args.extra or any(n in EXTRA for n in named), from_video(lesson))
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
    try:
        failed = run_todo(lesson, steps, todo, args, status)
    except KeyboardInterrupt:
        print("\n멈췄습니다. 같은 명령을 다시 실행하면 하던 단계부터 이어서 합니다.")
        return 130
    if failed:
        status.data.update(state="failed", finished=now()); status.save()
        print(f"\n{', '.join(s['name'] for s in failed)} 단계에서 멈췄습니다. 고친 뒤 같은 명령을 다시 실행하면 이 단계부터 이어서 합니다.")
        return 1

    status.data.update(state="done", finished=now(), outputs=[f for f in FINAL if exists(lesson, f)])
    status.save()
    print(f"\n모두 끝났습니다. 전체 {clock(time.time() - t_all)} (여러 단계가 동시에 돌아, 아래 시간을 더한 것보다 짧다)")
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
