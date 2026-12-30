"""
자막 파일(.srt)을 영상에 입혀 새 영상을 만든다. 자막이 화면에 그려지므로 어떤 재생기에서도 보인다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\burn_subs.py --subs subs\\en.srt --video runs\\rt_prepared\\out.mp4 --out out\\out_en_subs.mp4
    python ..\\..\\scripts\\burn_subs.py --subs subs\\en.srt --end 120 --out out\\check_en_subs.mp4          처음 2분만
    python ..\\..\\scripts\\burn_subs.py --subs subs\\ko.srt --font "Malgun Gothic" --out out\\out_ko_subs.mp4   한국어 자막
    python ..\\..\\scripts\\burn_subs.py --place top --end 120 --out out\\check_top.mp4                         위에 놓아 보기

필요한 것: 자막 파일, 영상, ffmpeg
결과: --out으로 정한 영상 (기본 out\\out_subs.mp4). 음성은 그대로 둔다.

자막 위치: 차시 폴더의 captions.json을 따른다 (웹의 "자막 위치"가 적는다. 없으면 화면 아래). --place, --margin을 주면 그것을 쓴다.
    {"place": "bottom", "margin": 22}
    place    bottom 화면 아래, top 화면 위, outside 영상 밖 (영상 아래에 검은 띠를 붙이고 거기에 놓는다. 영상의 세로가 그만큼 길어진다)
    margin   화면 끝에서 띄우는 거리 (세로 720 화면 기준). outside에서는 쓰지 않는다
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

SIZE = 30      # 글자 크기 (세로 720 화면 기준, 화면 크기에 맞춰 늘어난다)
MARGIN = 22    # 화면 끝에서 띄우는 거리 (세로 720 화면 기준)
BAND_GAP = 18  # 영상 밖에 놓을 때, 띠 안에서 자막 두 줄의 위아래에 두는 거리 (세로 720 화면 기준)

FILE = "captions.json"
DEFAULT = {"place": "bottom", "margin": MARGIN}
ALIGN = {"bottom": 2, "top": 8, "outside": 2}     # ASS의 자리 번호 (2 아래 가운데, 8 위 가운데)
MOST = 330     # 띄우는 거리의 한도. 이만큼 띄우면 자막 두 줄이 화면 한가운데에 온다

ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,0,{align},40,40,{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def problem(path):
    """captions.json이 쓸 수 있는 것인지. 돌려주는 값: 틀린 점 (없으면 빈 글)"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))      # 메모장이나 PowerShell이 앞에 붙이는 표시(BOM)는 괜찮다
    except (OSError, ValueError) as e:
        return f"JSON 형식이 틀림 ({e})"
    if not isinstance(data, dict): return "{ }로 감싼 값이 아님"
    data = {**DEFAULT, **data}
    if data["place"] not in list(ALIGN): return f"place는 {', '.join(ALIGN)} 가운데 하나여야 함"
    if type(data["margin"]) not in (int, float) or not 0 <= data["margin"] <= MOST: return f"margin은 0~{MOST}이어야 함"
    return ""


def load(folder="."):
    """차시 폴더의 captions.json. 없으면 화면 아래. 손으로 고치다 틀린 파일이면 다른 위치에 입히지 않고 멈춘다."""
    path = Path(folder) / FILE
    if not path.is_file(): return dict(DEFAULT)
    why = problem(path)
    if why: raise SystemExit(f"{path}을 읽을 수 없습니다: {why}. 고치거나 지우세요 (지우면 화면 아래).")
    data = {**DEFAULT, **json.loads(path.read_text(encoding="utf-8-sig"))}
    return {k: data[k] for k in DEFAULT}


def to_sec(stamp):
    h, m, s, ms = map(int, re.split(r"[:,.]", stamp.strip()))
    return h * 3600 + m * 60 + s + ms / 1000


def read_srt(path):
    """srt를 읽어 (시작 초, 끝 초, 글) 목록으로 돌려준다."""
    cues = []
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        at = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if at is None or at + 1 >= len(lines):
            continue
        start, end = lines[at].split("-->")
        cues.append((to_sec(start), to_sec(end), "\n".join(lines[at + 1:])))
    return cues


