"""PPTX 한→영 번역: 수식·변수·코드를 표시로 바꿔 문단째 번역한 뒤 원래 XML로 되돌린다.

Colab 노트북 pptx_translate_and_fix.ipynb의 "2. 번역 코드" 셀을 그대로 옮긴 것이다 (2026-11-12 판).
실행은 scripts\\translate_slides.py로 한다.
"""
import copy, csv, http.client, json, re, threading, time, unicodedata, urllib.error, urllib.request, zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from lxml import etree

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "a14": "http://schemas.microsoft.com/office/drawing/2010/main",
}
A = "{%s}" % NS["a"]
M = "{%s}" % NS["m"]
HANGUL = re.compile(r"[가-힣ㄱ-ㆎ]")
PUA = re.compile(r"[-]")
MATH_ALPHA = "\U0001D400-\U0001D7FF"
TOKEN = re.compile(
    r"\[?CH\d+(?:\.\w+)*(?:~[\w.\-]+)?\]?"                      # 교재 문항 번호
    r"|[A-Za-z]\d?\s*~\s*N?\s*\([^)]*\)"                        # X~N(0,1)
    r"|\bN\s*\(\s*[^()가-힣]{1,20}\)"                            # N(0,1)
    r"|\b(?:randn|rand|qfunc|erfc|ceil|abs|sqrt)\b(?:\s*\([^()가-힣]*\))?"  # 코드 이름
    r"|[A-Za-z" + MATH_ALPHA + r"]\(\s*[^()가-힣\s]{1,8}\s*\)"    # Q(k), E(X)
    r"|[" + MATH_ALPHA + r"]+"                                  # 수학 기호 글자
    r"|(?<![A-Za-z0-9.'’])(?:a(?!\s+[a-z]{2})|[B-Zb-z]\d?|A\d?)(?![A-Za-z0-9.'’축])"  # 낱글자 변수
)
OPERATOR = re.compile(r"[0-9=+\-*/^<>≤≥~≡≜∗×±]")


def has_hangul(text):
    return bool(HANGUL.search(text or ""))


def collapse(text):
    return re.sub(r"[ \t ]+", " ", text or "")


def rpr_signature(rpr):
    """강조로 볼 서식만 비교한다: 글자 색, 굵게, 밑줄."""
    if rpr is None:
        return ("", "", "")
    color = ""
    fill = rpr.find(A + "solidFill")
    if fill is not None and len(fill):
        color = str(fill[0].get("val"))
    return (color, rpr.get("b", "0"), rpr.get("u", "none"))


class Atom:
    """문단을 이루는 조각. kind: T(번역할 글), P(보호), G(기호·공백)"""

    def __init__(self, kind, text="", rpr=None, elements=None):
        self.kind, self.text, self.rpr = kind, text, rpr
        self.elements = elements or []
        self.ref = False


def element_text(element):
    return "".join(element.xpath(".//a:t/text()|.//m:t/text()", namespaces=NS))


def atom_text(atom):
    return atom.text if atom.kind != "P" else "".join(element_text(e) for e in atom.elements)


def run_element(text, rpr):
    r = etree.Element(A + "r")
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    t = etree.SubElement(r, A + "t")
    t.text = text
    return r


def split_math(el):
    """한글이 든 수식은 한글 조각을 글로 빼고, 나머지만 수식으로 남긴다."""
    if not has_hangul("".join(el.xpath(".//m:t/text()", namespaces=NS))):
        return [Atom("P", elements=[copy.deepcopy(el)])]
    omath = el.find(".//" + M + "oMath")
    atoms, pending = [], []

    def flush():
        if pending:
            wrapper = copy.deepcopy(el)
            target = wrapper.find(".//" + M + "oMath")
            for child in list(target):
                target.remove(child)
            for child in pending:
                target.append(copy.deepcopy(child))
            atoms.append(Atom("P", elements=[wrapper]))
            pending.clear()

    for child in omath:
        text = "".join(child.xpath(".//m:t/text()", namespaces=NS))
        plain = unicodedata.normalize("NFKC", text)
        if has_hangul(text) or re.fullmatch(r"\s*[A-Za-z]{2,}\s*", plain):
            flush()
            atoms.append(Atom("T", text=plain))
        elif etree.QName(child).localname == "r" and not re.search(r"[0-9A-Za-z]", plain):
            flush()
            atoms.append(Atom("G", text=plain, elements=[run_element(plain, None)]))
        elif etree.QName(child).localname.endswith("Pr"):
            continue
        else:
            pending.append(child)
    flush()
    return atoms


