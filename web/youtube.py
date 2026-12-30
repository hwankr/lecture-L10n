"""
유튜브 링크의 영상을 내려받는다. (jobs.py가 쓴다)

본인이 올렸거나 영상 주인(교수님)에게 허락받은 영상에만 쓴다.
내려받는 일은 yt-dlp가 한다. 자바스크립트 실행기(node나 deno)와 ffmpeg가 함께 있어야 한다.

로그인 정보(쿠키)를 쓰지 않으므로 공개 영상과 일부 공개(링크가 있으면 보는) 영상만 받을 수 있다.
유튜브가 사람인지 확인하라고 막으면 우회하지 않고 멈춘 뒤, 유튜브 스튜디오에서 MP4로 받아 파일로 올리라고 알려 준다.
"""
import importlib.util
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
SHORT = {"youtu.be", "www.youtu.be"}
RUNTIMES = ("deno", "node")   # yt-dlp가 유튜브 화면의 스크립트를 돌릴 때 쓰는 것
MAX_HEIGHT = 720              # 시험한 강의들과 같은 크기. 더 크면 필기를 떼어 내고 옮기는 시간이 크게 는다
BY_HAND = "MP4 파일로 올려 주세요."

# yt-dlp의 오류 글에 들어 있는 말 → 화면에 보여 줄 까닭. 위에서부터 먼저 맞는 것을 쓴다
REASONS = [
    ("not a bot", "유튜브가 자동으로 받는 것을 막았습니다. " + BY_HAND),
    ("private video", "비공개 영상입니다. " + BY_HAND),
    ("confirm your age", "로그인해야 볼 수 있는 영상입니다. " + BY_HAND),
    ("members-only", "회원 전용 영상입니다. " + BY_HAND),
    ("requested format is not available", "받을 수 있는 MP4 영상이 없습니다. " + BY_HAND),
    ("http error 403", "유튜브가 내려받기를 막았습니다. 잠시 뒤에 다시 하거나 " + BY_HAND),
    ("http error 429", "유튜브가 잠시 막았습니다. 나중에 다시 해 주세요."),
    ("unavailable", "볼 수 없는 영상입니다. 링크를 확인해 주세요."),
    ("no space left", "디스크에 남은 자리가 없습니다."),
    ("getaddrinfo", "인터넷에 연결하지 못했습니다."),
    ("timed out", "유튜브가 응답하지 않습니다. 잠시 뒤에 다시 해 주세요."),
]


class Failed(Exception):
    """영상을 받지 못한 까닭 (화면에 그대로 보여 준다)."""


class Stopped(Exception):
    """사람이 받기를 그만두었다."""


def video_id(url):
    """유튜브 영상 링크에서 영상 번호를 꺼낸다. 유튜브 영상 링크가 아니면 None."""
    url = str(url or "").strip()
    if "://" not in url:
        url = "https://" + url
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme not in ("http", "https"):
        return None
    parts = [p for p in u.path.split("/") if p]
    found = ""
    if host in SHORT and parts:
        found = parts[0]
    elif host in HOSTS and parts[:1] == ["watch"]:
        found = parse_qs(u.query).get("v", [""])[0]
    elif host in HOSTS and len(parts) >= 2 and parts[0] in ("live", "embed", "shorts"):
        found = parts[1]
    return found if ID_RE.fullmatch(found) else None


def page(vid):
    """영상 번호로 만든 주소. 받은 링크를 그대로 쓰지 않아서 재생 목록이나 다른 사이트로 가지 않는다."""
    return f"https://www.youtube.com/watch?v={vid}"


def problem():
    """이 컴퓨터에서 받을 수 없으면 그 까닭. 받을 수 있으면 빈 문자열."""
    if importlib.util.find_spec("yt_dlp") is None:
        return "yt-dlp가 없습니다. pip install -r requirements.txt 로 설치합니다."
    if not any(shutil.which(r) for r in RUNTIMES):
        return "자바스크립트 실행기가 없습니다. Node.js(nodejs.org)를 설치합니다."
    if not shutil.which("ffmpeg"):
        return "ffmpeg가 없습니다."
    return ""


def reason(error):
    """yt-dlp의 오류를 화면에 보여 줄 까닭으로 바꾼다."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error)).replace("\u2019", "'").strip()
    for key, told in REASONS:
        if key in text.lower():
            return told
    return "영상을 받지 못했습니다: " + (re.sub(r"^ERROR:\s*", "", text).splitlines() or ["알 수 없는 오류"])[0][:300]


class Log:
    """yt-dlp가 찍는 줄을 파일에 남긴다."""

    def __init__(self, path):
        self.path = path

    def debug(self, line):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    info = warning = error = debug


def download(vid, folder, report, stopped):
    """영상을 folder에 받아 MP4 하나로 만들고 그 경로를 돌려준다.
    report(title=, channel=, length=, got=, total=)로 진행을 알리고, stopped()가 참이 되면 Stopped로 그만둔다.
    받다가 실패하면 받은 데까지 남겨 두어, 같은 영상을 다시 받을 때 이어서 받는다."""
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled, YoutubeDLError
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    before, last = [0], [None, 0]   # 다 받은 파일들의 크기, 지금 받는 파일과 받은 크기 (화면과 소리를 따로 받는다)

    def hook(d):
        if stopped():
            raise DownloadCancelled("그만둠")
        got = d.get("downloaded_bytes") or 0
        if d.get("filename") != last[0]:
            before[0] += last[1]
            last[0] = d.get("filename")
        last[1] = got
        report(got=before[0] + got)

    h = f"[height<={MAX_HEIGHT}]"
    options = {
        "format": f"bv*[vcodec^=avc1]{h}+ba[ext=m4a]/b[vcodec^=avc1][ext=mp4]{h}/bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]",
        "outtmpl": str(folder / "%(id)s.%(ext)s"), "merge_output_format": "mp4", "noplaylist": True, "updatetime": False,
        "js_runtimes": {r: {} for r in RUNTIMES}, "progress_hooks": [hook], "logger": Log(folder / "yt-dlp.log"),
        "noprogress": True, "no_color": True, "socket_timeout": 20, "retries": 5, "fragment_retries": 5,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(page(vid), download=False)
            if stopped():
                raise Stopped
            if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
                raise Failed("아직 끝나지 않은 생방송입니다.")
            parts = info.get("requested_formats") or [info]
            sizes = [p.get("filesize") or p.get("filesize_approx") for p in parts]
            report(title=info.get("title"), channel=info.get("channel") or info.get("uploader"), length=info.get("duration"),
                   total=int(sum(sizes)) if all(sizes) else None)
            done = ydl.process_ie_result(info, download=True)
    except DownloadCancelled:
        raise Stopped from None
    except (YoutubeDLError, OSError) as e:
        raise Failed(reason(e)) from e
    files = [Path(p["filepath"]) for p in done.get("requested_downloads") or [] if p.get("filepath")]
    if not files or not files[0].is_file():
        raise Failed("받은 영상 파일을 찾지 못했습니다.")
    return files[0]
