"""
웹 틀: 강의 영상(과 있으면 한국어 강의자료)을 올리면 전체 실행(run_all.py)을 돌리고, 진행 상태와 결과를 보여 준다.

사용법 (프로젝트 폴더에서):
    python web\\app.py                  http://127.0.0.1:8000 을 브라우저로 연다
    python web\\app.py --port 8080
    python web\\app.py --demo           실제 단계 대신 몇 초짜리 가짜 단계로 화면만 돌려 본다 (API 키, 요금, 설치 필요 없음)
    python web\\app.py --host 0.0.0.0   다른 컴퓨터에서도 연다. 비밀번호가 있어야 켜진다 (auth.py)
    python web\\app.py --login          이 컴퓨터에서만 듣되 로그인을 쓴다 (터널로 밖에 보여 줄 때)

하는 일:
    - 새 차시: 이름을 정하고 영상(MP4)과 강의자료(PPTX)를 올리면 lessons\\<이름> 폴더에 lecture01.mp4, slides_ko.pptx로 저장한다.
      강의자료는 없어도 된다. 그러면 영상 화면을 읽어 강의자료까지 만든다.
      영상 파일 대신 유튜브 링크를 넣으면 서버가 영상을 받아 온다. 본인이 올렸거나 허락받은 영상에만 쓴다 (youtube.py).
    - 화면 영역과 펜 색: 영상에서 찾은 슬라이드 영역, 교수 화면에 가린 곳, 펜 색을 그림 위에 보여 주고 고칠 수 있게 한다 (view.json).
    - 자막 위치: 영상의 한 장면 위에서 자막을 놓을 곳을 고른다 (captions.json).
    - 확인할 곳: 잘못 옮겼을 수 있는 필기와 번역이 불확실한 자막만 모아 보여 주고, 원본과 나란히 보며 바로 고친다 (fixes.json).
    - 실행: python scripts\\run_all.py --lesson <폴더> 를 따로 도는 프로세스로 띄운다 (runner.py). 한 번에 한 차시만 돌고 나머지는 줄을 선다.
    - 진행 상태: run_all.py가 적는 work\\run_all\\status.json과 단계별 로그를 읽어 보여 준다.
    - 결과: 영문 강의자료와 합본 영상을 화면에서 보고 내려받는다. 단계마다 만든 중간 결과도 펼쳐 볼 수 있다.

주소:
    GET  /api/me                              지금 할 수 있는 것 {"role": "admin" 또는 "viewer", "login": 로그인을 쓰는지}
    POST /api/login                           로그인 {"password": "..."}
    POST /api/logout                          로그아웃
    GET  /api/lessons                         차시 목록과 상태
    POST /api/lessons                         새 차시 폴더 만들기 {"name": "w01-2"}. "link"를 함께 주면 폴더를 만들기 전에 받을 수 있는 링크인지 본다
    GET  /api/lessons/<이름>                   차시 하나의 상태 (단계, 입력, 결과, 로그 끝부분)
    PUT  /api/lessons/<이름>/inputs/<종류>      입력 올리기. 종류는 video, slides, terms. 본문이 파일 내용 그대로다
    POST /api/lessons/<이름>/link              유튜브 영상 받기 {"url": "...", "run": 다 받은 뒤 바로 실행할지}
    POST /api/lessons/<이름>/run               실행 (대기 줄에 넣기). 멈췄거나 실패한 차시는 그 단계부터 이어서 한다
    POST /api/lessons/<이름>/stop              멈추기 (대기 중이면 줄에서 빼기, 영상을 받는 중이면 그만두기)
    POST /api/lessons/<이름>/screen            화면 영역과 펜 색 저장 {"slide": [x, y, 너비, 높이], "cover": [[...], ...], "pens": [{"color": [R, G, B]}, ...]}
    POST /api/lessons/<이름>/captions          자막 위치 저장 {"place": "bottom" | "top" | "outside", "margin": 띄우는 거리, "run": 바뀌었으면 바로 다시 만들지}
    GET  /api/lessons/<이름>/frame?t=<초>      영상의 한 장면 (영역과 펜 색을 고칠 때). &made=1이면 자막을 입히기 전의 영문 화면 영상에서 (자막 위치를 고를 때)
    GET  /api/lessons/<이름>/check             확인할 곳 전부 (획과 영어 낱말의 자리, 불확실한 자막, 고친 것)
    POST /api/lessons/<이름>/check             고치기 {"marks": [{"id", "do": "move" | "keep" | "hide" | "ok" | null, "words": [낱말 번호]}]} 또는 {"line": 문장 번호, "do": "text" | "ok" | null, "en"}
    POST /api/lessons/<이름>/check/apply       고친 것을 넣어 다시 만들기 (바뀐 구간만). 목록이 없는 예전 차시면 필기부터 다시 만든다
    GET  /api/lessons/<이름>/check/picture?page=&t=&v=   한 순간의 원본과 고친 결과를 위아래로 붙인 그림
    GET  /api/lessons/<이름>/sound?from=&to=   강의의 한 부분의 원래 소리
    GET  /api/lessons/<이름>/logs/<단계|run>    단계별 로그, 전체 실행 로그
    GET  /api/lessons/<이름>/steps/<단계>       그 단계가 만든 결과 파일 목록 (끝난 단계만)
    GET  /api/lessons/<이름>/files/<경로>       결과 파일 (?download=1 이면 내려받기)

기본으로 이 컴퓨터(127.0.0.1)에서만 열리고 로그인이 없다. --host로 밖에 열거나 --login을 붙이면 로그인을 해야 쓸 수 있다.
보기 비밀번호로 들어온 사람(viewer)은 GET 요청만 되고, 로그와 입력이 빠진 차시는 볼 수 없다.
"""
import argparse
import re
import sys
from pathlib import Path