def text_atoms(text, rpr):
    """글 조각 안의 변수·문항 번호·코드 이름을 찾아 보호 조각으로 나눈다."""
    atoms, pos = [], 0
    for match in TOKEN.finditer(text):
        if match.start() > pos:
            atoms.append((text[pos:match.start()], False))
        atoms.append((match.group(), True))
        pos = match.end()
    if pos < len(text):
        atoms.append((text[pos:], False))
    out = []
    for piece, protected in atoms:
        if protected:
            out.append(Atom("P", elements=[run_element(piece, rpr)]))
        elif not re.search(r"[A-Za-z]", piece) and not has_hangul(piece):
            out.append(Atom("G", text=piece, rpr=rpr, elements=[run_element(piece, rpr)]))
        else:
            out.append(Atom("T", text=piece, rpr=rpr))
    return out


def run_atoms(el):
    text = "".join(el.xpath("a:t/text()", namespaces=NS))
    rpr = el.find(A + "rPr")
    if text == "":
        return []
    if has_hangul(text):
        return text_atoms(text, rpr)
    if PUA.search(text):
        return [Atom("P", elements=[copy.deepcopy(el)])]
    if not text.strip():
        return [Atom("G", text=text, rpr=rpr, elements=[copy.deepcopy(el)])]
    if re.search("[" + MATH_ALPHA + "]", text):
        return text_atoms(text, rpr)
    if not re.search(r"[0-9A-Za-z]", text):
        return [Atom("G", text=text, rpr=rpr, elements=[copy.deepcopy(el)])]
    get = (lambda k: rpr.get(k) if rpr is not None else None)
    long_word = re.search(r"[A-Za-z]{3,}", text)
    styled = get("i") == "1" or get("baseline") not in (None, "0")
    if styled and not re.search(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}", text):
        return [Atom("P", elements=[copy.deepcopy(el)])]
    color = rpr_signature(rpr)[0]
    if color and re.fullmatch(r"[0-9A-Fa-f]{6}", color) and color.upper() != "FF0000":
        return [Atom("P", elements=[copy.deepcopy(el)])]
    if get("b") == "1" and len(text.strip()) <= 20 and " " not in text.strip():
        return [Atom("P", elements=[copy.deepcopy(el)])]
    if not long_word and not re.search(r"[A-Za-z]", text):
        return [Atom("G", text=text, rpr=rpr, elements=[copy.deepcopy(el)])]
    return text_atoms(text, rpr)


def paragraph_atoms(p):
    atoms = []
    for el in p:
        name = etree.QName(el).localname
        if name in ("pPr", "endParaRPr"):
            continue
        if name == "r":
            atoms.extend(run_atoms(el))
        elif name == "m":
            atoms.extend(split_math(el))
        else:
            atoms.append(Atom("P", elements=[copy.deepcopy(el)]))
    split = []
    for atom in atoms:
        if atom.kind == "G" and ":" in atom.text and atom.text.strip() != ":":
            for piece in re.split(r"(\s*:\s*)", atom.text):
                if piece:
                    split.append(Atom("G", text=piece, rpr=atom.rpr, elements=[run_element(piece, atom.rpr)]))
        else:
            split.append(atom)
    atoms = split
    for index, atom in enumerate(atoms):
        if atom.kind != "P":
            continue
        text = atom_text(atom)
        if re.match(r"\s*\[?CH\d", text):
            atom.ref = True
        following = atoms[index + 1] if index + 1 < len(atoms) else None
        if following is not None and following.kind == "T" and following.text.startswith("축") and re.fullmatch(r"\s*[A-Za-z]\s*", text):
            first = atom.elements[0]
            rpr = first.find(A + "rPr") if etree.QName(first).localname == "r" else None
            atom.kind, atom.text, atom.rpr, atom.elements = "T", text.strip(), following.rpr if following.rpr is not None else rpr, []
    return atoms


