"""
로그인: 웹을 다른 컴퓨터에서 열 수 있게 켤 때(app.py --host 0.0.0.0, 또는 --login) 쓴다. 이 컴퓨터에서만 열 때는 쓰지 않는다.

비밀번호는 두 가지이고, 어느 것을 넣었는지로 할 수 있는 일이 정해진다. 프로젝트 폴더의 .env 파일에 적는다.
    LECTURE_L10N_WEB_VIEW_PASSWORD=...     보기: 끝난 차시의 결과를 보고 내려받는다. 올리기, 실행, 멈추기, 로그는 못 한다
    LECTURE_L10N_WEB_ADMIN_PASSWORD=...    관리: 전부 할 수 있다 (실행하면 API 요금이 나간다)
관리 비밀번호를 적지 않거나 app.py에 --view-only를 붙이면, 아무도 올리거나 실행할 수 없는 웹이 된다.

사용법 (프로젝트 폴더에서):
    python web\\auth.py                비밀번호 두 가지를 만들어 .env에 적고 보여 준다 (이미 있는 것은 그대로 둔다)
    python web\\auth.py --view-only    보기 비밀번호만 만든다

로그인한 표시는 서명한 쿠키로 브라우저에 남고 30일 동안 간다. 비밀번호를 바꾸고 웹을 다시 켜면 그 비밀번호로 한 로그인은 모두 풀린다.
서명에 쓰는 값은 처음 켤 때 만들어 .web_secret 파일에 둔다. .env와 .web_secret은 깃에 올라가지 않는다.
"""
import argparse
import hashlib
import hmac
import os
import secrets
import sys
import threading
import time
from collections import deque
from datetime import timedelta
from pathlib import Path

from flask import request, session
from flask.sessions import SecureCookieSessionInterface

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "scripts"))
from apikey import ENV_FILE, read_setting   # noqa: E402

ADMIN, VIEWER = "admin", "viewer"
SETTINGS = {ADMIN: "LECTURE_L10N_WEB_ADMIN_PASSWORD", VIEWER: "LECTURE_L10N_WEB_VIEW_PASSWORD"}
SECRET_FILE = ROOT / ".web_secret"
MIN_LENGTH = 8
KEEP = timedelta(days=30)
TRIES, WINDOW = 20, 600   # 이 시간(초) 안에 이만큼 틀리면 잠시 로그인을 받지 않는다 (누가 틀렸든 함께 센다)


class CookieSession(SecureCookieSessionInterface):
    """HTTPS로 들어온 요청이면 쿠키도 HTTPS에서만 보내게 한다. 앞에 선 중계 서버가 HTTPS를 풀어서 넘길 때는 머리말로 안다."""

    def get_cookie_secure(self, app):
        proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
        return request.is_secure or proto == "https"


class Auth:
    def __init__(self, passwords, secret):
        self.passwords = passwords   # {"admin": 비밀번호, "viewer": 비밀번호}. 적지 않은 것은 빠져 있다
        self.secret = secret
        self.failed = deque()        # 틀린 시각들
        self.lock = threading.Lock()

    def attach(self, app):
        app.secret_key = self.secret
        app.session_interface = CookieSession()
        app.config.update(SESSION_COOKIE_NAME="l10n_login", SESSION_COOKIE_HTTPONLY=True,
                          SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=KEEP)

    def mark(self, role):
        """쿠키에 넣는 표시. 비밀번호가 바뀌면 달라진다."""
        return hmac.new(self.secret, f"{role}:{self.passwords[role]}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]

    def role(self):
        """이 요청을 보낸 사람이 할 수 있는 것: admin, viewer. 로그인하지 않았으면 None."""
        role = session.get("role")
        if role in self.passwords and hmac.compare_digest(str(session.get("mark", "")), self.mark(role)):
            return role
        return None

    def login(self, password):
        """비밀번호가 맞으면 로그인시키고 역할을 돌려준다. 틀리면 None, 너무 많이 틀렸으면 "wait"."""
        given = password.strip().encode("utf-8")
        with self.lock:
            while self.failed and time.time() - self.failed[0] > WINDOW:
                self.failed.popleft()
            if len(self.failed) >= TRIES:
                return "wait"
            for role, right in self.passwords.items():
                if hmac.compare_digest(given, right.encode("utf-8")):
                    session.clear()
                    session.permanent = True
                    session.update(role=role, mark=self.mark(role))
                    return role
            self.failed.append(time.time())
        return None


def load_secret():
    try:
        return bytes.fromhex(SECRET_FILE.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        value = secrets.token_bytes(32)
        with open(os.open(SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as f:
            f.write(value.hex())
        return value


def load(view_only=False):
    """.env의 비밀번호로 로그인을 준비한다. 켤 수 없는 상태면 이유를 알리고 멈춘다."""
    passwords = {role: read_setting(name) for role, name in SETTINGS.items()
                 if read_setting(name) and not (view_only and role == ADMIN)}
    if not passwords:
        raise SystemExit(f"다른 컴퓨터에서 열게 하려면 비밀번호가 있어야 합니다. python web/auth.py 를 실행하면 만들어 {ENV_FILE}에 적습니다.")
    for role, value in passwords.items():
        if len(value) < MIN_LENGTH:
            raise SystemExit(f"비밀번호가 너무 짧습니다 ({MIN_LENGTH}자 이상): {ENV_FILE}의 {SETTINGS[role]}")
    if len(set(passwords.values())) < len(passwords):
        raise SystemExit(f"보기 비밀번호와 관리 비밀번호가 같습니다. {ENV_FILE}에서 서로 다르게 적습니다.")
    return Auth(passwords, load_secret())


def new_password():
    """읽어 주고 받아 적기 쉬운 임의의 비밀번호 (헷갈리는 글자 0 o 1 l i는 뺀다)."""
    letters = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(letters) for _ in range(4)) for _ in range(4))


def main():
    ap = argparse.ArgumentParser(description="웹 비밀번호를 만들어 .env에 적고 보여 준다. 이미 있는 것은 그대로 둔다.")
    ap.add_argument("--view-only", action="store_true", help="보기 비밀번호만 만든다 (아무도 올리거나 실행할 수 없는 웹)")
    args = ap.parse_args()
    added = {SETTINGS[role]: new_password() for role in ([VIEWER] if args.view_only else [VIEWER, ADMIN])
             if not read_setting(SETTINGS[role])}
    if added:
        raw = ENV_FILE.read_bytes() if ENV_FILE.exists() else b""
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            raise SystemExit(f"{ENV_FILE} 파일을 UTF-8로 저장한 뒤 다시 실행합니다.")
        gap = b"\n" if raw and not raw.endswith(b"\n") else b""
        fresh = not ENV_FILE.exists()
        with open(ENV_FILE, "ab") as f:
            f.write(gap + "".join(f"{name}={value}\n" for name, value in added.items()).encode("utf-8"))
        if fresh:
            os.chmod(ENV_FILE, 0o600)
    for role, label in ((VIEWER, "보기 비밀번호 (교수님께 드리는 것)"), (ADMIN, "관리 비밀번호 (올리기와 실행까지)")):
        value = read_setting(SETTINGS[role])
        print(f"{label}: {value or '없음'}")
    print(f"적어 둔 곳: {ENV_FILE}")


if __name__ == "__main__":
    main()
