"""
필기 실시간 시뮬레이션: 녹화 영상을 실제 수업처럼 앞에서부터 한 번만 읽으면서, 프레임마다
페이지 확인 → 필기 추적 → 옮겨 그리기를 한 프로그램 안에서 하고, 화면을 --delay초 늦춰 내보낸다.
(4/4 미팅 2번. ink_events.py → make_pairs.py → align_phrases.py → move_ink.py로 나눠 하던 일을 한 번에 한다.)

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\realtime_ink.py --pairs api                 새 페이지가 뜨면 그 자리에서 짝 목록을 Claude API에 요청한다
    python ..\\..\\scripts\\realtime_ink.py --pairs prepared            수업 전에 만들어 둔 대응표(align\\)를 쓴다
    python ..\\..\\scripts\\realtime_ink.py --pairs replay              API 대신 저장된 응답과 그때 걸린 시간을 쓴다 (--pairs-log 폴더. 시험용)
    ... --start 12 --end 120                                           일부 구간만

필요한 것: lecture01.mp4, pages_ko\\, prepared_en\\, work\\lines\\, ffmpeg. 짝을 수업 중에 받으려면 pages\\, screen_spec.json도
           --pairs api: pip install anthropic, API 키는 프로젝트 폴더의 .env 파일에 적는다 (LECTURE_L10N_API_KEY=키)
결과 (runs\\rt_ink_<pairs>\\ 폴더):
    out.mp4        영문 화면 + 옮긴 필기 (화면을 --delay초 늦춰 내보낸 것)
    strokes.csv    획마다: 언제 그렸고 언제 대상이 정해졌는지, 어느 영어 구로 옮겼는지, 제자리에 보인 시간
    pages.csv      페이지마다: 처음 뜬 시각, 짝 목록이 준비된 시각, 요청 횟수, 짝 수
    summary.txt    집계와 프레임 처리 시간
    pairs\\, align\\  받은 응답과 그것으로 만든 대응표 (--pairs api, replay)

실시간 규칙: 매 프레임에서 그 시각까지 들어온 화면만 쓴다. 영상은 한 번만 읽고, 미리 만든 필기 표는 쓰지 않는다.
    획: 다 그린 뒤 0.8초 동안 더 자라지 않으면 대상을 정하고, 그때부터 영어 자리로 옮겨 그린다.
    짝 목록: 페이지가 처음 뜬 순간 요청을 보내고, 응답을 기다리는 동안에도 필기 추적은 계속한다.
             응답이 와서 대응표가 만들어지면 그때까지 쌓인 획을 한꺼번에 옮긴다. 다시 본 페이지는 만들어 둔 것을 바로 쓴다.
    화면 지연: 프레임을 --delay초 붙들고 있다가 내보낸다. 그 사이에 대상이 정해진 획은 처음부터 영어 자리에 그려진다.
    시간 맞추기: 요청이 걸려 있는 동안은 영상 시각이 실제 시각보다 앞서 가지 않게 기다린다.
                 응답은 "요청한 영상 시각 + 실제로 걸린 시간"부터 쓴다 (컴퓨터가 영상보다 빨리 돌아도 응답 시간이 그대로 반영된다).
"""
import argparse
import csv
import json
import re
import subprocess
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "screen"))
import align_phrases   # noqa: E402  대응표
import builds          # noqa: E402  하나씩 나타나는 슬라이드
import ink_events      # noqa: E402  필기 추적
import make_pairs      # noqa: E402  짝 목록 요청
import move_ink        # noqa: E402  옮겨 그리기
from frames import color_args   # noqa: E402

RECT = ink_events.RECT
STATUS_SEC = 5.0       # 짝 목록이 준비됐다는 표시를 화면에 남겨 두는 시간
FONT_DIFF_MAX = 0.01   # 다시 써넣은 영문 화면이 만들어 둔 화면과 이 비율 넘게 다르면 글꼴이 다른 컴퓨터로 본다
                       # (글꼴이 같아도 라이브러리 판에 따라 글자 가장자리가 0.2%쯤 다르다. 글꼴이 다르면 글자 전체가 달라진다)


def mmss(t):
    return f"{int(t) // 60:02d}:{t % 60:04.1f}"