def ass_time(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs % 360000 // 6000:02d}:{cs % 6000 // 100:02d}.{cs % 100:02d}"


def band_of(height, size=SIZE):
    """영상 밖에 놓을 때 영상 아래에 붙이는 띠의 높이 (픽셀). 자막 두 줄이 들어간다. 영상 크기는 짝수여야 한다."""
    return 2 * round((2 * size + 2 * BAND_GAP) * height / 720 / 2)


def write_ass(cues, path, width, height, font, size, place, margin, start, end):
    """자막을 ASS 형식으로 쓰고 (자막 수, 영상에 입힐 때 쓸 ffmpeg 필터)를 돌려준다. width, height는 띠를 붙이기 전의 영상 크기다.
    구간만 만들 때는 영상이 0초부터 다시 시작하므로 자막 시각도 그만큼 당긴다."""
    scale = height / 720
    band = band_of(height, size) if place == "outside" else 0
    text = ASS_HEAD.format(w=width, h=height + band, font=font, size=round(size * scale), align=ALIGN[place],
                           margin=round((BAND_GAP if band else margin) * scale))
    kept = 0
    for s, e, body in cues:
        if e <= start or (end is not None and s >= end):
            continue
        s, e = max(s, start) - start, (min(e, end) if end is not None else e) - start
        body = body.replace("{", "(").replace("}", ")").replace("\n", "\\N")   # { }는 ASS에서 명령으로 읽힌다
        text += f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{body}\n"
        kept += 1
    Path(path).write_text(text, encoding="utf-8")
    return kept, (f"pad=iw:ih+{band}:0:0:black," if band else "") + f"ass={path}"


def video_size(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout
    w, h = out.strip().split(",")[:2]
    return int(w), int(h)


def main():
    ap = argparse.ArgumentParser(description="자막을 영상에 입히기")
    ap.add_argument("--subs", default="subs/en.srt", help="자막 파일 (.srt)")
    ap.add_argument("--video", default="lecture01.mp4", help="자막을 입힐 영상 (영문 화면 영상은 runs\\rt_prepared\\out.mp4)")
    ap.add_argument("--out", default="out/out_subs.mp4")
    ap.add_argument("--start", type=float, default=0, help="처리할 구간 시작(초)")
    ap.add_argument("--end", type=float, default=None, help="처리할 구간 끝(초). 빼면 영상 끝까지")
    ap.add_argument("--font", default="Arial", help="글꼴 이름. 한국어 자막은 \"Malgun Gothic\"")
    ap.add_argument("--size", type=float, default=SIZE, help="글자 크기 (세로 720 화면 기준)")
    ap.add_argument("--place", choices=list(ALIGN), default=None, help=f"자막 위치: bottom 아래, top 위, outside 영상 밖 (기본: {FILE}, 없으면 bottom)")
    ap.add_argument("--margin", type=float, default=None, help=f"화면 끝에서 띄우는 거리 (세로 720 화면 기준. 기본: {FILE}, 파일이 없거나 --place가 그 파일과 다르면 {MARGIN})")
    args = ap.parse_args()

    for p in (args.subs, args.video):
        if not Path(p).exists():
            raise SystemExit(f"파일을 찾지 못했습니다: {p}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path("work").mkdir(exist_ok=True)
    # ffmpeg 필터에는 드라이브 문자(C:)가 없는 상대 경로를 넘긴다. 이름은 결과마다 다르게 해서 동시에 돌려도 섞이지 않게 한다
    ass = f"work/subs_burn_{re.sub(r'[^A-Za-z0-9_-]', '_', Path(args.out).stem)}.ass"

    spot = load()
    if args.place not in (None, spot["place"]):   # 다른 위치에서 띄우던 거리는 쓰지 않는다
        spot = dict(DEFAULT, place=args.place)
    margin = spot["margin"] if args.margin is None else args.margin
    width, height = video_size(args.video)
    kept, look = write_ass(read_srt(args.subs), ass, width, height, args.font, args.size, spot["place"], margin, args.start, args.end)
    print(f"자막 {kept}개를 입히는 중: {args.video} → {args.out}")

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-stats"]
    if args.start:
        cmd += ["-ss", str(args.start)]
    if args.end is not None:
        cmd += ["-to", str(args.end)]
    whole = args.start == 0 and args.end is None
    cmd += ["-i", args.video, "-vf", look, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    cmd += ["-c:a", "copy"] if whole else ["-c:a", "aac", "-b:a", "160k"]   # 구간만 자를 때는 음성도 다시 만들어 영상과 맞춘다
    subprocess.run(cmd + [args.out], check=True)
    print(f"결과: {args.out}")


if __name__ == "__main__":
    main()
