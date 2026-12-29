"""
2번 과제 1단계: 페이지 이미지에서 글자 줄의 위치를 찾는다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\screen\\detect_lines.py pages lines            모든 페이지
    python ..\\..\\scripts\\screen\\detect_lines.py pages lines page_05    고른 페이지만
    python ..\\..\\scripts\\screen\\detect_lines.py pages lines --ask       한글이 있는 줄의 자리는 모델에게 물어본다 (API. run_all.py가 쓰는 방식)
    python ..\\..\\scripts\\screen\\detect_lines.py pages lines --ask --redo   이미 물어본 페이지도 다시 물어본다

필요한 것: Tesseract OCR (한국어 kor 데이터 포함), pages\\ (extract_pages.py 결과). --ask면 API 키도 (.env)
결과: lines\\page_XX.json (줄마다 위치, 인식된 글자, 한글 포함 여부)

--ask: Tesseract는 색 상자 위의 글, 표의 머리글, 큰 제목을 자주 놓치고, 옆의 그림이나 다른 칸까지 한 줄로 묶기도 한다.
놓친 줄은 한국어로 남고 잘못 묶은 줄은 그림을 지우므로, 화면을 모델에게 보여 주고 한글이 있는 줄을 상자와 함께 모두 받는다.
한글이 없는 줄은 Tesseract가 찾은 것을 그대로 쓴다. 받은 답은 lines_asked\\page_XX.json에 남겨 두고, 그 페이지 그림이 그대로면 다시 묻지 않는다.
요청이 실패한 페이지는 결과를 쓰지 않고 오류로 끝낸다. 다시 실행하면 그 페이지만 묻는다.
"""
import base64, csv, hashlib, io, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
import cv2

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import builds   # noqa: E402
import render_en   # noqa: E402
import view   # noqa: E402
from view import px   # noqa: E402

