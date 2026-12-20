"""
작업 감독: 차시 하나의 전체 실행(run_all.py)을 웹 서버와 따로 도는 프로세스로 띄우고 끝날 때까지 지켜본다.

웹 서버(app.py)가 이 프로그램을 띄운다. 직접 실행할 일은 없다.
웹 서버와 주고받는 것은 파일뿐이라, 웹 서버를 껐다 켜도 실행은 계속되고 다시 켠 서버가 이어서 보여 준다.

    python web/runner.py --lesson lessons/w01-2 --scripts scripts

차시 폴더의 work/web/ 에 남기는 것:
    job.json   이 실행의 상태(running → done, failed, stopped), 시작·끝 시각, 종료 코드, 2초마다 고쳐 쓰는 살아 있음 표시(beat)
    run.log    run_all.py가 화면에 찍는 내용 전체
    stop       웹 서버가 이 파일을 만들면 실행을 멈춘다 (run_all.py와 그 아래에서 도는 프로세스를 모두 끈다)

단계별 상태는 run_all.py가 work/run_all/status.json에 직접 적는다. 여기서는 그 파일을 건드리지 않는다.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BEAT = 2.0   # 살아 있음 표시를 고쳐 쓰는 간격(초)


def now():
    return datetime.now().isoformat(timespec="seconds")


def write_json(path, data):
    """다른 프로세스가 읽다 만 파일을 보지 않게, 옆에 쓴 뒤 바꿔 넣는다."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for _ in range(40):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:   # 윈도우: 웹 서버가 그 파일을 읽고 있는 순간에는 바꿔 넣지 못한다. 잠깐 뒤에 다시 한다
            time.sleep(0.05)
    os.replace(tmp, path)


def kill_tree(proc):
    """run_all.py와 그 아래에서 도는 단계 스크립트, ffmpeg까지 모두 끈다."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def main():
    ap = argparse.ArgumentParser(description="차시 하나의 전체 실행(run_all.py)을 띄우고 지켜본다. 웹 서버가 부른다.")
    ap.add_argument("--lesson", required=True, help="차시 폴더")
    ap.add_argument("--scripts", required=True, help="run_all.py가 있는 폴더")
    ap.add_argument("--video", default="lecture01.mp4", help="강의 영상 파일 이름")
    args = ap.parse_args()

    lesson = Path(args.lesson).resolve()
    web = lesson / "work" / "web"
    web.mkdir(parents=True, exist_ok=True)
    job_path, stop_path, log_path = web / "job.json", web / "stop", web / "run.log"
    # 지난 실행에서 남은 stop 표시는 웹 서버가 이 프로그램을 띄우기 전에 지운다.
    # 여기서 지우면, 뜨는 사이에 들어온 멈춤 요청까지 지워진다.

    job ={"state": "running", "pid": os.getpid(), "started": now(), "finished": None,
           "returncode": None, "beat": time.time(), "video": args.video}
    write_json(job_path, job)

    cmd = [sys.executable, "-u", str(Path(args.scripts).resolve() / "run_all.py"),
           "--lesson", str(lesson), "--video", args.video]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")   # run_all.py의 출력을 UTF-8로 받는다
    own_group = {} if os.name == "nt" else {"start_new_session": True}   # 멈출 때 아래 프로세스까지 한꺼번에 끄려고
    stopped = False
    with open(log_path, "w", encoding="utf-8") as log:
        log.write("$ " + " ".join(cmd) + "\n")
        log.flush()
        proc = subprocess.Popen(cmd, cwd=str(lesson), env=env, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, **own_group)
        beat = 0.0
        while True:
            try:
                proc.wait(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                pass
            if not stopped and stop_path.exists():
                stopped = True
                kill_tree(proc)
            if time.time() - beat >= BEAT:
                beat = job["beat"] = time.time()
                write_json(job_path, job)

    code = proc.returncode
    job.update(state="stopped" if stopped else ("done" if code == 0 else "failed"),
               finished=now(), returncode=code, beat=time.time())
    write_json(job_path, job)
    stop_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