from flask import Flask, Response, abort, g, jsonify, request, send_file, session
from werkzeug.exceptions import ClientDisconnected

import auth
from jobs import Jobs, Refused, read_bytes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
MARK = "l10n-web"   # 상태를 바꾸는 요청에 화면이 붙이는 머리말 값
OPEN = {"index", "static", "sign_in"}   # 로그인하기 전에도 되는 것 (index는 로그인 화면을 준다)
THREADS = 32        # 밖에 열 때 한꺼번에 처리하는 요청 수. 영상을 보는 동안 하나씩 차지한다
STALL = 60          # 이만큼(초) 주고받는 것이 없으면 연결을 끊는다. 멈춰 둔 영상은 다시 틀 때 브라우저가 이어서 받는다


def for_viewer(view):
    """보기만 하는 사람에게는 로그와 실행 전 점검 내용(서버의 폴더 경로가 들어 있다)을 빼고 준다."""
    view.update(problems=[], log=None, has_run_log=False, editable=False, screen=None, captions=None, check=None, link=None)
    for step in view["steps"]:
        step["log"] = False
    return view


def create_app(jobs, login=None, demo=False):
    """login: 로그인 (auth.Auth). None이면 로그인 없이 이 컴퓨터에서 연 것만 받는다."""
    app = Flask(__name__, static_folder=str(HERE / "static"), static_url_path="/static")
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0   # 화면 파일을 고치면 새로 고침만으로 보이게
    app.json.ensure_ascii = False
    if login:
        login.attach(app)

    @app.before_request
    def guard():
        reading = request.method in ("GET", "HEAD")
        # 다른 웹 페이지가 사용자 브라우저를 통해 이 서버에 실행을 시키지 못하게 한다.
        if not login and re.sub(r":\d+$", "", request.host) not in LOCAL_HOSTS:
            abort(403)
        if not reading and request.headers.get("X-Requested-With") != MARK:
            abort(403)
        g.role = login.role() if login else auth.ADMIN
        if request.endpoint in OPEN:
            return
        if g.role is None:
            raise Refused("로그인이 필요합니다.", 401)
        if g.role != auth.ADMIN and (request.endpoint in ("log", "frame", "check", "picture", "sound") or not reading and request.endpoint != "logout"):
            raise Refused("보기 비밀번호로는 할 수 없는 일입니다.", 403)

    @app.after_request
    def finish(response):
        # 받지 않기로 한 올리기도 본문은 흘려보낸다. 남겨 두면 서버가 그것을 한꺼번에 메모리로 읽는다 (cheroot).
        try:
            while request.stream.read(1 << 20):
                pass
        except (OSError, ClientDisconnected):
            pass
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.errorhandler(Refused)
    def refused(e):
        return jsonify(error=str(e), **e.extra), e.code

    @app.get("/")
    def index():
        return app.send_static_file("index.html" if g.role else "login.html")

    @app.get("/api/me")
    def me():
        return jsonify(role=g.role, login=bool(login))

    @app.post("/api/login")
    def sign_in():
        if not login:
            raise Refused("로그인을 쓰지 않습니다.", 404)
        if (request.content_length or 0) > 10_000:
            abort(400)
        data = request.get_json(silent=True)
        role = login.login(str(data.get("password", "")) if isinstance(data, dict) else "")
        if role == "wait":
            raise Refused("틀린 비밀번호가 너무 많이 들어왔습니다. 10분쯤 뒤에 다시 해 주세요.", 429)
        if role is None:
            raise Refused("비밀번호가 맞지 않습니다.", 403)
        return jsonify(role=role)

    @app.post("/api/logout")
    def logout():
        if login:
            session.clear()
        return jsonify(ok=True)

    @app.get("/api/lessons")
    def lessons():
        found = jobs.summaries()
        if g.role != auth.ADMIN:   # 볼 것이 없는 차시와 서버의 폴더 경로는 뺀다
            return jsonify(lessons=[x for x in found if x["state"] not in ("need_input", "fetching", "error")], folder="", demo=demo)
        return jsonify(lessons=found, folder=str(jobs.lessons), demo=demo)

    @app.post("/api/lessons")
    def create():
        data = request.get_json(silent=True)
        data = data if isinstance(data, dict) else {}
        name = data.get("name", "")
        if data.get("link"):   # 폴더부터 만들면 받을 수 없는 링크일 때 빈 차시가 남는다
            jobs.check_link(data["link"])
        jobs.create(name)
        return jsonify(name=name), 201

    @app.get("/api/lessons/<name>")
    def lesson(name):
        view = jobs.view(name)
        return jsonify(view if g.role == auth.ADMIN else for_viewer(view))

    @app.put("/api/lessons/<name>/inputs/<kind>")
    def put_input(name, kind):
        return jsonify(size=jobs.save_input(name, kind, request.stream))

    @app.post("/api/lessons/<name>/link")
    def link(name):
        data = request.get_json(silent=True)
        data = data if isinstance(data, dict) else {}
        jobs.fetch(name, data.get("url"), data.get("run"))
        return jsonify(jobs.view(name))

    @app.post("/api/lessons/<name>/run")
    def run(name):
        jobs.enqueue(name)
        return jsonify(jobs.view(name))

    @app.post("/api/lessons/<name>/stop")
    def stop(name):
        jobs.stop(name)
        return jsonify(jobs.view(name))

    @app.post("/api/lessons/<name>/screen")
    def screen(name):
        data = request.get_json(silent=True)
        jobs.save_screen(name, data if isinstance(data, dict) else {})
        return jsonify(jobs.view(name))

    @app.post("/api/lessons/<name>/captions")
    def captions(name):
        data = request.get_json(silent=True)
        data = data if isinstance(data, dict) else {}
        if jobs.save_captions(name, data) and data.get("run"):
            jobs.enqueue(name)
        return jsonify(jobs.view(name))

    @app.get("/api/lessons/<name>/frame")
    def frame(name):
        return Response(jobs.frame(name, request.args.get("t", 0.0, type=float), "made" in request.args), content_type="image/jpeg")

    @app.get("/api/lessons/<name>/check")
    def check(name):
        return jsonify(jobs.check_list(name))

    @app.post("/api/lessons/<name>/check")
    def fix(name):
        data = request.get_json(silent=True)
        return jsonify(jobs.save_fix(name, data if isinstance(data, dict) else {}))

    @app.post("/api/lessons/<name>/check/apply")
    def apply(name):
        jobs.apply_fixes(name)
        return jsonify(jobs.view(name))

    @app.get("/api/lessons/<name>/check/picture")
    def picture(name):
        image, fits = jobs.check_picture(name, request.args.get("page", 0, type=int), request.args.get("t", 0.0, type=float), request.args.get("v", ""))
        got = Response(image, content_type="image/jpeg")
        got.headers["Cache-Control"] = "private, max-age=3600" if fits else "no-store"      # 주소의 v가 지금 상태의 표시일 때만 남긴다. 고치거나 다시 만들면 v가 바뀐다
        return got

    @app.get("/api/lessons/<name>/sound")
    def sound(name):
        return Response(jobs.sound(name, request.args.get("from", 0.0, type=float), request.args.get("to", 0.0, type=float)), content_type="audio/mpeg")

    @app.get("/api/lessons/<name>/logs/<which>")
    def log(name, which):
        return Response(read_bytes(jobs.log_path(name, which)), content_type="text/plain; charset=utf-8")

    @app.get("/api/lessons/<name>/steps/<step>")
    def step_results(name, step):
        return jsonify(groups=jobs.step_results(name, step))

    @app.get("/api/lessons/<name>/files/<path:rel>")
    def output(name, rel):
        path = jobs.output_path(name, rel)
        return send_file(path, conditional=True, as_attachment="download" in request.args,
                         download_name=f"{name}_{path.name}")

    return app


