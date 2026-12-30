"""
시험용 가짜 단계: 몇 초 동안 진행 줄을 찍고, 그 단계가 만들어야 하는 결과 파일의 자리만 채운다. (demo/run_all.py가 부른다)

    python fake_step.py <단계 이름>        차시 폴더에서 실행된다

영상 결과는 올린 강의 영상의 사본, 영문 강의자료는 올린 강의자료의 사본, 그림은 회색 한 장이다. 나머지는 내용 없는 파일이다.

환경변수 (웹 서버를 켤 때 주면 여기까지 전해진다):
    L10N_DEMO_SEC     단계 하나에 걸리는 시간(초). 기본 2. 긴 단계(transcribe, dub, ink, move, screen)는 그 3배
    L10N_DEMO_FAIL    이 이름의 단계를 중간에 실패시킨다 (실패 화면과 다시 실행을 보려고)
"""
import json
import os
import shutil
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))
import run_all   # noqa: E402  (진짜 run_all.py. 단계가 만드는 것의 목록을 여기서 읽는다)

VIDEO = "lecture01.mp4"
LONG = {"transcribe", "dub", "ink", "move", "screen"}
PAGES = ["page_01", "page_02"]


def grey_png(w=320, h=180):
    """화면에서 열리는 회색 그림 한 장."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = (b"\0" + b"\xd8" * w) * h
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def make(rel):
    p = Path(rel)
    if rel.endswith("/"):   # 폴더: 페이지 두 장이 있는 것처럼
        p.mkdir(parents=True, exist_ok=True)
        as_json = rel in ("work/lines/", "align/")
        for page in PAGES:
            (p / (page + (".json" if as_json else ".png"))).write_bytes(b"{}" if as_json else grey_png())
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix == ".mp4":
        shutil.copyfile(VIDEO, p)
    elif p.suffix == ".pptx":
        p.write_bytes(Path(run_all.PPTX).read_bytes() if Path(run_all.PPTX).is_file() else b"demo")   # 영상만 올린 차시에는 사본을 뜰 강의자료가 없다
    elif rel == "view.json":
        p.write_text(json.dumps({"frame": [1280, 720], "slide": [376, 108, 893, 502], "cover": [], "checked": False,
                                 "pens": [{"name": "파랑", "color": [43, 92, 201]}]}, ensure_ascii=False), encoding="utf-8")
        for name in ("frame", "check"):   # 화면에서 영역을 그려 볼 바탕
            Path("work/view").mkdir(parents=True, exist_ok=True)
            Path(f"work/view/{name}.jpg").write_bytes(grey_png(1280, 720))
    elif p.name == "ink_check.json":     # 확인할 곳이 없는 차시
        p.write_text(json.dumps({"slide": [0, 0, 1280, 720], "visits": [], "places": [], "marks": [], "words": {}}), encoding="utf-8")
    elif p.name in ("screen_spec.json", "align_spec.json"):
        p.write_text(json.dumps({page: [] for page in PAGES}), encoding="utf-8")
    else:
        p.write_text("{}" if p.suffix == ".json" else "demo\n", encoding="utf-8")


def main():
    name = sys.argv[1]
    step = next(s for s in run_all.steps_for(VIDEO, False, extra=True, video_only=run_all.from_video(Path("."))) if s["name"] == name)
    sec = float(os.environ.get("L10N_DEMO_SEC", "2")) * (3 if name in LONG else 1)
    ticks = max(1, round(sec / 0.5))
    for i in range(ticks):
        print(f"[가짜 단계] {name}: {step['title']} {i + 1}/{ticks}", flush=True)
        time.sleep(sec / ticks)
        if os.environ.get("L10N_DEMO_FAIL") == name and i >= ticks // 2:
            print(f"[가짜 단계] {name}: L10N_DEMO_FAIL이 이 단계라서 일부러 실패한다", flush=True)
            return 1
    for rel in step["makes"] + [m for m in step.get("also", []) if m.endswith((".pptx", "ink_check.json"))]:
        make(rel)
    return 0


if __name__ == "__main__":
    sys.exit(main())