SCALE = 3 / view.K   # 글자 인식에 넘길 확대 배율. 슬라이드가 크게 나오는 영상은 그만큼 덜 키운다
HANGUL = re.compile(r"[가-힣]")
TEXTY = re.compile(r"[0-9A-Za-z가-힣(\[]")
AT_ONCE = max(1, (os.cpu_count() or 2) // 2)   # 동시에 읽을 페이지 수
ONE_CORE = dict(os.environ, OMP_THREAD_LIMIT="1")   # 여러 페이지를 동시에 읽으므로 글자 인식 하나는 코어 하나만 쓴다

def tess_lines(png, psm, sure=0):
    """글자 줄 목록. sure: 이만큼(0~100) 확실하게 읽은 낱말만 쓴다."""
    out = subprocess.run(["tesseract", png, "-", "-l", "kor+eng", "--psm", psm, "tsv"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", env=ONE_CORE).stdout
    lines, words = [], None
    for r in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r["level"] == "4":
            words = []; lines.append(words)
        elif r["level"] == "5" and r["text"].strip() and words is not None and float(r["conf"]) >= sure:
            l, t, w, h = (int(r[k]) / SCALE for k in ("left", "top", "width", "height"))
            words.append({"x0": l, "y0": t, "x1": l + w, "y1": t + h, "t": r["text"]})
    res = []
    for row in lines:
        if not row: continue
        hrow = sorted(w["y1"] - w["y0"] for w in row)[len(row) // 2]
        # 한 행 안에 큰 빈칸이 있으면 서로 다른 줄로 나눈다 (그림 위 잡음이 글자 줄에 붙는 것을 막는다)
        segs = [[row[0]]]
        for w in row[1:]:
            if w["x0"] - segs[-1][-1]["x1"] > max(4 * hrow, px(100)): segs.append([w])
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
    n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(dark, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (view.odd(15), view.odd(3)))), 8)
    for x, y, w, h, _ in stats[1:]:
        if w > px(150) and px(14) <= h <= px(70) and dark[y:y + h, x:x + w].mean() > 0.6:
            band = cv2.resize(cv2.bitwise_not(img[y:y + h, x:x + w]), None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
            cv2.imwrite(tmp, band)
            found = [dict(l, x0=l["x0"] + int(x), x1=l["x1"] + int(x), y0=l["y0"] + int(y), y1=l["y1"] + int(y),
                          toks=[[a + int(x), b + int(x), t] for a, b, t in l["toks"]], band=True) for l in tess_lines(tmp, "7")]
            if found:   # 띠 안에서는 이 결과를 쓴다 (앞 단계가 띠 안에서 잘못 읽은 줄은 버림)
                lines = [m for m in lines if not (x <= (m["x0"] + m["x1"]) / 2 <= x + w and y <= (m["y0"] + m["y1"]) / 2 <= y + h)] + found
    # 표지처럼 그림 위에 놓인 큰 제목은 위의 방식이 모두 놓친다. 흩어진 글자를 찾는 방식으로 한 번 더 읽어, 확실하게 읽은 한글 줄만 더한다.
    cv2.imwrite(tmp, up)
    for l in tess_lines(tmp, "11", sure=80):
        same = [m for m in lines if min(l["y1"], m["y1"]) > max(l["y0"], m["y0"]) and min(l["x1"], m["x1"]) > max(l["x0"], m["x0"])]
        ko = HANGUL.findall(l["text"])
        # 겹치는 줄이 없거나, 점 하나처럼 잘못 읽은 것이거나, 같은 글을 옆의 그림까지 묶어 훨씬 넓게 잡은 것일 때만 바꾼다
        if len(ko) >= 2 and all(len(TEXTY.findall(m["text"])) < 2 or (TEXTY.findall(m["text"]) == ko and m["x1"] - m["x0"] > 1.5 * (l["x1"] - l["x0"])) for m in same):
            lines = [m for m in lines if m not in same] + [l]
    lines.sort(key=lambda l: (l["y0"], l["x0"]))
    return lines

# ---------- 한글이 있는 줄을 모델에게 물어보기 ----------

MODEL = "claude-opus-5-5"
ASK = """This is a slide of a Korean university lecture, {w}x{h} pixels.
List every line of text on it that contains at least one Korean character. Return JSON only:
{{"lines": [{{"box": [x0, y0, x1, y1], "text": "..."}}]}}
- box: pixel coordinates in this image, tight around the letters of that line. Leave out the bullet or symbol in front of it.
- text: exactly what is written, with its spaces.
- One entry per visual line, top to bottom. If a text wraps, each wrapped line is its own entry. A formula or English words in
  the middle of a Korean line belong to that line.
- Text in different table cells, columns or boxes is separate entries, even at the same height. Values that are set apart from
  a label by a wide gap (for example the bits above the arrows after "2진 코드") are not part of that label's line.
- Include small, light, colored, handwritten-style and vertical text, and text on colored shapes, diagrams and pictures.
  Leave out logos, seals and anything that is part of a photo.
"""


def ask_lines(client, img):
    """화면에서 한글이 있는 줄을 모두 받는다: ([(상자, 글), ...], 쓴 토큰). 상자는 원래 화면의 픽셀."""
    h, w = img.shape[:2]
    k = min(2000, max(1500, w, h)) / max(w, h)      # 모델이 그림을 줄이지 않는 크기로 보내야 돌려받은 좌표가 그대로 맞는다. 작은 화면은 키워 보낸다
    sent = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA) if k != 1 else img
    data = base64.standard_b64encode(cv2.imencode(".png", sent)[1].tobytes()).decode()
    msg = client.messages.create(model=MODEL, max_tokens=8000, messages=[{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
        {"type": "text", "text": ASK.format(w=sent.shape[1], h=sent.shape[0])}]}])
    text = "".join(b.text for b in msg.content if b.type == "text")
    out = []
    for q in json.JSONDecoder().raw_decode(text[text.index("{"):])[0]["lines"]:
        x0, y0, x1, y1 = (round(v / k) for v in q["box"])
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 - x0 >= px(4) and y1 - y0 >= px(4) and HANGUL.search(q["text"]): out.append(((x0, y0, x1, y1), " ".join(q["text"].split())))
    return out, (msg.usage.input_tokens, msg.usage.output_tokens)


def words(img, box, text):
    """줄 상자를 낱말마다 나눈다: [[x0, x1, 낱말], ...]. 글자 사이의 빈칸 가운데 가장 넓은 것들을 띄어쓴 자리로 본다."""
    x0, y0, x1, y1 = box
    said, bg = text.split(), render_en.bg_color(img, x0, y0, x1, y1)[0]
    ink, runs = render_en.text_mask(img[y0:y1, x0:x1], bg).any(axis=0), []
    for x, on in enumerate(ink):
        if not on: continue
        if runs and x - runs[-1][1] <= 1: runs[-1][1] = x
        else: runs.append([x, x])
    if len(runs) < len(said): return [[x0, x1, text]]
    cuts = sorted(sorted(range(1, len(runs)), key=lambda i: runs[i - 1][1] - runs[i][0])[:len(said) - 1])
    ends = [0, *cuts, len(runs)]
    return [[x0 + runs[a][0], x0 + runs[b - 1][1] + 1, t] for a, b, t in zip(ends, ends[1:], said)]


def with_asked(img, lines, asked):
    """모델이 알려 준 한글 줄에, Tesseract가 찾은 나머지 줄을 더한다."""
    def share(l, b):       # 줄 l이 상자 b와 겹치는 비율
        w, h = min(l["x1"], b[2]) - max(l["x0"], b[0]), min(l["y1"], b[3]) - max(l["y0"], b[1])
        return max(0, w) * max(0, h) / max(1, (l["x1"] - l["x0"]) * (l["y1"] - l["y0"]))
    out = [{"x0": b[0], "x1": b[2], "y0": b[1], "y1": b[3], "text": t, "ko": True, "asked": True, "toks": words(img, b, t)} for b, t in asked]
    tall = 2.5 * sorted(b[3] - b[1] for b, _ in asked)[len(asked) // 2] if asked else 1e9
    for l in lines:        # 한글이 있는데 모델이 말하지 않은 줄은 그림을 잘못 읽은 것이고, 줄 높이보다 훨씬 큰 것은 여러 줄이나 그림을 묶은 것이다
        if not l["ko"] and l["y1"] - l["y0"] < tall and max((share(l, b) for b, _ in asked), default=0) < 0.2: out.append(l)
    return sorted(out, key=lambda l: (l["y0"], l["x0"]))


if __name__ == "__main__":
    flags, args = {a for a in sys.argv[1:] if a.startswith("--")}, [a for a in sys.argv[1:] if not a.startswith("--")]
    src, dst, only = Path(args[0]), Path(args[1]), args[2:]; dst.mkdir(exist_ok=True)
    files, partial = [p for p in sorted(src.glob("page_*.png")) if not only or p.stem in only], builds.load(src)
    used, failed, asked_dir, lock, client = [], {}, dst.with_name(dst.name + "_asked"), Lock(), None

    def ask(name, img):
        """모델이 알려 준 한글 줄. 같은 그림으로 이미 물어본 것이 있으면 그 답."""
        global client
        kept, mark = asked_dir / f"{name}.json", hashlib.sha1(img.tobytes()).hexdigest()
        if "--redo" not in flags and kept.is_file():
            old = json.loads(kept.read_text(encoding="utf-8"))
            if old["image"] == mark: return [(tuple(b), t) for b, t in old["asked"]]
        with lock:
            if client is None:
                import anthropic
                from apikey import require_key
                client = anthropic.Anthropic(api_key=require_key(), max_retries=8)
        if "--redo" in flags: kept.unlink(missing_ok=True)      # 이번 요청이 실패하면 다음 실행에서 이 페이지를 묻도록 지난 답을 지운다
        asked, tokens = ask_lines(client, img); used.append(tokens)
        asked_dir.mkdir(exist_ok=True)
        kept.write_text(json.dumps({"image": mark, "asked": asked}, ensure_ascii=False, indent=1), encoding="utf-8")
        return asked

    def read(p):
        img = cv2.imread(str(p)); lines = detect(img)
        if "--ask" in flags and p.stem not in partial:
            try: lines = with_asked(img, lines, ask(p.stem, img))
            except (Exception, SystemExit) as e: failed[p.stem] = f"{type(e).__name__}: {e}"   # noqa: BLE001
        return lines
    with ThreadPoolExecutor(AT_ONCE) as pool:
        found = list(pool.map(read, files))
    if used: print(f"입력 {sum(a for a, _ in used):,} 토큰, 출력 {sum(b for _, b in used):,} 토큰")
    done = {p.stem: lines for p, lines in zip(files, found)}
    for p, lines in zip(files, found):
        full = partial.get(p.stem)
        if p.stem in failed or full in failed: continue
        if full in done:   # 하나씩 나타나는 슬라이드: 다 나타난 페이지에서 찾은 줄 가운데 이 화면에 보이는 것 (줄 위치가 서로 같아야 한다)
            lines = builds.shown_lines(builds.imread_any(p), builds.imread_any(src / f"{full}.png"), done[full])
        json.dump(lines, open(dst / (p.stem + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("==", p.stem)
        for i, l in enumerate(lines):
            print(f'{i:2d} {"KO" if l["ko"] else "  "} x{l["x0"]}-{l["x1"]} y{l["y0"]}-{l["y1"]} | {l["text"][:70]}')
    if failed:
        raise SystemExit(f"{len(failed)}쪽은 모델에게 물어보지 못했습니다. 다시 실행하면 그 페이지만 묻습니다: " + "; ".join(f"{n} ({why})" for n, why in sorted(failed.items())))
