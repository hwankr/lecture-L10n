"""
강의자료(PPTX)를 슬라이드마다 그림으로 내보낸다.
build_timeline.py가 영상 화면이 몇 페이지인지 알아볼 때 쓰는 ko\\ 폴더를 만든다. (지금까지는 PowerPoint에서 손으로 내보냈다)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\export_slides.py                              slides_ko.pptx → ko\\slide_01.png, slide_02.png, ...
    python ..\\..\\scripts\\export_slides.py --src slides_en.pptx --out en  영문 강의자료 (1번 방식 compose_en.py의 입력)
    python ..\\..\\scripts\\export_slides.py --with libreoffice            PowerPoint가 있어도 LibreOffice로 내보낸다

필요한 것: 아래 둘 중 하나
    PowerPoint (윈도우)   글꼴과 수식이 원본 그대로 나온다. PowerShell로 PowerPoint를 불러 내보낸다
    LibreOffice           soffice가 PATH에 있어야 한다. PDF로 바꾼 뒤 그림으로 만든다 (pip install pymupdf, 또는 pdftoppm)
                          글꼴과 수식이 조금 다르게 그려진다. 1주 1차시에서는 23구간 모두 PowerPoint로 내보낸 것과 같은
                          페이지로 판별됐지만, 비슷한 페이지끼리의 점수 차이는 줄었다 (3·4페이지: 0.09 → 0.02)
결과: --out 폴더에 slide_01.png, ... (슬라이드 번호 순서)
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WIDTH = 2560   # 내보낼 그림의 가로 픽셀 (세로는 슬라이드 비율대로)

POWERSHELL = r"""
$ErrorActionPreference = 'Stop'
$src = $args[0]; $out = $args[1]; $width = [int]$args[2]
$app = New-Object -ComObject PowerPoint.Application
try {
    $pres = $app.Presentations.Open($src, -1, 0, 0)   # 읽기 전용, 창 없이
    try {
        $height = [int][math]::Round($width * $pres.PageSetup.SlideHeight / $pres.PageSetup.SlideWidth)
        $i = 1
        foreach ($slide in $pres.Slides) {
            $slide.Export((Join-Path $out ('slide_{0:D2}.png' -f $i)), 'PNG', $width, $height)
            $i++
        }
        Write-Output ($i - 1)
    } finally { $pres.Close() }
} finally { $app.Quit() }
"""


def with_powerpoint(src, out, width):
    """윈도우의 PowerPoint로 내보낸다."""
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        raise RuntimeError("PowerShell을 찾지 못했습니다")
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8-sig") as f:
        f.write(POWERSHELL)
        script = f.name
    try:
        done = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, str(src), str(out), str(width)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        Path(script).unlink(missing_ok=True)
    if done.returncode != 0:
        raise RuntimeError("PowerPoint로 내보내지 못했습니다: " + (done.stderr or done.stdout).strip()[-400:])


def pdf_to_images(pdf, out, width):
    """PDF의 쪽마다 그림으로 만든다. PyMuPDF가 있으면 그것으로, 없으면 pdftoppm으로."""
    try:
        import fitz   # PyMuPDF
    except ImportError:
        fitz = None
    if fitz is not None:
        doc = fitz.open(str(pdf))
        for i, page in enumerate(doc, 1):
            zoom = width / page.rect.width
            page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).save(str(out / f"slide_{i:02d}.png"))
        return
    tool = shutil.which("pdftoppm")
    if not tool:
        raise RuntimeError("PDF를 그림으로 바꿀 도구가 없습니다: pip install pymupdf")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([tool, "-png", "-scale-to-x", str(width), "-scale-to-y", "-1", str(pdf), str(Path(tmp) / "p")], check=True)
        for i, p in enumerate(sorted(Path(tmp).glob("p-*.png"), key=lambda q: int(q.stem.split("-")[-1])), 1):
            shutil.move(str(p), str(out / f"slide_{i:02d}.png"))


def with_libreoffice(src, out, width):
    """LibreOffice로 PDF를 만든 뒤 쪽마다 그림으로 바꾼다."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice(soffice)를 찾지 못했습니다")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "in.pptx"   # 한글 파일 이름에서 변환이 실패하는 경우가 있어 이름을 바꿔 넣는다
        shutil.copyfile(src, work)
        done = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(work)],
                              capture_output=True, text=True, errors="replace")
        pdf = Path(tmp) / "in.pdf"
        if done.returncode != 0 or not pdf.is_file():
            raise RuntimeError("LibreOffice로 PDF를 만들지 못했습니다: " + (done.stderr or done.stdout).strip()[-400:])
        pdf_to_images(pdf, out, width)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="slides_ko.pptx", help="강의자료 (PPTX)")
    ap.add_argument("--out", default="ko", help="그림을 둘 폴더")
    ap.add_argument("--with", dest="tool", choices=["auto", "powerpoint", "libreoffice"], default="auto",
                    help="내보낼 프로그램. auto: 윈도우면 PowerPoint를 먼저, 안 되면 LibreOffice")
    ap.add_argument("--width", type=int, default=WIDTH, help="그림의 가로 픽셀")
    args = ap.parse_args()

    src = Path(args.src).resolve()
    if not src.is_file():
        raise SystemExit(f"강의자료가 없습니다: {args.src}")
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    old = [p for p in out.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")]
    if old:   # 섞이면 페이지 번호가 겹친다. 지우지는 않고 알려 준다
        raise SystemExit(f"{args.out} 폴더에 이미 그림이 {len(old)}장 있습니다. 다른 폴더(--out)를 쓰거나 폴더를 비운 뒤 다시 실행하세요.")

    order = {"auto": (["powerpoint"] if sys.platform == "win32" else []) + ["libreoffice"],
             "powerpoint": ["powerpoint"], "libreoffice": ["libreoffice"]}[args.tool]
    errors = []
    for tool in order:
        try:
            (with_powerpoint if tool == "powerpoint" else with_libreoffice)(src, out, args.width)
            made = sorted(out.glob("slide_*.png"))
            if made:
                print(f"{tool}: 슬라이드 {len(made)}장 → {args.out}")
                return
            errors.append(f"{tool}: 그림이 만들어지지 않음")
        except Exception as e:   # noqa: BLE001
            errors.append(f"{tool}: {e}")
    raise SystemExit("슬라이드를 내보내지 못했습니다.\n  " + "\n  ".join(errors)
                     + f"\nPowerPoint에서 직접 내보내도 됩니다: 파일 > 내보내기 > 파일 형식 변경 > PNG, 모든 슬라이드 → {args.out} 폴더")


if __name__ == "__main__":
    main()