def absorb_edge(glue, side, group_text):
    """수식 바로 옆의 숫자·연산자, 짝이 맞는 괄호만 수식의 일부로 본다."""
    text = glue.text.strip()
    if text in ("", ".", ",", ";", ":") or ":" in text:
        return False
    if OPERATOR.search(text):
        return True
    if side == "right":
        return (")" in text and group_text.count("(") > group_text.count(")")) or (
            "]" in text and group_text.count("[") > group_text.count("]"))
    return ("(" in text and group_text.count(")") > group_text.count("(")) or (
        "[" in text and group_text.count("]") > group_text.count("["))


def strip_edges(elements):
    """표시 양 끝의 공백은 번역문 쪽 공백과 겹치므로 지운다."""
    elements = [copy.deepcopy(e) for e in elements]
    if elements and etree.QName(elements[0]).localname == "r":
        t = elements[0].find(A + "t")
        t.text = (t.text or "").lstrip()
    if elements and etree.QName(elements[-1]).localname == "r":
        t = elements[-1].find(A + "t")
        t.text = (t.text or "").rstrip()
    return [e for e in elements if not (etree.QName(e).localname == "r" and not e.find(A + "t").text)]


def is_glue(atom):
    return atom.kind == "G" and atom.text.strip() != "." and ":" not in atom.text


def group_atoms(atoms):
    """보호 조각과 그 사이 기호를 하나의 표시로 묶는다. 문항 번호는 따로 둔다."""
    groups, i = [], 0
    while i < len(atoms):
        atom = atoms[i]
        if atom.kind != "P":
            groups.append(atom)
            i += 1
            continue
        members = [atom]
        j = i + 1
        while not atom.ref and j < len(atoms):
            k = j
            glue = []
            while k < len(atoms) and is_glue(atoms[k]):
                glue.append(atoms[k])
                k += 1
            if k < len(atoms) and atoms[k].kind == "P" and not atoms[k].ref:
                members += glue + [atoms[k]]
                j = k + 1
            else:
                break
        i = j
        text = (lambda: "".join(atom_text(m) for m in members))
        if atom.ref:
            if groups and groups[-1].kind == "G" and groups[-1].text.strip() == "[":
                members.insert(0, groups.pop())
            if i < len(atoms) and atoms[i].kind == "G" and atoms[i].text.strip() == "]":
                members.append(atoms[i])
                i += 1
        while groups and groups[-1].kind == "G" and absorb_edge(groups[-1], "left", text()):
            members.insert(0, groups.pop())
        while i < len(atoms) and atoms[i].kind == "G" and absorb_edge(atoms[i], "right", text()):
            members.append(atoms[i])
            i += 1
        elements = [e for member in members for e in member.elements]
        group = Atom("P", elements=strip_edges(elements))
        group.ref = atom.ref
        groups.append(group)
    return groups


def clean_base_rpr(rpr):
    if rpr is None:
        out = etree.Element(A + "rPr")
    else:
        out = copy.deepcopy(rpr)
    out.set("lang", "en-US")
    for key in ("altLang", "dirty", "err", "i", "baseline"):
        out.attrib.pop(key, None)
    latin = out.find(A + "latin")
    if latin is not None and latin.get("typeface") == "Times New Roman":
        for tag in ("latin", "ea", "cs", "sym"):
            node = out.find(A + tag)
            if node is not None:
                out.remove(node)
    return out


