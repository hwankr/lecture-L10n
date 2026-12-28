"""
강의자료(PPTX)를 영어로 번역하고, 영어가 길어져 생긴 넘침과 겹침을 보정한다. (1~2차 미팅의 Colab 노트북을 옮긴 것)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\translate_slides.py                      slides_ko.pptx → slides_en.pptx
    python ..\\..\\scripts\\translate_slides.py --src 원본.pptx --out 영문.pptx
    python ..\\..\\scripts\\translate_slides.py --show-input        API를 부르지 않고, 번역기에 보낼 문단만 출력
    python ..\\..\\scripts\\translate_slides.py --pairs             번역하지 않고, 원본과 번역본의 문단을 짝지어 출력 (확인용)

필요한 것: slides_ko.pptx (한국어 강의자료), pip install lxml
           API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
결과: slides_en.pptx                 영문 강의자료 (번역 + 레이아웃 보정). 레이아웃은 추정으로 고치므로 PowerPoint로 확인한다
      work\\pptx\\slides_en_raw.pptx   보정 전 번역본
      work\\pptx\\translate.csv        문단별 원문과 번역, 다시 요청한 횟수, 실패 이유
      work\\pptx\\fix.csv              레이아웃 보정 기록
      work\\pptx\\result.json          측정값 (남은 한글, 달라진 수식·이미지 수, 토큰, 걸린 시간)

하는 일: 수식·변수·코드를 표시({{M1}})로 바꿔 문단째 번역하고 원래 자리로 되돌린다. 수식, 그림, 코드는 바꾸지 않는다.
        번역은 실행할 때마다 조금 달라질 수 있다. 영문 강의자료를 PowerPoint에서 직접 고쳐도 되고,
        고친 문장은 화면 번역(screen\\make_spec.py)이 그대로 가져다 쓴다. (문단을 합치거나 나누지는 말 것)
"""
import argparse
import json
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "pptx"))

from lxml import etree   # noqa: E402

import translate_pptx as tp   # noqa: E402
import fix_layout as fl       # noqa: E402

AT_ONCE = 12                      # 동시에 번역을 요청하는 줄 수
MIN_SECONDS_BETWEEN_CALLS = 0.1   # 요청과 요청 사이에 두는 시간. 한꺼번에 몰리지 않게 조금씩 띄운다
# 노트북의 설정값 그대로
EFFORT = "medium"
MAX_TRIES = 3
MIN_BODY_PT = 12.0
MIN_LABEL_PT = 11.0


def slide_lines(path):
    """슬라이드마다 번역 대상 줄(한글이 있는 줄)을 순서대로 돌려준다: {슬라이드 번호: [(문단 번호, 줄 번호, 요소들)]}"""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        out = {}
        for index, name in enumerate(tp.part_names(names), 1):
            root = etree.fromstring(z.read(name))
            rows = []
            for pi, p in enumerate(root.xpath("//a:p[not(ancestor::mc:Fallback)]", namespaces=tp.NS)):
                for li, line in enumerate(tp.paragraph_lines(p)[0]):
                    rows.append((pi, li, line))
            out[index] = rows
    return out


def text_of(line):
    return tp.collapse("".join(tp.element_text(e) for e in line)).strip()


def paragraph_pairs(ko_path, en_path):
    """원본과 번역본을 같은 자리의 줄끼리 짝짓는다: {슬라이드 번호: [{"ko": 한국어, "en": 영어}]}
    번역은 문단과 줄바꿈 구조를 그대로 두므로 자리로 짝지을 수 있다. 구조가 달라진 슬라이드는 problems에 남긴다."""
    ko, en = slide_lines(ko_path), slide_lines(en_path)
    pairs, problems = {}, []
    if len(ko) != len(en):
        problems.append(f"슬라이드 수가 다름: 원본 {len(ko)}, 번역본 {len(en)}")
    for index in sorted(ko):
        a, b = ko[index], en.get(index, [])
        if [(pi, li) for pi, li, _ in a] != [(pi, li) for pi, li, _ in b]:
            problems.append(f"{index}쪽: 문단이나 줄바꿈 구조가 원본과 다름 (원본 {len(a)}줄, 번역본 {len(b)}줄). 이 쪽은 짝짓지 않음")
            pairs[index] = []
            continue
        rows = []
        for (_, _, x), (_, _, y) in zip(a, b):
            src = text_of(x)
            if not tp.has_hangul(src):
                continue
            dst = text_of(y)
            rows.append({"ko": src, "en": dst, "left": tp.has_hangul(dst)})
        pairs[index] = rows
    return pairs, problems


def show_input(src):
    """번역기에 보낼 문단을 출력한다 (API 호출 없음). 수식·변수는 {{M1}}, 서식이 다른 구간은 <s1>로 표시된다."""
    total = 0
    for index, rows in slide_lines(src).items():
        for _, _, line in rows:
            if not tp.has_hangul("".join(tp.element_text(e) for e in line)):
                continue
            holder = etree.Element(tp.A + "p")
            for e in line:
                holder.append(etree.fromstring(etree.tostring(e)))
            masked = tp.mask_paragraph(holder)[0]
            total += 1
            print(f"{index}쪽 | {masked}")
    print(f"\n번역할 문단 {total}개")