def prepare(name, args, spec, client, prepared_en):
    """한 페이지의 짝 목록을 받아 대응표를 만든다 (다른 스레드에서 돈다). 필기 추적은 이 일을 기다리지 않는다."""
    tic = time.time()
    img, en_img, infos = align_phrases.load_page(name, args.pages, args.lines, spec)
    log = {"model": args.model, "effort": args.effort, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0, "responses": []}
    if not infos:                   # 영어로 바꾼 문단이 없는 페이지: 요청할 것이 없다
        entries, problems = [], []
    elif args.pairs == "replay":    # 저장된 응답을 그때 걸린 시간과 함께 쓴다
        saved = json.load(open(Path(args.pairs_log) / f"{args.partial.get(name, name)}.json", encoding="utf-8"))
        texts = saved.get("responses") or [saved["response"]]
        full = args.partial.get(name, name)      # 글머리표가 덜 나타난 페이지면 다 나타난 페이지의 응답에서 이 화면에 보이는 문단만 쓴다
        whole, _, every = align_phrases.load_page(full, args.pages, args.lines, spec) if full != name else (img, None, infos)
        entries, problems = make_pairs.check(whole, every, make_pairs.parse(texts[-1]))
        entries = [e for e in entries if e["lines"] in [q["lines"] for q in infos]]
        log.update(model=saved.get("model"), effort=saved.get("effort"), input_tokens=saved.get("input_tokens", 0),
                   output_tokens=saved.get("output_tokens", 0), seconds=float(saved["seconds"]), responses=texts)
    else:
        page_img, rows_img, prompt = make_pairs.prompt_parts(img, infos, args.image_scale)
        extra = {"output_config": {"effort": args.effort}} if args.effort else {}
        entries, problems = make_pairs.ask(client, args.model, extra, img, infos, page_img, rows_img, prompt, log)
    paras, notes = align_phrases.build_table(img, infos, [{k: e[k] for k in ("lines", "ko", "pairs")} for e in entries])
    wall = time.time() - tic
    # 걸린 시간: api는 실제로 걸린 시간 전부, replay는 저장된 응답 시간 + 지금 대응표를 만드는 데 걸린 시간
    elapsed = wall if args.pairs == "api" else log["seconds"] + wall
    differ = (np.abs(en_img.astype(np.int16) - prepared_en.astype(np.int16)).max(axis=2) > 40).mean() if en_img.shape == prepared_en.shape else 1.0
    return {"name": name, "paras": paras, "entries": entries, "problems": problems, "notes": notes, "log": log, "elapsed": elapsed,
            "same_font": bool(differ <= FONT_DIFF_MAX)}