def mask_paragraph(p):
    """문단을 '{{M1}} 표시가 든 번역 입력'과 복원 정보로 바꾼다."""
    groups = group_atoms(paragraph_atoms(p))
    prefix = []
    while groups and (groups[0].kind == "G" and not groups[0].text.strip()):
        groups.pop(0)
    while groups and groups[0].kind == "P" and (groups[0].ref or PUA.search(atom_text(groups[0]))):
        prefix.extend(groups.pop(0).elements)
        while groups and groups[0].kind == "G" and not groups[0].text.strip():
            groups.pop(0)
    weight = Counter()
    for g in groups:
        if g.kind == "T" and g.rpr is not None:
            weight[rpr_signature(g.rpr)] += len(HANGUL.findall(g.text)) * 10 + len(g.text)
    dominant = weight.most_common(1)[0][0] if weight else None
    base = None
    for g in groups:
        if g.kind == "T" and g.rpr is not None and rpr_signature(g.rpr) == dominant:
            base = g.rpr
            break
    placeholders, styles, parts = {}, {}, []
    current = None

    def next_text_sig(start):
        for later in groups[start + 1:]:
            if later.kind == "T":
                return rpr_signature(later.rpr) if later.rpr is not None else dominant
        return None

    def first_run_sig(group):
        for e in group.elements:
            if etree.QName(e).localname == "r":
                return rpr_signature(e.find(A + "rPr"))
        return None

    for index, g in enumerate(groups):
        if g.kind == "P":
            if current and next_text_sig(index) != rpr_signature(styles[current]):
                parts.append("</%s>" % current)
                current = None
            key = "M%d" % (len(placeholders) + 1)
            placeholders[key] = g.elements
            parts.append("{{%s}}" % key)
        elif g.kind == "G":
            parts.append(g.text)
        else:
            sig = rpr_signature(g.rpr) if g.rpr is not None else dominant
            if sig != dominant:
                if not current or rpr_signature(styles[current]) != sig:
                    if current:
                        parts.append("</%s>" % current)
                    current = "s%d" % (len(styles) + 1)
                    styles[current] = g.rpr
                    tag = "<%s>" % current
                    if index and groups[index - 1].kind == "P" and first_run_sig(groups[index - 1]) == sig:
                        parts.insert(len(parts) - 1, tag)
                    else:
                        parts.append(tag)
            elif current:
                parts.append("</%s>" % current)
                current = None
            parts.append(g.text)
    if current:
        parts.append("</%s>" % current)
    masked = collapse("".join(parts)).strip()
    masked = re.sub(r"\s+(</s\d+>)", r"\1 ", masked).strip()
    return masked, placeholders, styles, base, prefix


def check_output(text, placeholders, styles):
    errors = []
    found = Counter(re.findall(r"\{\{(M\d+)\}\}", text))
    for key in placeholders:
        if found[key] != 1:
            errors.append("{{%s}} must appear exactly once (found %d)" % (key, found[key]))
    for key in found:
        if key not in placeholders:
            errors.append("{{%s}} does not exist in the input" % key)
    if re.sub(r"\{\{M\d+\}\}", "", text).count("{") or re.sub(r"\{\{M\d+\}\}", "", text).count("}"):
        errors.append("placeholders must be written exactly like {{M1}}")
    for key in styles:
        if text.count("<%s>" % key) != 1 or text.count("</%s>" % key) != 1:
            errors.append("keep the tags <%s> and </%s> exactly once" % (key, key))
    leftover = re.sub(r"\{\{M\d+\}\}|</?s\d+>", "", text)
    if re.search(r"</?[a-zA-Z]", leftover):
        errors.append("do not add other tags")
    if has_hangul(leftover):
        errors.append("no Korean characters may remain")
    if not re.sub(r"[\W_]", "", leftover) and not placeholders:
        errors.append("the translation is empty")
    return errors


def clean_output(text):
    text = text.strip()
    text = re.sub(r"^```[a-z]*\s*|\s*```$", "", text)
    text = re.sub(r"^(?:English|Translation|번역)\s*[:：]\s*", "", text, flags=re.I)
    if len(text) > 1 and text[0] in "\"“'" and text[-1] in "\"”'":
        text = text[1:-1]
    text = text.split("\n\n")[0]
    text = re.sub(r"\{\s*\{\s*(M\d+)\s*\}\s*\}", r"{{\1}}", text)
    return re.sub(r"\s*\n\s*", " ", text).strip()


def space_fix(text):
    text = re.sub(r"(\}\})(?=[A-Za-z])", r"\1 ", text)
    text = re.sub(r"(?<=[A-Za-z,;:])(\{\{)", r" \1", text)
    return collapse(text)