def serve(app, host, port):
    """밖에 열 때 쓰는 서버. Flask에 딸린 서버(app.run)는 개발용이라 이 컴퓨터에서만 열 때 쓴다."""
    from cheroot.wsgi import Server
    server = Server((host, port), app, numthreads=THREADS, request_queue_size=64, timeout=STALL)
    try:
        server.start()
    except KeyboardInterrupt:
        server.stop()


def main():
    ap = argparse.ArgumentParser(description="강의 영상(과 강의자료)을 올리면 전체 실행을 돌리고 진행 상태와 결과를 보여 주는 웹 틀.")
    ap.add_argument("--host", default="127.0.0.1", help="듣는 주소 (기본 127.0.0.1: 이 컴퓨터에서만 열린다). 0.0.0.0이면 다른 컴퓨터에서도 열리고 로그인을 쓴다")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--lessons", default=None, help="차시 폴더들을 두는 곳 (기본: 프로젝트의 lessons)")
    ap.add_argument("--scripts", default=None, help="run_all.py가 있는 폴더 (기본: 프로젝트의 scripts)")
    ap.add_argument("--login", action="store_true",
                    help="이 컴퓨터에서만 열 때도 로그인을 쓴다. 터널로 밖에 보여 줄 때 붙인다 (--host로 밖에 열면 늘 쓴다)")
    ap.add_argument("--view-only", action="store_true", help="보기 비밀번호만 받는다. 아무도 올리거나 실행할 수 없다")
    ap.add_argument("--demo", action="store_true",
                    help="실제 단계 대신 몇 초짜리 가짜 단계로 돌린다. 차시는 web\\demo\\lessons에 따로 둔다")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):   # 윈도우 콘솔이 못 그리는 글자가 있어도 멈추지 않게
        try:
            stream.reconfigure(errors="replace")
        except Exception:   # noqa: BLE001
            pass

    scripts = Path(args.scripts) if args.scripts else (HERE / "demo" if args.demo else ROOT / "scripts")
    lessons = Path(args.lessons) if args.lessons else (HERE / "demo" / "lessons" if args.demo else ROOT / "lessons")
    outside = args.host not in ("127.0.0.1", "localhost", "::1")
    login = auth.load(args.view_only) if outside or args.login or args.view_only else None
    jobs = Jobs(lessons, scripts)
    jobs.start()
    app = create_app(jobs, login=login, demo=args.demo)

    shown = "localhost" if args.host in ("0.0.0.0", "::") else args.host
    print(f"강의 현지화 웹: http://{shown}:{args.port}")
    print(f"차시 폴더: {jobs.lessons}")
    if args.demo:
        print("시험 모드: 실제 단계 대신 가짜 단계를 돌린다 (결과 파일은 올린 파일의 사본).")
    if login and auth.ADMIN not in login.passwords:
        print("보기 전용: 아무도 올리거나 실행할 수 없다.")
    print("끄려면 Ctrl+C. 돌고 있는 실행은 서버를 꺼도 계속되고, 다시 켜면 이어서 보인다.\n", flush=True)
    if login:
        serve(app, args.host, args.port)
    else:
        app.run(host=args.host, port=args.port, threaded=True, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