class Job:
    """한 페이지의 짝 목록 준비 상태."""

    def __init__(self, no, t_req, future):
        self.no, self.t_req, self.wall_req, self.future = no, t_req, time.time(), future
        self.elapsed = self.ready = self.result = None     # 걸린 시간(초), 쓸 수 있게 된 영상 시각, 결과
        self.active, self.error = False, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--pages-ko", default="pages_ko", help="페이지를 알아보는 기준 화면 폴더")
    ap.add_argument("--pages-en", default="prepared_en", help="미리 만들어 둔 영문 화면 폴더")
    ap.add_argument("--lines", default="work/lines", help="글자 줄 위치 폴더 (detect_lines.py 결과)")
    ap.add_argument("--pages", default="pages"); ap.add_argument("--spec", default="screen_spec.json")
    ap.add_argument("--pairs", choices=["api", "replay", "prepared"], default="api",
                    help="짝 목록을 어디서 얻는지. api: 새 페이지가 뜨면 Claude API에 요청, replay: 저장된 응답과 걸린 시간을 씀, prepared: 수업 전에 만든 대응표")
    ap.add_argument("--align", default="align", help="prepared: 만들어 둔 대응표 폴더 (page_XX.json)")
    ap.add_argument("--pairs-log", default="work/pairs_live", help="replay: make_pairs.py가 남긴 기록 폴더 (page_XX.json의 responses, seconds)")
    ap.add_argument("--model", default="claude-opus-5-5", help="api: claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5(기본)")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default=None, help="api: 모델이 생각하는 양 (기본: 모델 기본값)")
    ap.add_argument("--image-scale", type=int, default=2, help="api: 모델에 보낼 화면 확대 배율")
    ap.add_argument("--delay", type=float, default=4.0, help="학생 화면을 늦춰 내보내는 시간(초)")
    ap.add_argument("--start", type=float, default=0.0); ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--name", default=None, help="결과 폴더 이름 (기본: rt_ink_<pairs>)")
    args = ap.parse_args()

    # ---------- 준비: 페이지마다 추적용 기준 화면과 그리기용 영문 화면 ----------
    pages, inks, names, tables = [], {}, {}, {}
    for f in sorted(Path(args.pages_ko).glob("page_*.png")):
        no = int(re.findall(r"\d+", f.stem)[-1])
        enf, lf = Path(args.pages_en) / f.name, Path(args.lines) / (f.stem + ".json")
        ko, en = move_ink.imread_any(f), move_ink.imread_any(enf) if enf.exists() else None
        pages.append(ink_events.Page(no, ko, en, json.load(open(lf, encoding="utf-8")) if lf.exists() else []))
        names[no] = f.stem
        if en is not None:
            inks[no] = move_ink.PageInk(no, ko, en, None, [])
            inks[no].ready = float("inf")                    # 대응표가 생기기 전에는 아무것도 옮기지 않는다
            af = Path(args.align) / (f.stem + ".json")
            if args.pairs == "prepared" and af.exists():     # 수업 전에 만든 대응표는 처음부터 쓸 수 있다
                paras = json.load(open(af, encoding="utf-8"))["paras"]
                tables[no] = {"paras": paras, "by_id": {p["id"]: p for pa in paras for p in pa["pairs"]}}
                inks[no].ready = 0.0
    if not pages:
        raise SystemExit(f"기준 화면(page_XX.png)을 찾지 못했습니다: {Path(args.pages_ko).resolve()}  (차시 폴더에서 실행했는지 확인하세요)")
    spec, args.partial = builds.expand(json.load(open(args.spec, encoding="utf-8")), args.pages, args.lines) if args.pairs != "prepared" else ({}, {})
    client = make_pairs.make_client() if args.pairs == "api" else None
    pool = ThreadPoolExecutor(max_workers=4) if args.pairs != "prepared" else None

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"영상을 열지 못했습니다: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    if args.start > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, args.start - 2) * 1000)
    x, y, w, h = RECT
    out = Path("runs") / (args.name or f"rt_ink_{args.pairs}")
    out.mkdir(parents=True, exist_ok=True)
    tmp = str(out / "out_video_only.mp4")
    writer = cv2.VideoWriter(tmp, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)

    tr = ink_events.Tracker(pages, fps)
    buf = deque()                                  # 아직 내보내지 않은 프레임: (시각, 프레임, 페이지 번호)
    jobs, records, plan_of, waiting = {}, {}, {}, {}   # 페이지 → 짝 준비 상태 / 획 → 기록 / 획 → 옮길 계획 / 페이지 → 대응표를 기다리는 획
    first_t, count, known, habits = None, 0, {}, move_ink.PenHabits()
    ms_total, ms_draw, waited = [], [], 0.0        # 프레임 처리 시간(전체, 그중 그리기), 응답을 기다리느라 멈춘 시간
    wall_start = time.time()

    def plan(st, now):
        """대상이 정해진 획 하나를 대응표에서 찾아, 옮겨 갈 영어 구가 있으면 옮길 계획을 세운다."""
        pg, tb = inks.get(st["page"]), tables.get(st["page"])
        if pg is None or tb is None: return
        rows = align_phrases.strokes_on_pairs([st], st["page"], tb["paras"])
        if not rows: return                        # 페이지에 들어올 때 이미 있던 필기
        r, rec = rows[0], records[st["id"]]
        rec.update(pairs=r["pairs"], ko=r["ko"], en=r["en"], drawing=r["drawing"])
        if r["move"] and r["pairs"] and not r["drawing"]:
            p = move_ink.plan_stroke(st, [tb["by_id"][i] for i in r["pairs"]], (h, w), pg.text, habits.width(st["pen"]))
            pg.live_plans.append(p); pg.live_targets[st["id"]] = r; plan_of[st["id"]] = p
            pg.measure_width(pg.live_plans)
            rec["go"] = max(st["decided"], pg.ready if pg.ready != float("inf") else now)

    def activate(job, now):
        """도착한 짝 목록을 쓰기 시작한다. 그때까지 쌓인 획을 한꺼번에 옮긴다."""
        res, pg = job.result, inks[job.no]
        job.active, job.ready = True, job.t_req + job.elapsed
        tables[job.no] = {"paras": res["paras"], "by_id": {p["id"]: p for pa in res["paras"] for p in pa["pairs"]}}
        pg.ready = job.ready
        held = waiting.pop(job.no, [])
        for st in held:
            if st["erased"] is None or st["erased"] + 0.5 >= now - args.delay:    # 이미 화면에서 사라진 획은 옮길 것이 없다
                plan(st, now)
        moved = sum(1 for st in held if st["id"] in plan_of)
        n_pairs = len(tables[job.no]["by_id"])
        print(f"[{mmss(now)}] {job.no}페이지 짝 목록 준비됨: {job.elapsed:.1f}초 걸림, 요청 {len(res['log']['responses'])}번, 짝 {n_pairs}개"
              f" → 그동안 쌓인 획 {len(held)}개 중 {moved}개를 옮김", flush=True)
        if not res["same_font"]:
            print(f"  [주의] 이 컴퓨터의 글꼴로 다시 써넣은 영문 화면이 {args.pages_en}와 다릅니다. 영어 구의 위치가 어긋날 수 있습니다.", flush=True)
        for q in res["problems"]:
            print("  [확인] " + q, flush=True)
        (out / "pairs").mkdir(exist_ok=True); (out / "align").mkdir(exist_ok=True)
        json.dump(dict(res["log"], seconds=round(res["log"]["seconds"], 1), elapsed=round(job.elapsed, 1), problems=res["problems"],
                       requested_at=round(job.t_req, 2), ready_at=round(job.ready, 2)),
                  open(out / "pairs" / f"{res['name']}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump({"page": res["name"], "paras": res["paras"]}, open(out / "align" / f"{res['name']}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    def emit(t, frame, no):
        """프레임 하나를 내보낸다. 지금까지 알게 된 것으로 영문 화면 위에 필기를 얹는다."""
        pg = inks.get(no)
        if pg is not None:
            crop = frame[y:y + h, x:x + w]
            a = pg.alpha(crop)
            for n, color in move_ink.pen_colors(pg, crop, known).items():   # 펜 색을 영상에서 잰다
                known[n] = move_ink.COLORS[n] = color
            frame[y:y + h, x:x + w] = pg.compose(crop, a, t, args.delay, live=True)
            job = jobs.get(no)
            if job is not None:                    # 슬라이드 위 빈 띠에 짝 목록의 상태를 적는다
                text = ""
                if job.error is not None: text = "phrase pairs not available for this page"
                elif not job.active: text = f"finding phrase pairs for this page... {max(0.0, t + args.delay - job.t_req):.0f} s"
                elif t + args.delay < job.ready + STATUS_SEC: text = f"phrase pairs ready ({job.elapsed:.0f} s after the page appeared)"
                if text:
                    cv2.putText(frame, text, (x + 2, y - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (210, 210, 210), 1, cv2.LINE_AA)
        writer.write(frame)

    def collect(now):
        """추적기가 이번 프레임에 알려 준 것: 대상이 정해진 획, 지워진 획."""
        for st in tr.closed:
            if st["page"] in inks:                 # 펜의 굵기와, 글자가 필기 위로 비치는지를 획마다 배운다
                habits.learn(st, inks[st["page"]]); move_ink.UNDER[:] = habits.under()
            records[st["id"]] = {"st": st, "go": None, "pairs": [], "ko": "", "en": "", "drawing": False}
            if st["page"] in tables: plan(st, now)
            elif st["page"] in jobs: waiting.setdefault(st["page"], []).append(st)
        tr.closed.clear()
        for st in tr.erased:
            if st["id"] in plan_of: plan_of[st["id"]]["erased"] = st["erased"]
        tr.erased.clear()

    # ---------- 영상을 앞에서부터 한 번만 읽는다 ----------
    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if t + 1e-3 < args.start: continue
        if args.end is not None and t >= args.end: break
        ok, frame = cap.retrieve()
        if not ok: break
        if first_t is None: first_t = t
        count += 1
        tic = time.perf_counter()

        # 1) 페이지 확인과 필기 추적
        tr.feed(t, frame[y:y + h, x:x + w])
        cur = tr.cur
        no = cur.no if cur is not None else None

        # 2) 처음 뜬 페이지면 짝 목록을 요청한다 (응답은 뒤에서 기다린다)
        if pool is not None and no is not None and no not in jobs and no in inks and not cur.skip and names[no] in spec:
            jobs[no] = Job(no, t, pool.submit(prepare, names[no], args, spec, client, inks[no].en8.astype(np.uint8)))
            print(f"[{mmss(t)}] {no}페이지가 처음 뜸 → 짝 목록 요청", flush=True)

        # 3) 도착한 짝 목록을 반영한다
        for job in jobs.values():
            if not job.active and job.error is None and job.future.done():
                if job.result is None:
                    try:
                        job.result = job.future.result(); job.elapsed = job.result["elapsed"]
                    except Exception as e:           # 요청이 실패해도 추적과 화면은 계속 간다. 이 페이지의 필기는 제자리에 남는다
                        job.error = e
                        print(f"[{mmss(t)}] {job.no}페이지 짝 목록을 받지 못함 ({type(e).__name__}: {e}). 이 페이지의 필기는 제자리에 둠", flush=True)
                        continue
                if t >= job.t_req + job.elapsed:
                    activate(job, t)

        # 4) 대상이 정해진 획은 옮길 계획을 세운다
        collect(t)

        # 5) --delay초 지난 프레임을 내보낸다
        buf.append((t, frame, no))
        tic2 = time.perf_counter()
        while buf and buf[0][0] <= t - args.delay + 1e-6:
            emit(*buf.popleft())
        toc = time.perf_counter()
        ms_total.append((toc - tic) * 1000); ms_draw.append((toc - tic2) * 1000)

        # 6) 요청이 걸려 있는 동안은 영상 시각이 실제 시각보다 앞서 가지 않게 한다
        lead = max(((t - job.t_req) - (time.time() - job.wall_req) for job in jobs.values() if not job.future.done()), default=0.0)
        lead = min(lead, 1.0)                        # 한 번에 오래 멈추지 않는다 (다음 프레임에서 다시 본다)
        if lead > 0:
            time.sleep(lead); waited += lead
        if count % int(fps * 300) == 0:
            print(f"  {count / fps / 60:.0f}분 분량 처리", flush=True)

    cap.release()
    if first_t is None:
        raise SystemExit("처리한 프레임이 없습니다. --start, --end 값을 확인하세요.")
    t_end = first_t + count / fps
    tr.finish(t_end)
    collect(t_end)
    while buf:
        emit(*buf.popleft())
    writer.release()
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)
    wall_run = time.time() - wall_start

    # ---------- 기록 ----------
    kept = sorted((s for s in tr.strokes.values() if not s.get("noise") and "shape" in s), key=lambda s: (s["t0"], s["id"]))
    final_id = {s["id"]: n + 1 for n, s in enumerate(kept)}       # ink_events.py와 같은 번호
    rows = []
    for s in kept:
        rec = records.get(s["id"], {"go": None, "pairs": [], "ko": "", "en": "", "drawing": False})
        target = s["kind"] in move_ink.MOVE_KINDS
        result = "" if not target else ("옮김" if rec["go"] is not None else
                                        "그림·글씨라 제자리" if rec["drawing"] else "대응표 없음" if s["page"] not in tables else "짝 없음")
        rows.append({"id": final_id[s["id"]], "page": s["page"], "start": f"{s['t0']:.2f}", "end": f"{s['t1']:.2f}", "decided": f"{s['decided']:.2f}",
                     "erased": "" if s["erased"] is None else f"{s['erased']:.2f}", "shape": ink_events.SHAPE_KO[s["shape"]], "kind": ink_events.KIND_KO[s["kind"]],
                     "result": result, "moved_at": "" if rec["go"] is None else f"{rec['go']:.2f}",
                     "in_place_sec": "" if rec["go"] is None else f"{max(0.0, rec['go'] - s['t0']):.2f}", "ko": rec["ko"], "en": rec["en"]})
    with open(out / "strokes.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["id"]); wr.writeheader(); wr.writerows(rows)
    first_seen = {}
    for v in tr.visits: first_seen.setdefault(v["page"], v["start"])
    with open(out / "pages.csv", "w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f); wr.writerow(["page", "first_shown", "pairs_requested", "pairs_ready", "seconds", "requests", "pairs", "strokes_moved"])
        for no in sorted(first_seen):
            job, tb = jobs.get(no), tables.get(no)
            moved = sum(1 for r in rows if r["page"] == no and r["result"] == "옮김")
            wr.writerow([no, f"{first_seen[no]:.2f}", "" if job is None else f"{job.t_req:.2f}", "" if job is None or not job.active else f"{job.ready:.2f}",
                         "" if job is None or job.elapsed is None else f"{job.elapsed:.1f}",
                         "" if job is None or job.result is None else len(job.result["log"]["responses"]), "" if tb is None else len(tb["by_id"]), moved])

    moved = [r for r in rows if r["result"] == "옮김"]
    target = [r for r in rows if r["result"]]
    L = [f"구간 {mmss(first_t)} ~ {mmss(t_end)}, 프레임 {count}장 ({fps:.0f}fps), 짝 목록: {args.pairs}, 화면 지연 {args.delay:g}초",
         f"획 {len(rows)}개, 그중 옮길 대상 {len(target)}개 → 옮긴 획 {len(moved)}개"]
    for why in ("짝 없음", "그림·글씨라 제자리", "대응표 없음"):
        n = sum(1 for r in target if r["result"] == why)
        if n: L.append(f"  제자리에 둔 획 ({why}): {n}개")
    if moved:
        wait = np.array([float(r["in_place_sec"]) for r in moved])
        L.append(f"화면 {args.delay:g}초 지연: {int((wait <= args.delay).sum())}개가 처음부터 영어 자리에 그려지고, {int((wait > args.delay).sum())}개는 제자리에 보였다가 옮겨짐"
                 f" (가장 오래 {wait.max():.1f}초)")
    if jobs:
        L += ["", "짝 목록 (페이지가 처음 뜬 시각 → 준비된 시각)"]
        for no, job in sorted(jobs.items()):
            if job.active:
                L.append(f"  {no}페이지: {job.t_req:.1f}초 → {job.ready:.1f}초 ({job.elapsed:.1f}초, 요청 {len(job.result['log']['responses'])}번, 짝 {len(tables[no]['by_id'])}개)")
            elif job.error is not None:
                L.append(f"  {no}페이지: {job.t_req:.1f}초에 요청, 받지 못함 ({type(job.error).__name__})")
            else:
                L.append(f"  {no}페이지: {job.t_req:.1f}초에 요청, 영상이 끝날 때까지 준비되지 않음")
        tok_in = sum(j.result["log"]["input_tokens"] for j in jobs.values() if j.result); tok_out = sum(j.result["log"]["output_tokens"] for j in jobs.values() if j.result)
        L.append(f"  토큰 합계: 입력 {tok_in}, 출력 {tok_out}" + ("  (저장된 응답의 기록)" if args.pairs == "replay" else ""))
    budget = 1000 / fps
    L += ["", "프레임 처리 시간 (영상 읽기와 저장은 빼고, 추적 + 계획 + 그리기)",
          f"  전체: 평균 {np.mean(ms_total):.1f}ms, 상위 1% {np.percentile(ms_total, 99):.1f}ms, 최대 {np.max(ms_total):.1f}ms (한 프레임에 쓸 수 있는 시간 {budget:.0f}ms)",
          f"  한도를 넘긴 프레임: {int((np.array(ms_total) > budget).sum())}장 / {count}장",
          f"  그중 그리기: 평균 {np.mean(ms_draw):.1f}ms" + (f", 필기 추적: 평균 {np.mean(tr.frame_ms):.1f}ms" if tr.frame_ms else ""),
          f"  실행에 걸린 시간: {wall_run:.0f}초 (영상 {count / fps:.0f}초 분량" + (f", 응답을 기다리느라 멈춘 시간 {waited:.0f}초 포함)" if waited else ")")]
    if tr.unknown:
        L.append(f"  어느 페이지인지 알 수 없던 프레임: {tr.unknown}장")
    text = "\n".join(L)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)

    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", tmp, "-ss", f"{first_t:.3f}", "-t", f"{count / fps:.3f}", "-i", args.video,
                    "-map", "0:v", "-map", "1:a?", *color_args(args.video), "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out / "out.mp4")], check=True)
    Path(tmp).unlink(missing_ok=True)
    print(f"\n완료 → {out}  (out.mp4, strokes.csv, pages.csv, summary.txt)")


if __name__ == "__main__":
    main()