def rebuild_paragraph(p, translated, placeholders, styles, base, prefix=()):
    keep_first = [e for e in p if etree.QName(e).localname == "pPr"]
    keep_last = [e for e in p if etree.QName(e).localname == "endParaRPr"]
    for child in list(p):
        p.remove(child)
    for e in keep_first:
        p.append(e)
    for e in prefix:
        p.append(copy.deepcopy(e))
    if prefix:
        p.append(run_element(" ", clean_base_rpr(base)))
    current = None
    for piece in re.split(r"(\{\{M\d+\}\}|</?s\d+>)", translated):
        if not piece:
            continue
        match = re.fullmatch(r"\{\{(M\d+)\}\}", piece)
        if match:
            for e in placeholders[match.group(1)]:
                p.append(copy.deepcopy(e))
        elif re.fullmatch(r"<s\d+>", piece):
            current = piece[1:-1]
        elif re.fullmatch(r"</s\d+>", piece):
            current = None
        else:
            if piece.startswith(".") and len(p) and element_text(p[-1]).rstrip().endswith("."):
                piece = piece[1:]
                if not piece:
                    continue
            rpr = clean_base_rpr(styles[current] if current else base)
            p.append(run_element(piece, rpr))
    for e in keep_last:
        e.set("lang", "en-US")
        p.append(e)


SYSTEM_PROMPT = """You translate Korean university engineering lecture slides into English.
Rules:
1. Write natural, concise English suitable for a lecture slide. Keep any English already in the source.
2. {{M1}}, {{M2}} ... stand for formulas, variables or code. Copy each one exactly once and never change it. Move it wherever English word order needs it.
3. Translate faithfully. Never correct the content, even when a statement looks wrong.
4. Do not add any information that is not in the Korean line. Context lines are only for understanding: never translate or repeat them.
5. The output must contain no Korean. Output only the translation, on one line.

Examples:
Korean: {{M1}}가 저항이면 회로의 전류는 {{M2}}이다.
English: If {{M1}} is the resistance, the current in the circuit is {{M2}}.
Korean: {{M1}}를 {{M2}}에 넣으면 다음 식을 얻는다.
English: Plugging {{M1}} into {{M2}} gives the following equation.
Korean: 전압 {{M1}}는 시간 {{M2}}에 따라 변한다.
English: The voltage {{M1}} varies with time {{M2}}."""

STYLE_PROMPT = """

This input has style tags. Keep each tag such as <s1>...</s1> exactly once, around the matching words. Do not add other tags.
Example:
Korean: <s1>주파수가 높을수록</s1> 손실이 커진다.
English: <s1>The higher the frequency,</s1> the greater the loss."""


def build_user_prompt(masked, title, previous, glossary):
    lines = []
    if title:
        lines.append("Context, slide title (do not translate): %s" % title)
    if previous:
        lines.append("Context, previous line (do not translate): %s" % previous)
    terms = {k: v for k, v in (glossary or {}).items() if k in masked}
    if terms:
        lines.append("Use these terms: " + "; ".join("%s = %s" % kv for kv in terms.items()))
    lines.append("Korean: %s" % masked)
    lines.append("English:")
    return "\n".join(lines)


