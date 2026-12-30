"""
사람이 고친 것: 필기의 자리와 자막 문장. 차시 폴더의 fixes.json에 따로 적어 두므로, 필기를 다시 떼어 내거나 영상을 다시 만들어도 남는다.
웹의 "확인할 곳"에서 고치면 이 파일에 적힌다. 손으로 적어도 된다.

    {"ink":  [{"page": 7, "t0": 2158.9, "box": [232, 71, 330, 104], "do": "move", "to": [[262, 78, 320, 97]], "words": ["Y", "=", "aX+b"]}],
     "subs": [{"id": 841, "ko": "...", "do": "text", "en": "..."}]}

ink   page, t0, box: 고친 획이 있는 페이지, 그리기 시작한 시각(초), 슬라이드 안에서의 자리 [x0, y0, x1, y1]. 획의 번호는 다시 떼어 내면 바뀌므로 시각과 자리로 찾는다
      do: move(고른 영어 위로), keep(제자리), hide(지우기), ok(지금 그대로 맞음)
      to, words: 영문 화면에서 고른 낱말들의 자리(줄마다 하나)와 글
subs  id, ko: 자막 문장의 번호와 한국어 (subs\\en.json). 한국어가 같을 때만 쓴다
      do: text(영어를 en으로 바꿈), ok(지금 그대로 맞음)

읽는 곳: move_ink.py (ink), translate_subs.py (subs). 바꾸고 전체 실행(run_all.py)을 다시 하면 그 단계부터 다시 만든다.
"""
import hashlib
import json
from pathlib import Path

FILE = "fixes.json"
INK, SUBS = ("move", "keep", "hide", "ok"), ("text", "ok")


def _box(b):
    return isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in b) and b[0] < b[2] and b[1] < b[3]


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def wrong(data):
    """내용이 맞지 않으면 그 까닭, 맞으면 빈 글."""
    if not isinstance(data, dict) or not all(isinstance(data.get(k, []), list) for k in ("ink", "subs")): return "ink와 subs는 목록이어야 합니다"
    for f in data.get("ink", []):
        if not isinstance(f, dict) or f.get("do") not in INK or not _number(f.get("page")) or not _number(f.get("t0")) or not _box(f.get("box")): return f"필기를 고친 것의 값이 맞지 않습니다: {json.dumps(f, ensure_ascii=False)[:120]}"
        if f["do"] == "move" and not (isinstance(f.get("to"), list) and f["to"] and all(_box(b) for b in f["to"])): return "옮길 자리(to)가 없습니다"
        if not (isinstance(f.get("words", []), list) and all(isinstance(w, str) for w in f.get("words", []))): return "words는 낱말의 목록이어야 합니다"
    for f in data.get("subs", []):
        if not isinstance(f, dict) or f.get("do") not in SUBS or not _number(f.get("id")) or not isinstance(f.get("ko"), str): return f"자막을 고친 것의 값이 맞지 않습니다: {json.dumps(f, ensure_ascii=False)[:120]}"
        if f["do"] == "text" and not (isinstance(f.get("en"), str) and f["en"].strip()): return "바꿀 문장(en)이 없습니다"
    return ""


