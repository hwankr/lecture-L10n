"""
Claude API 키를 찾는다. API를 쓰는 스크립트들이 함께 쓴다.

프로젝트 폴더(lecture-L10n)의 .env 파일에 아래 한 줄을 적어 둔다.
    LECTURE_L10N_API_KEY=sk-ant-...
.env에 키가 없으면 환경변수 LECTURE_L10N_API_KEY, ANTHROPIC_API_KEY를 차례로 본다.

변수 이름을 ANTHROPIC_API_KEY로 하지 않은 이유: 이 이름이 .env나 윈도우 환경변수에 있으면
Claude 앱과 Claude Code가 구독 대신 이 키를 써서, 크레딧이 부족하다는 오류가 날 수 있다.
"""
import os
from pathlib import Path

NAME = "LECTURE_L10N_API_KEY"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def read_setting(name):
    """.env에서 이름 하나의 값을 읽는다. 앞뒤 공백, 줄바꿈, 따옴표는 떼어 낸다. 없으면 빈 문자열."""
    if ENV_FILE.exists():
        raw = ENV_FILE.read_bytes()
        # 메모장에서 "유니코드"로 저장한 파일도 읽을 수 있게 한다
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", errors="replace")
        for line in text.splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                value = value.strip().strip("\"'").strip()
                if value:
                    return value
    return ""


def api_key():
    """Claude API 키를 돌려준다. 없으면 빈 문자열."""
    return read_setting(NAME) or (os.environ.get(NAME) or os.environ.get("ANTHROPIC_API_KEY") or "").strip()


def require_key():
    """키가 없으면 어디에 적어야 하는지 알려 주고 멈춘다."""
    key = api_key()
    if not key:
        raise SystemExit(f"API 키가 없습니다. {ENV_FILE} 파일을 열어 {NAME}= 뒤에 키를 붙여 넣으세요.")
    return key