def ollama_translator(model, host="http://127.0.0.1:11434", seed=42, num_ctx=4096, timeout=600):
    def call(messages, temperature):
        body = json.dumps({
            "model": model, "messages": messages, "stream": False, "keep_alive": "30m",
            "options": {"temperature": temperature, "seed": seed, "num_ctx": num_ctx, "num_predict": 512},
        }).encode("utf-8")
        request = urllib.request.Request(host + "/api/chat", data=body, headers={"Content-Type": "application/json"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return json.loads(response.read().decode("utf-8"))["message"]["content"]
            except (urllib.error.URLError, TimeoutError):
                if attempt == 2:
                    raise
                time.sleep(5)
    return call


PACING = threading.Lock()


class ApiError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def post_json(url, headers, payload, pacing, timeout=180, max_attempts=6):
    """JSON을 보내고 답을 돌려준다. 일시적 오류는 기다렸다가 다시 시도하고, 크레딧 부족은 바로 멈춘다."""
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(max_attempts):
        with PACING:   # 여러 문단을 동시에 보내도 요청 사이를 min_interval초씩 띄운다
            at = max(time.time(), pacing["last"] + pacing["min_interval"])
            pacing["last"] = at
        time.sleep(max(0.0, at - time.time()))
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace")[:500]
            if "insufficient_quota" in body or "credit balance" in body:
                raise ApiError(error.code, "크레딧이 부족합니다 (HTTP %d): %s" % (error.code, body))
            if error.code in (429, 500, 502, 503, 504, 529) and attempt < max_attempts - 1:
                after = error.headers.get("Retry-After") if error.headers else None
                delay = float(after) if re.fullmatch(r"\d+(\.\d+)?", after or "") else 5 * 2 ** attempt
                delay = min(delay, 300)
                print("  HTTP %d, %.0f초 뒤 다시 시도" % (error.code, delay))
                time.sleep(delay)
                continue
            if error.code in (401, 403):
                raise ApiError(error.code, "API 키가 거부됐습니다 (HTTP %d). 키와 권한을 확인하세요: %s" % (error.code, body))
            raise ApiError(error.code, "API 오류 HTTP %d: %s" % (error.code, body))
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException):
            if attempt == max_attempts - 1:
                raise
            time.sleep(min(60, 5 * 2 ** attempt))
    raise RuntimeError("API 호출을 %d번 시도했지만 실패했습니다." % max_attempts)


def api_translator(base_url, api_key, model, effort=None, min_interval=0.0, timeout=180):
    """OpenAI 형식 chat/completions 호출. 추론 모델은 temperature를 받지 않아 보내지 않는다."""
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + api_key}
    pacing = {"min_interval": min_interval, "last": 0.0}
    state = {"effort": effort}
    usage = Counter()

    def call(messages, temperature=None):
        payload = {"model": model, "messages": messages}
        if state["effort"]:
            payload["reasoning_effort"] = state["effort"]
        try:
            reply = post_json(url, headers, payload, pacing, timeout)
        except ApiError as error:
            if error.code == 400 and state["effort"] and "reasoning_effort" in str(error):
                state["effort"] = None
                return call(messages)
            raise
        choice = reply["choices"][0]
        counts = reply.get("usage") or {}
        usage["calls"] += 1
        usage["input_tokens"] += counts.get("prompt_tokens", 0)
        usage["output_tokens"] += counts.get("completion_tokens", 0)
        usage["thinking_tokens"] += (counts.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
        call.info["response_model"] = reply.get("model", model)
        if choice.get("finish_reason") in ("length", "content_filter"):
            usage["incomplete"] += 1
            return ""
        return choice["message"].get("content") or ""

    call.usage, call.info = usage, {"effort": effort}
    return call


def claude_translator(api_key, model, effort=None, base_url="https://api.anthropic.com/v1",
                      max_tokens=8000, min_interval=0.0, timeout=180):
    """Claude Messages API 호출. 최신 모델은 temperature를 받지 않아 보내지 않는다."""
    url = base_url.rstrip("/") + "/messages"
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + api_key,
               "anthropic-version": "2026-10-21"}
    pacing = {"min_interval": min_interval, "last": 0.0}
    usage = Counter()

    def call(messages, temperature=None):
        payload = {"model": model, "max_tokens": max_tokens,
                   "messages": [m for m in messages if m["role"] != "system"]}
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        if system:
            payload["system"] = system
        if effort:
            payload["output_config"] = {"effort": effort}
        reply = post_json(url, headers, payload, pacing, timeout)
        counts = reply.get("usage") or {}
        with PACING:   # 여러 요청이 동시에 끝나도 빠뜨리지 않고 더한다
            usage["calls"] += 1
            usage["input_tokens"] += counts.get("input_tokens", 0)
            usage["output_tokens"] += counts.get("output_tokens", 0)
            usage["thinking_tokens"] += (counts.get("output_tokens_details") or {}).get("thinking_tokens", 0)
        call.info["response_model"] = reply.get("model", model)
        if reply.get("stop_reason") in ("max_tokens", "refusal"):
            usage["incomplete"] += 1
            return ""
        return "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")

    call.usage, call.info = usage, {"effort": effort, "max_tokens": max_tokens}
    return call


def drop_unknown_tags(text, styles):
    return re.sub(r"</?(s\d+)>", lambda m: m.group(0) if m.group(1) in styles else "", text)


def too_long(output, masked):
    return len(output) > max(80, 6 * len(masked))


