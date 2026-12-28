"""
2번 과제 1단계: 페이지 이미지에서 글자 줄의 위치를 찾는다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\screen\\detect_lines.py pages lines            모든 페이지
    python ..\\..\\scripts\\screen\\detect_lines.py pages lines page_05    고른 페이지만

필요한 것: Tesseract OCR (한국어 kor 데이터 포함), pages\\ (extract_pages.py 결과)
결과: lines\\page_XX.json (줄마다 위치, 인식된 글자, 한글 포함 여부)
"""
import csv, io, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2

SCALE = 3
HANGUL = re.compile(r"[가-힣]")
TEXTY = re.compile(r"[0-9A-Za-z가-힣(\[]")
AT_ONCE = max(1, (os.cpu_count() or 2) // 2)   # 동시에 읽을 페이지 수
ONE_CORE = dict(os.environ, OMP_THREAD_LIMIT="1")   # 여러 페이지를 동시에 읽으므로 글자 인식 하나는 코어 하나만 쓴다

def tess_lines(png, psm):
    out = subprocess.run(["tesseract", png, "-", "-l", "kor+eng", "--psm", psm, "tsv"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", env=ONE_CORE).stdout
    lines, words = [], None
    for r in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r["level"] == "4":
            words = []; lines.append(words)
        elif r["level"] == "5" and r["text"].strip() and words is not None:
            l, t, w, h = (int(r[k]) / SCALE for k in ("left", "top", "width", "height"))
            words.append({"x0": l, "y0": t, "x1": l + w, "y1": t + h, "t": r["text"]})
    res = []
    for row in lines:
        if not row: continue
        hrow = sorted(w["y1"] - w["y0"] for w in row)[len(row) // 2]
        # 한 행 안에 큰 빈칸이 있으면 서로 다른 줄로 나눈다 (그림 위 잡음이 글자 줄에 붙는 것을 막는다)
        segs = [[row[0]]]
        for w in row[1:]:
            if w["x0"] - segs[-1][-1]["x1"] > max(4 * hrow, 100): segs.append([w])
            else: segs[-1].append(w)
        for ws in segs:
            hmed = sorted(w["y1"] - w["y0"] for w in ws)[len(ws) // 2]
            # 줄 앞 글머리 기호는 지우지 않도록 줄에서 뺀다
            while len(ws) > 1 and (ws[0]["x1"] - ws[0]["x0"]) < 0.9 * hmed and not TEXTY.search(ws[0]["t"]):
                ws = ws[1:]
            text = " ".join(w["t"] for w in ws)
            res.append({"x0": round(min(w["x0"] for w in ws)), "x1": round(max(w["x1"] for w in ws)),
                        "y0": round(min(w["y0"] for w in ws)), "y1": round(max(w["y1"] for w in ws)),
                        "text": text, "ko": bool(HANGUL.search(text)),
                        "toks": [[round(w["x0"]), round(w["x1"]), w["t"]] for w in ws]})
    return res

def detect(img):
    with tempfile.TemporaryDirectory(prefix="ocr_") as folder:   # 여러 페이지를 동시에 읽어도 그림이 섞이지 않게 따로 둔다
        return find_lines(img, os.path.join(folder, "page.png"))

def find_lines(img, tmp):
    up = cv2.resize(img, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(tmp, up)
    lines = tess_lines(tmp, "6")
    for l in tess_lines(tmp, "3"):       # 블록 모드가 놓친 줄(어두운 바탕의 흰 글자 등) 보충
        if not any(min(l["y1"], m["y1"]) - max(l["y0"], m["y0"]) > 0.4 * (l["y1"] - l["y0"]) and
                   min(l["x1"], m["x1"]) - max(l["x0"], m["x0"]) > 0 for m in lines):
            lines.append(l)
    # 어두운 띠 위의 흰 글자(머리글)는 위 방식이 자주 놓친다. 띠만 잘라 색을 뒤집어 한 줄로 읽는다.
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    dark = (gray < 90).astype("uint8")
    n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(dark, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))), 8)
    for x, y, w, h, _ in stats[1:]:
        if w > 150 and 14 <= h <= 70 and dark[y:y + h, x:x + w].mean() > 0.6:
            band = cv2.resize(cv2.bitwise_not(img[y:y + h, x:x + w]), None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
            cv2.imwrite(tmp, band)
            found = [dict(l, x0=l["x0"] + int(x), x1=l["x1"] + int(x), y0=l["y0"] + int(y), y1=l["y1"] + int(y),
                          toks=[[a + int(x), b + int(x), t] for a, b, t in l["toks"]], band=True) for l in tess_lines(tmp, "7")]
            if found:   # 띠 안에서는 이 결과를 쓴다 (앞 단계가 띠 안에서 잘못 읽은 줄은 버림)
                lines = [m for m in lines if not (x <= (m["x0"] + m["x1"]) / 2 <= x + w and y <= (m["y0"] + m["y1"]) / 2 <= y + h)] + found
    lines.sort(key=lambda l: (l["y0"], l["x0"]))
    return lines

if __name__ == "__main__":
    src, dst = Path(sys.argv[1]), Path(sys.argv[2]); dst.mkdir(exist_ok=True)
    files = [p for p in sorted(src.glob("page_*.png")) if not sys.argv[3:] or p.stem in sys.argv[3:]]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        found = list(pool.map(lambda p: detect(cv2.imread(str(p))), files))
    for p, lines in zip(files, found):
        json.dump(lines, open(dst / (p.stem + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("==", p.stem)
        for i, l in enumerate(lines):
            print(f'{i:2d} {"KO" if l["ko"] else "  "} x{l["x0"]}-{l["x1"]} y{l["y0"]}-{l["y1"]} | {l["text"][:70]}')
