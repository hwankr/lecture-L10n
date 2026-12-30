"""
합본: 필기를 옮긴 영문 화면 영상에 영어 자막과 영어 음성을 입힌다.
(4/4 미팅 1번과 2번의 결과를 한 영상으로 합친다. 전사, 번역, 음성 합성은 다시 하지 않고 이미 만든 결과를 쓴다.)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\merge_all.py                                              전체
    python ..\\..\\scripts\\merge_all.py --start 980 --end 1086 --out-dir out\\check    7페이지 시작 구간만
    python ..\\..\\scripts\\merge_all.py --video out\\out_en_ink_live.mp4               짝 목록을 수업 중에 받은 필기 영상으로
    python ..\\..\\scripts\\merge_all.py --with-subs out\\out_en_ink_subs.mp4          자막을 이미 입힌 영상에 소리만 (run_all.py가 쓰는 방법)

필요한 것: out\\out_en_ink.mp4 (move_ink.py --delay 4 결과), subs\\en.srt (translate_subs.py 결과), ffmpeg,
           dub\\en.m4a, dub\\en_bg.m4a (dub.py --sound-only --bg 0.15 결과).
           예전 방식으로 만든 out\\out_en_dub.mp4, out\\out_en_dub_bg.mp4가 더 나중 것이면 거기서 소리를 가져온다
결과 (이름은 --video의 이름 뒤에 붙는다):
      out\\out_en_ink_subs.mp4      영문 화면 + 옮긴 필기 + 영어 자막. 소리는 원래 강의
      out\\out_en_ink_dub.mp4       위 화면 + 영어 음성
      out\\out_en_ink_dub_bg.mp4    위 화면 + 영어 음성 + 작게 깐 원래 강의 소리

시각: 자막과 음성은 시각을 옮기지 않고 그대로 얹는다.
      필기 영상(move_ink.py --delay 4)은 화면을 4초 뒤로 민 영상이 아니다. 원래 강의 시각 그대로이고, 옮길 자리만 4초 뒤까지 보고 정했다.
      자막(en.srt)과 영어 음성(dub.py)도 원래 강의 시각 기준이라 셋의 시각이 같다.
      실제 수업으로 치면 화면, 자막, 음성을 모두 같은 시간만큼 늦춰 내보내는 경우다.
"""
import argparse
import subprocess
import sys
from pathlib import Path

import run_all

BURN = Path(__file__).parent / "burn_subs.py"
MAX_DIFF = 1.0   # 필기 영상과 음성의 길이가 이보다(초) 다르면 같은 강의의 결과가 아니라고 본다


def duration_of(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def newest(*paths):
    """있는 것 중 가장 나중에 만든 파일. 하나도 없으면 첫 번째 이름."""
    found = [p for p in paths if Path(p).exists()]
    return max(found, key=lambda p: Path(p).stat().st_mtime) if found else paths[0]


def main():
    ap = argparse.ArgumentParser(description="필기 영상에 영어 자막과 영어 음성을 입혀 합본 만들기")
    ap.add_argument("--video", default="out/out_en_ink.mp4", help="필기를 옮긴 영문 화면 영상 (move_ink.py 결과)")
    ap.add_argument("--subs", default="subs/en.srt", help="영어 자막")
    ap.add_argument("--with-subs", default=None, help="자막을 이미 입힌 영상. 주면 자막은 입히지 않고 소리만 바꾼다")
    ap.add_argument("--dub", default=None, help="영어 음성을 가져올 파일 (기본: dub\\en.m4a 또는 out\\out_en_dub.mp4)")
    ap.add_argument("--dub-bg", default=None, help="원래 소리를 깐 영어 음성을 가져올 파일 (기본: dub\\en_bg.m4a 또는 out\\out_en_dub_bg.mp4). 없으면 건너뛴다")
    ap.add_argument("--name", default=None, help="결과 이름의 앞부분 (기본: --video의 이름)")
    ap.add_argument("--out-dir", default="out")
    ap.add_argument("--start", type=float, default=0, help="처리할 구간 시작(초)")
    ap.add_argument("--end", type=float, default=None, help="처리할 구간 끝(초). 빼면 영상 끝까지")
    args = ap.parse_args()

    args.dub = args.dub or newest("dub/en.m4a", "out/out_en_dub.mp4")
    args.dub_bg = args.dub_bg or newest("dub/en_bg.m4a", "out/out_en_dub_bg.mp4")
    for p in (args.with_subs, args.dub) if args.with_subs else (args.video, args.subs, args.dub):
        if not Path(p).exists():
            raise SystemExit(f"파일을 찾지 못했습니다: {p}")
    sounds = [(args.dub, "dub")]
    if Path(args.dub_bg).exists():
        sounds.append((args.dub_bg, "dub_bg"))
    else:
        print(f"원래 소리를 깐 음성이 없어 건너뜁니다: {args.dub_bg}")
    screen = args.with_subs or args.video
    length = duration_of(screen)
    for src, _ in sounds:
        if abs(duration_of(src) - length) > MAX_DIFF:
            raise SystemExit(f"길이가 다릅니다: {screen} {length:.1f}초, {src} {duration_of(src):.1f}초. 같은 강의의 전체 영상이어야 합니다.")

    place = run_all.place_mark(Path("."))   # 입히는 사이에 captions.json이 바뀔 수 있으므로 먼저 읽어 둔다

    # 1) 자막 입히기. 화면을 다시 만드는 것은 이 단계뿐이다
    stem = args.name or Path(args.video).stem
    out_dir = Path(args.out_dir)
    if args.with_subs:
        if args.start or args.end is not None:
            raise SystemExit("--with-subs는 영상 전체에만 쓸 수 있습니다. 구간만 만들려면 --video를 씁니다.")
        with_subs = Path(args.with_subs)
    else:
        with_subs = out_dir / f"{stem}_subs.mp4"
        cmd = [sys.executable, str(BURN), "--subs", args.subs, "--video", args.video, "--out", str(with_subs)]
        if args.start:
            cmd += ["--start", str(args.start)]
        if args.end is not None:
            cmd += ["--end", str(args.end)]
        subprocess.run(cmd, check=True)

    # 2) 소리 바꾸기. 화면은 1)의 것을 그대로 옮기고 소리만 dub.py 결과에서 가져온다
    whole = args.start == 0 and args.end is None
    for src, name in sounds:
        out = out_dir / f"{stem}_{name}.mp4"
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(with_subs)]
        if args.start:
            cmd += ["-ss", str(args.start)]
        if args.end is not None:
            cmd += ["-to", str(args.end)]
        cmd += ["-i", src, "-map", "0:v", "-map", "1:a", "-c:v", "copy"]
        cmd += ["-c:a", "copy"] if whole else ["-c:a", "aac", "-b:a", "160k"]   # 구간만 자를 때는 소리를 다시 만들어 화면과 맞춘다
        subprocess.run(cmd + [str(out)], check=True)
        print(f"결과: {out}")
    if whole and not args.with_subs and with_subs == Path("out/out_en_ink_subs.mp4"):   # run_all.py가 자막 위치가 바뀌었는지 볼 때 쓴다
        run_all.remember_place(Path("."), "ink_subs", place)


if __name__ == "__main__":
    main()