def translate(src, out, call, work, glossary=None, fix=True, progress=print, info=None):
    """src를 번역해 out으로 저장한다. call은 번역기 함수 (translate_pptx.claude_translator 등)."""
    src, out, work = Path(src), Path(out), Path(work)
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = work / (out.stem + "_raw.pptx")
    if out.is_file():   # 이미 있는 영문 강의자료(사람이 고쳤을 수 있다)는 지우지 않고 옮겨 둔다
        keep = work / f"{out.stem}_before_{datetime.now():%Y%m%d_%H%M%S}.pptx"
        shutil.copyfile(out, keep)
        progress(f"이전 {out.name} → {keep}")
    result, rows = tp.translate_pptx(str(src), str(raw), call, glossary=glossary, csv_path=str(work / "translate.csv"),
                                     progress=progress, max_tries=MAX_TRIES, at_once=AT_ONCE)
    result.update(dict(getattr(call, "usage", {})), **getattr(call, "info", {}))
    result.update(source=src.name, output=out.name, use_glossary=bool(glossary), **(info or {}))
    fixed = False
    if fix:
        progress("레이아웃 보정")
        try:
            report, fixes, before, after = fl.fix_layout(str(src), str(raw), str(out), csv_path=str(work / "fix.csv"),
                                                         remove_empty_math=True, hide_proofing=True,
                                                         min_body_pt=MIN_BODY_PT, min_label_pt=MIN_LABEL_PT)
            result["layout"] = report
            result["layout_check"] = [r for r in fixes if r["status"] != "보정"]
            result["layout_remaining"] = [list(i) for i in after]
            fixed = True
        except Exception as error:   # noqa: BLE001  보정이 실패해도 번역본은 남긴다
            result["layout_error"] = repr(error)
            progress(f"레이아웃 보정 실패, 보정 전 번역본을 그대로 씀: {error}")
    if not fixed:
        shutil.copyfile(raw, out)
    (work / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result, rows


def report(result):
    print("\n=== 측정값")
    print("  문단:", result.get("paragraphs", 0), "/ 실패(원문 유지):", result.get("failed_paragraphs", 0), "/ 재요청:", result.get("model_retries", 0))
    print("  남은 한글: %d / %d (%.2f%%)" % (result.get("hangul_after", 0), result.get("hangul_before", 0), result["hangul_remaining_pct"]))
    print("  달라진 수식: %d / %d" % (result.get("math_changed", 0), result.get("math_total", 0)))
    print("  달라진 이미지: %d / %d" % (result.get("media_changed", 0), result.get("media_total", 0)))
    print("  토큰: 입력 %d, 출력 %d" % (result.get("input_tokens", 0), result.get("output_tokens", 0)))
    print("  걸린 시간: %d초 (번역)" % result["seconds"])
    layout = result.get("layout")
    if layout:
        print("  레이아웃 예상 문제 슬라이드: %d → %d / %d" % (layout["slides_with_issues_before"], layout["slides_with_issues_after"], layout["slides"]))
        for row in result["layout_check"]:
            print("    확인 필요 %d쪽 %s: %s %s" % (row["slide"], row["shape"], row["action"], row["detail"]))
        for slide, shape, what, detail in result["layout_remaining"]:
            print("    남은 문제 %d쪽 %s: %s %s" % (slide, shape, what, detail))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="slides_ko.pptx", help="한국어 강의자료")
    ap.add_argument("--out", default="slides_en.pptx", help="영문 강의자료 (결과)")
    ap.add_argument("--work", default="work/pptx", help="보정 전 번역본과 기록을 두는 폴더")
    ap.add_argument("--model", default="claude-opus-5-5", help="claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5(기본)")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=EFFORT, help="모델이 생각하는 양")
    ap.add_argument("--glossary", default=None, help="용어집 JSON 파일 ({\"확률 변수\": \"random variable\", ...}). 주면 그 용어를 번역에 강제한다")
    ap.add_argument("--no-fix", action="store_true", help="레이아웃 보정을 하지 않는다")
    ap.add_argument("--show-input", action="store_true", help="API를 부르지 않고, 번역기에 보낼 문단만 출력")
    ap.add_argument("--pairs", action="store_true", help="번역하지 않고, --src와 --out의 문단을 짝지어 출력")
    args = ap.parse_args()

    if not Path(args.src).is_file():
        raise SystemExit(f"강의자료가 없습니다: {args.src}")
    if args.show_input:
        show_input(args.src); return
    if args.pairs:
        if not Path(args.out).is_file():
            raise SystemExit(f"번역본이 없습니다: {args.out}")
        pairs, problems = paragraph_pairs(args.src, args.out)
        for index, rows in pairs.items():
            for r in rows:
                print(f"{index}쪽 | {r['ko']}\n      → {r['en']}" + ("   [한글이 남음]" if r["left"] else ""))
        for q in problems:
            print("[확인] " + q)
        print(f"\n짝 {sum(len(r) for r in pairs.values())}개")
        return

    from apikey import require_key
    glossary = json.load(open(args.glossary, encoding="utf-8")) if args.glossary else None
    call = tp.claude_translator(require_key(), args.model, effort=args.effort, min_interval=MIN_SECONDS_BETWEEN_CALLS)
    reply = call([{"role": "user", "content": "Translate to English. Output only the translation: 안녕하세요"}], 0.0)
    print(f"연결 확인 {args.model}: {reply}")
    result, _ = translate(args.src, args.out, call, args.work, glossary=glossary, fix=not args.no_fix, info={"model": args.model})
    report(result)
    print(f"\n결과: {args.out} (보정 전: {Path(args.work) / (Path(args.out).stem + '_raw.pptx')})")
    if result.get("failed_paragraphs"):
        print("번역하지 못해 원문이 남은 문단이 있습니다. work/pptx/translate.csv의 status가 failed인 줄을 확인하세요.")


if __name__ == "__main__":
    main()