def translate_masked(masked, placeholders, styles, call, title="", previous="", glossary=None, max_tries=3):
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + (STYLE_PROMPT if styles else "")},
        {"role": "user", "content": build_user_prompt(masked, title, previous, glossary)},
    ]
    output, errors = "", ["not run"]
    for attempt in range(1, max_tries + 1):
        raw = call(messages, 0.0 if attempt == 1 else 0.2)
        output = drop_unknown_tags(clean_output(raw), styles)
        errors = check_output(output, placeholders, styles)
        if too_long(output, masked):
            errors.append("output only the translation, with no explanation")
        if not errors:
            return space_fix(output), attempt, []
        messages = messages[:2]
        if raw.strip():
            messages = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": "That output is invalid: %s. Translate again: %s\nEnglish:" % ("; ".join(errors), masked)},
            ]
    stripped = re.sub(r"</?s\d+>", "", output)
    if styles and not check_output(stripped, placeholders, {}) and not too_long(stripped, masked):
        return space_fix(stripped), max_tries, []
    return output, max_tries, errors


def paragraph_lines(p):
    """문단을 줄바꿈 기준으로 나눈다. 줄마다 따로 번역하고 줄바꿈은 그대로 둔다."""
    lines, breaks = [[]], []
    for child in p:
        name = etree.QName(child).localname
        if name in ("pPr", "endParaRPr"):
            continue
        if name == "br":
            breaks.append(child)
            lines.append([])
        else:
            lines[-1].append(child)
    return lines, breaks


def write_lines(p, lines, breaks):
    first = [e for e in p if etree.QName(e).localname == "pPr"]
    last = [e for e in p if etree.QName(e).localname == "endParaRPr"]
    for child in list(p):
        p.remove(child)
    for e in first:
        p.append(e)
    for i, line in enumerate(lines):
        for e in line:
            p.append(e)
        if i < len(breaks):
            p.append(breaks[i])
    for e in last:
        e.set("lang", "en-US")
        p.append(e)


