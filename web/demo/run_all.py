"""
시험용 전체 실행: 진짜 run_all.py를 그대로 쓰되, 단계 스크립트 대신 몇 초 걸리는 가짜 단계(fake_step.py)를 부른다.
웹 화면(올리기, 진행 상태, 멈추기, 이어서 실행, 실패, 결과 내려받기)을 API 키, 요금, 긴 계산 없이 돌려 보기 위한 것이다.

    python web\\app.py --demo

단계 순서, 건너뛰기, 이어서 실행, status.json은 진짜 run_all.py가 하는 그대로다. 달라지는 것은 두 가지뿐이다.
    - 단계마다 scripts의 스크립트 대신 fake_step.py를 부른다. 결과 파일은 자리만 채운다 (영상과 강의자료는 올린 파일의 사본).
    - 시작 전 점검에서 입력 파일만 본다 (프로그램, 파이썬 모듈, API 키는 보지 않는다).
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location("run_all_real", HERE.parent.parent / "scripts" / "run_all.py")
real = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(real)

_real_preflight = real.preflight


def command(st, args):
    return [sys.executable, "-u", str(HERE / "fake_step.py"), st["name"]]


def preflight(lesson, steps, todo, video, redo_api=False):
    return [p for p in _real_preflight(lesson, steps, todo, video, redo_api) if "입력이 없음" in p]


real.command = command       # run_all.py의 함수들은 자기 모듈에서 이 이름을 찾는다
real.preflight = preflight
globals().update((k, v) for k, v in vars(real).items() if not k.startswith("__"))   # 나머지는 진짜 것 그대로 내놓는다

if __name__ == "__main__":
    sys.exit(real.main())
