"""
자막 파일(.srt)을 영상에 입혀 새 영상을 만든다. 자막이 화면에 그려지므로 어떤 재생기에서도 보인다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\burn_subs.py --subs subs\\en.srt --video runs\\rt_prepared\\out.mp4 --out out\\out_en_subs.mp4
    python ..\\..\\scripts\\burn_subs.py --subs subs\\en.srt --end 120 --out out\\check_en_subs.mp4          처음 2분만
    python ..\\..\\scripts\\burn_subs.py --subs subs\\ko.srt --font "Malgun Gothic" --out out\\out_ko_subs.mp4   한국어 자막

필요한 것: 자막 파일, 영상, ffmpeg
결과: --out으로 정한 영상 (기본 out\\out_subs.mp4). 음성은 그대로 둔다.
      자막은 화면 아래 가운데에 놓인다. 이 강의 영상은 슬라이드 아래에 검은 띠가 있어 슬라이드를 가리지 않는다.
"""
import argparse
import re
import subprocess
from pathlib import Path

SIZE = 30      # 글자 크기 (세로 720 화면 기준, 화면 크기에 맞춰 늘어난다)
MARGIN = 22    # 화면 아래에서 띄우는 거리 (세로 720 화면 기준)

ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,0,2,40,40,{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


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


def write_ass(cues, path, width, height, font, size, margin, start, end):
    """자막을 ASS 형식으로 쓴다. 구간만 만들 때는 영상이 0초부터 다시 시작하므로 자막 시각도 그만큼 당긴다."""
    scale = height / 720
    text = ASS_HEAD.format(w=width, h=height, font=font, size=round(size * scale), margin=round(margin * scale))
    kept = 0
    for s, e, body in cues:
        if e <= start or (end is not None and s >= end):
            continue
        s, e = max(s, start) - start, (min(e, end) if end is not None else e) - start
        body = body.replace("{", "(").replace("}", ")").replace("\n", "\\N")   # { }는 ASS에서 명령으로 읽힌다
        text += f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{body}\n"
        kept += 1
    Path(path).write_text(text, encoding="utf-8")
    return kept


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
    ap.add_argument("--margin", type=float, default=MARGIN, help="화면 아래에서 띄우는 거리 (세로 720 화면 기준)")
    args = ap.parse_args()

    for p in (args.subs, args.video):
        if not Path(p).exists():
            raise SystemExit(f"파일을 찾지 못했습니다: {p}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path("work").mkdir(exist_ok=True)
    # ffmpeg 필터에는 드라이브 문자(C:)가 없는 상대 경로를 넘긴다. 이름은 결과마다 다르게 해서 동시에 돌려도 섞이지 않게 한다
    ass = f"work/subs_burn_{re.sub(r'[^A-Za-z0-9_-]', '_', Path(args.out).stem)}.ass"

    width, height = video_size(args.video)
    kept = write_ass(read_srt(args.subs), ass, width, height, args.font, args.size, args.margin, args.start, args.end)
    print(f"자막 {kept}개를 입히는 중: {args.video} → {args.out}")

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-stats"]
    if args.start:
        cmd += ["-ss", str(args.start)]
    if args.end is not None:
        cmd += ["-to", str(args.end)]
    whole = args.start == 0 and args.end is None
    cmd += ["-i", args.video, "-vf", f"ass={ass}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    cmd += ["-c:a", "copy"] if whole else ["-c:a", "aac", "-b:a", "160k"]   # 구간만 자를 때는 음성도 다시 만들어 영상과 맞춘다
    subprocess.run(cmd + [args.out], check=True)
    print(f"결과: {args.out}")


if __name__ == "__main__":
    main()