def problem(path):
    """파일을 읽을 수 없으면 그 까닭, 읽을 수 있으면 빈 글."""
    try:
        return wrong(json.loads(Path(path).read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as e:
        return str(e)


def load(folder=".", file=FILE):
    """차시 폴더의 고친 것. 파일이 없으면 빈 목록들."""
    path = Path(folder) / file
    if not path.exists(): return {"ink": [], "subs": []}
    if problem(path): raise SystemExit(f"{path}을 읽을 수 없습니다: {problem(path)}")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return {"ink": data.get("ink", []), "subs": data.get("subs", [])}


def mark(folder, part, file=FILE):
    """결과를 바꾸는 고친 것만 모은 표시. "그대로 맞음"은 결과를 바꾸지 않는다. 고친 것이 없거나 파일이 틀렸으면 빈 목록과 같다."""
    path = Path(folder) / file
    if not path.is_file() or problem(path): return "[]"
    return key(load(folder, file), part)


def key(made, part):
    keys = ("page", "t0", "box", "do", "to", "words") if part == "ink" else ("id", "ko", "do", "en")
    return json.dumps(sorted(json.dumps([f.get(k) for k in keys], ensure_ascii=False) for f in made[part] if f["do"] != "ok"), ensure_ascii=False)


def source(folder="."):
    """확인할 곳의 목록(out\\ink_check.json)을 만든 필기와 대응표의 표시. 목록에 함께 적어 두고, 목록이 낡았는지 본다."""
    files = [Path(folder) / "ink" / "events.json", *sorted((Path(folder) / "align").glob("page_*.json"))]
    return hashlib.sha1(b"".join(p.read_bytes() for p in files if p.is_file())).hexdigest()[:12]


def merge(made, base, now):
    """웹에서 고친 것(base에서 made로)을 지금의 fixes.json(now)에 넣는다. 그 사이에 손으로 더 적거나 바꾸거나 지운 것은 그대로 두고, 같은 것을 둘 다 고쳤으면 웹에서 고친 것을 쓴다."""
    same = {"ink": lambda f: (f["page"], f["t0"], f["box"]), "subs": lambda f: (f["id"], f["ko"])}
    out = {}
    for part, of in same.items():
        web = [f for f in made[part] if f not in base[part]]      # 웹에서 새로 고친 것. 뒤에 두면 of_strokes()가 이것을 쓴다
        out[part] = [f for f in now[part] if (f in made[part] or f not in base[part]) and all(of(f) != of(m) for m in web)] + web
    return out


def of_strokes(made, events):
    """고친 것(ink)마다 지금의 획을 찾는다: {획 번호: 고친 것}. 같은 페이지에서 비슷한 때에 그 자리에 그린 획 가운데 가장 잘 맞는 것."""
    out = {}
    for f in made:
        a, best, score = f["box"], None, 0.0
        for e in events:
            if e["page"] != f["page"] or abs(e["t0"] - f["t0"]) > 1.5: continue
            b = e["bbox"]
            both = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
            size = lambda q: (q[2] - q[0]) * (q[3] - q[1])   # noqa: E731
            if both < 0.5 * min(size(a), size(b)): continue      # 다시 떼어 내면 획이 합쳐지거나 나뉠 수 있다
            s = both / (size(a) + size(b) - both) + 0.5 * (1.5 - abs(e["t0"] - f["t0"]))
            if s > score: best, score = e["id"], s
        if best is not None: out[best] = f
    return out


def target(f, align):
    """고른 낱말의 자리 (줄마다 상자 하나). 영문 화면을 다시 만들어 자리가 바뀌었으면, 같은 글이 이어지는 곳 가운데 가장 가까운 곳을 쓴다."""
    words, now, mid = f.get("words") or [], [], lambda r: ((min(b[0] for b in r) + max(b[2] for b in r)) / 2, (min(b[1] for b in r) + max(b[3] for b in r)) / 2)   # noqa: E731
    old = mid(f["to"])
    for pa in (align or {}).get("paras", []):
        row = pa.get("en_words", [])
        for k in range(len(row) - len(words) + 1) if words else ():
            if all(w["text"] == t for w, t in zip(row[k:], words)):
                boxes = rows_of(row[k:k + len(words)]); c = mid(boxes)
                now.append((abs(c[0] - old[0]) + 4 * abs(c[1] - old[1]), boxes))
    return min(now, key=lambda q: q[0])[1] if now else [[int(v) for v in b] for b in f["to"]]


def rows_of(words):
    """낱말들을 줄마다 상자 하나로."""
    rows = {}
    for w in words:
        b = w["box"]; r = rows.setdefault(w["line"], list(b))
        r[:] = min(r[0], b[0]), min(r[1], b[1]), max(r[2], b[2]), max(r[3], b[3])
    return [rows[k] for k in sorted(rows)]


def apply_subs(units, made):
    """고친 자막 문장을 넣는다. 모델이 낸 문장은 en_ai에 남겨, 고친 것을 지우면 그것으로 돌아간다. 돌려주는 값: 바뀐 문장 수"""
    by_id, n = {u["id"]: u for u in units}, 0
    for f in made:
        u, en = by_id.get(f["id"]), " ".join(f.get("en", "").split())
        if f["do"] != "text" or u is None or u.get("ko") != f["ko"] or not en or en == u.get("en"): continue
        u["en_ai"], u["en"] = u.get("en", ""), en; n += 1
    return n