def part_names(names):
    return sorted(
        [n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
        key=lambda n: int(re.search(r"(\d+)\.xml", n).group(1)),
    )


def visible_text(root):
    nodes = root.xpath("//a:t[not(ancestor::mc:Fallback)]|//m:t[not(ancestor::mc:Fallback)]", namespaces=NS)
    return "".join(n.text or "" for n in nodes)


def slide_title(root):
    for sp in root.xpath("//*[local-name()='sp'][not(ancestor::mc:Fallback)]", namespaces=NS):
        ph = sp.xpath(".//*[local-name()='ph']/@type")
        if ph and ph[0] in ("title", "ctrTitle"):
            return collapse("".join(sp.xpath(".//a:t/text()", namespaces=NS))).strip()
    return ""


def math_texts(root, skip_hangul=True):
    out = []
    for el in root.xpath("//a14:m[not(ancestor::mc:Fallback)]", namespaces=NS):
        text = "".join(el.xpath(".//m:t/text()", namespaces=NS))
        if not (skip_hangul and has_hangul(text)):
            out.append(text)
    return Counter(out)


def translate_ahead(trees, call, glossary, max_tries, pool):
    """번역할 줄을 모두 찾아 한꺼번에 요청해 둔다: {표시로 바꾼 줄: 번역을 기다리는 것}. 같은 줄은 처음 나온 자리의 문맥으로 한 번만 요청한다.
    앞줄은 번역이 아니라 한국어로 보내므로, 앞줄의 번역이 끝나기를 기다릴 필요가 없다."""
    asked = {}
    for root in trees:
        title, previous = slide_title(root), ""
        for p in root.xpath("//a:p[not(ancestor::mc:Fallback)]", namespaces=NS):
            in_table = bool(p.xpath("ancestor::a:tc", namespaces=NS))
            for line in paragraph_lines(p)[0]:
                if not has_hangul("".join(element_text(e) for e in line)):
                    continue
                holder = etree.Element(A + "p")
                for e in line:
                    holder.append(copy.deepcopy(e))
                masked, placeholders, styles = mask_paragraph(holder)[:3]
                if masked not in asked:
                    asked[masked] = pool.submit(translate_masked, masked, placeholders, styles, call, title,
                                                "" if in_table else previous, glossary, max_tries)
                previous = masked
    return asked


def translate_pptx(src, dst, call, glossary=None, csv_path=None, progress=print, max_tries=3, at_once=1):
    """src를 번역해 dst로 저장하고 측정값을 돌려준다. 다른 파트는 바이트 그대로 복사한다. at_once는 동시에 보내는 요청 수."""
    pool = ThreadPoolExecutor(at_once)
    try:
        return _translate_pptx(src, dst, call, glossary, csv_path, progress, max_tries, pool)
    finally:
        pool.shutdown(cancel_futures=True)   # 오류로 멈추면 아직 보내지 않은 줄은 요청하지 않는다


def _translate_pptx(src, dst, call, glossary, csv_path, progress, max_tries, pool):
    started = time.time()
    with zipfile.ZipFile(src) as zin:
        names = [i.filename for i in zin.infolist()]
        data = {n: zin.read(n) for n in names}
    rows, cache = [], {}
    report = Counter()
    math_before, math_after = Counter(), Counter()
    parts = part_names(names)
    total = 0
    trees = {}
    for name in parts:
        root = etree.fromstring(data[name])
        trees[name] = root
        report["hangul_before"] += len(HANGUL.findall(visible_text(root)))
        math_before += math_texts(root)
        for p in root.xpath("//a:p[not(ancestor::mc:Fallback)]", namespaces=NS):
            total += sum(has_hangul("".join(element_text(e) for e in line)) for line in paragraph_lines(p)[0])
    asked = translate_ahead([trees[name] for name in parts], call, glossary, max_tries, pool)
    done = 0
    for index, name in enumerate(parts, 1):
        root = trees[name]
        for p in root.xpath("//a:p[not(ancestor::mc:Fallback)]", namespaces=NS):
            lines, breaks = paragraph_lines(p)
            changed = False
            outputs = []
            for line in lines:
                source = "".join(element_text(e) for e in line)
                if not has_hangul(source):
                    outputs.append(line)
                    continue
                done += 1
                holder = etree.Element(A + "p")
                for e in line:
                    holder.append(copy.deepcopy(e))
                masked, placeholders, styles, base, prefix = mask_paragraph(holder)
                hit = masked in cache
                if hit:
                    translated, tries, errors = cache[masked]
                else:
                    translated, tries, errors = asked[masked].result()
                    cache[masked] = (translated, tries, errors)
                report["paragraphs"] += 1
                if not hit:
                    report["unique_paragraphs"] += 1
                    report["model_retries"] += tries - 1
                if not errors:
                    try:
                        rebuild_paragraph(holder, translated, placeholders, styles, base, prefix)
                    except Exception as error:
                        errors = ["rebuild failed: %r" % (error,)]
                status = "failed" if errors else "ok"
                if errors:
                    report["failed_paragraphs"] += 1
                    outputs.append(line)
                    final = collapse(source).strip()
                else:
                    outputs.append(list(holder))
                    changed = True
                    final = collapse("".join(element_text(e) for e in holder)).strip()
                rows.append({
                    "slide": index, "status": status, "tries": tries, "repeat": int(hit),
                    "source": collapse(source).strip(), "masked_source": masked,
                    "masked_output": translated, "final_text": final, "errors": "; ".join(errors),
                })
                progress("[%d/%d] %d쪽 %s: %s" % (done, total, index, status, translated[:90]))
            if changed:
                write_lines(p, outputs, breaks)
        data[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        report["hangul_after"] += len(HANGUL.findall(visible_text(root)))
        math_after += math_texts(root)
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zout.writestr(info, data[info.filename], compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst) as b:
        media = [n for n in a.namelist() if n.startswith("ppt/media/")]
        report["media_total"] = len(media)
        report["media_changed"] = sum(a.read(n) != b.read(n) for n in media)
    missing = math_before - math_after
    extra = math_after - math_before
    report["math_total"] = sum(math_before.values())
    report["math_changed"] = sum(missing.values())
    report["math_extra"] = sum(extra.values())
    result = dict(report)
    result["hangul_remaining_pct"] = round(100 * report["hangul_after"] / max(report["hangul_before"], 1), 2)
    result["seconds"] = round(time.time() - started)
    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as handle:
            fields = ["slide", "status", "tries", "repeat", "source", "masked_source", "masked_output", "final_text", "errors"]
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    return result, rows

