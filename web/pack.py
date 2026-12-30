"""
끝난 차시를 다른 서버의 웹에서 볼 수 있게 zip 파일 하나로 묶는다.
처리는 이 컴퓨터에서 하고, 결과만 보기용 서버에 올릴 때 쓴다.

사용법 (프로젝트 폴더에서):
    python web\\pack.py w01-1-web                 lessons\\w01-1-web → w01-1-web.zip

서버에서는 프로젝트 폴더의 lessons에 풀면 완료된 차시로 보인다. 웹을 다시 켤 필요는 없다.
    python3 -m zipfile -e w01-1-web.zip lessons

들어가는 것: 단계마다 만든 결과 (웹이 완료로 판단하는 데 쓰는 것과 "결과 보기"에 나오는 것), 강의자료, 걸린 시간 기록과 로그
빼는 것: 한국어 원본 강의 영상 (웹에서 보여 주지 않는다), 다시 만들 때만 쓰는 중간 파일
"""
import argparse
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_all   # noqa: E402
from jobs import STEP_RESULTS, TERMS   # noqa: E402

VIDEO = "lecture01.mp4"
RECORDS = [run_all.PPTX, TERMS, "work/spec/skipped.json", "work/spec/lines.json", run_all.VIEW_MARKS, run_all.PLACE_MARKS, run_all.burn_subs.FILE, run_all.FIX_MARKS, run_all.fixes.FILE, "work/run_all/status.json", "work/run_all/*.log",
           "work/web/job.json", "work/web/run.log"]
PACKED = {".mp4", ".png", ".jpg", ".jpeg", ".pptx"}   # 이미 압축된 형식은 그대로 담는다


def files_of(lesson, steps):
    """묶을 파일들 (차시 폴더 안의 경로)."""
    patterns = list(RECORDS)
    for st in steps:
        patterns += [m + "*" if m.endswith("/") else m for m in st["makes"]]
        patterns += [pattern for pattern, _, _ in STEP_RESULTS.get(st["name"], [])]
    found = {p for pattern in patterns for p in lesson.glob(pattern) if p.is_file()}
    return sorted(p.relative_to(lesson).as_posix() for p in found)


def main():
    ap = argparse.ArgumentParser(description="끝난 차시를 다른 서버의 웹에서 볼 수 있게 zip 파일 하나로 묶는다.")
    ap.add_argument("name", help="차시 이름 (lessons 아래의 폴더 이름)")
    ap.add_argument("--lessons", default=str(ROOT / "lessons"), help="차시 폴더들이 있는 곳 (기본: 프로젝트의 lessons)")
    ap.add_argument("--out", default=None, help="zip 파일 (기본: 지금 폴더의 <이름>.zip)")
    args = ap.parse_args()

    lesson = Path(args.lessons) / args.name
    if not lesson.is_dir():
        raise SystemExit(f"차시 폴더가 없습니다: {lesson}")
    steps = run_all.steps_for(VIDEO, (lesson / TERMS).is_file(), video_only=run_all.from_video(lesson))
    todo = run_all.plan(lesson, steps, argparse.Namespace(from_=None, to=None, only=None, force=False, redo_api=False))
    if todo:
        raise SystemExit("아직 끝나지 않은 단계가 있습니다: " + ", ".join(st["name"] for st in todo))

    out = Path(args.out or f"{args.name}.zip")
    part = out.with_name(out.name + ".part")
    files = files_of(lesson, steps)
    with zipfile.ZipFile(part, "w") as z:
        for rel in files:
            kind = zipfile.ZIP_STORED if Path(rel).suffix.lower() in PACKED else zipfile.ZIP_DEFLATED
            z.write(lesson / rel, f"{args.name}/{rel}", compress_type=kind)
    part.replace(out)
    print(f"{out} ({out.stat().st_size / 2 ** 20:.0f} MB, 파일 {len(files)}개)")


if __name__ == "__main__":
    main()
