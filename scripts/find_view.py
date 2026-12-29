"""
영상을 보고 슬라이드가 화면의 어디에 있는지, 무슨 색 펜으로 필기했는지 찾아 view.json에 적는다. 뒤의 단계들이 모두 이 값을 쓴다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\find_view.py                view.json이 이미 있으면 그대로 둔다 (사람이 고친 값을 덮어쓰지 않는다)
    python ..\\..\\scripts\\find_view.py --redo         다시 찾는다

필요한 것: lecture01.mp4
결과: view.json (view.py 설명 참고), work\\view\\frame.jpg (확인용 화면), work\\view\\check.jpg (찾은 영역과 펜 색을 그려 넣은 것)

슬라이드 영역을 찾는 방법:
    영상 전체에서 고르게 뽑은 화면들을 0.5초 뒤의 화면과 견주면 사람이 나오는 곳은 늘 움직이고, 슬라이드는 거의 움직이지 않는다.
    멀리 떨어진 화면끼리 견주면 슬라이드 안은 페이지가 바뀌며 달라진다. 그렇게 달라지는 곳을 모두 담으면서, 테두리가 영상 내내
    그 자리에 있는 가장 작은 사각형이 슬라이드다. 그런 테두리가 없으면 화면 전체를 슬라이드로 본다.
    슬라이드 안에 늘 움직이는 곳이 있으면 교수 얼굴 화면이 겹쳐 있는 것으로 보고, 그 자리는 원래 영상을 그대로 두게 적는다 (cover).

펜 색을 찾는 방법:
    1초 간격으로 보면서, 페이지는 그대로인데 조금씩 새로 생겨 몇 초 넘게 남아 있는 픽셀을 모은다. 글씨는 여러 초에 걸쳐 이어서 늘어나고
    슬라이드의 애니메이션은 한 번에 나타나므로 둘을 가를 수 있다. 모은 픽셀의 색을 묶어, 여러 번 쓰인 색을 펜으로 본다.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import view
from frames import WORKERS, cut_video, one_core, open_video, read_times, video_info

VIDEO = "lecture01.mp4"
FRAMES = 120                 # 영역을 찾을 때 볼 화면 수
GAP_SEC = 0.5                # 움직임을 볼 때 견줄 화면과의 간격
WIDE = 640                   # 영역은 이 너비로 줄인 화면에서 찾고, 테두리의 자리만 원래 크기에서 다시 잰다
MOVES, MOVES_FRAC = 10, 0.06 # 밝기가 이만큼 넘게 달라지면 움직인 것. 이 비율이 넘는 화면에서 움직였으면 늘 움직이는 곳
EDGE, EDGE_FRAC = 16, 0.7    # 밝기 차이가 이보다 크면 테두리. 이 비율이 넘는 화면에서 보이면 늘 있는 테두리
PLAIN, PLAIN_FRAC = 0.2, 0.4 # 한 가지 색이 화면의 이만큼이면 슬라이드가 나온 화면. 그런 화면이 이 비율보다 적으면 (바탕이 그림인 슬라이드) 가리지 않는다
COVERS = 0.985               # 슬라이드 사각형은 달라지는 곳의 이 비율 이상을 담아야 한다
SHAPES = (4 / 3, 16 / 9, 16 / 10)   # 흔한 슬라이드의 가로세로 비율

STAY = 4                     # 새로 생긴 픽셀이 이만큼(초) 그대로 있어야 필기로 본다 (지나가는 마우스 커서 제외)
INK_MAX = 0.02               # 1초 사이에 이보다 많이 달라졌으면 필기가 아니라 페이지가 바뀌거나 그림이 나타난 것
INK_MIN_PX = 12              # 1초에 이만큼은 생겨야 그리고 있는 것으로 센다 (너비 893픽셀 기준)
PEN_SEC, PEN_SHARE = 8, 0.04 # 이만큼(초) 넘게 쓰였고, 전체 필기의 이 비율을 넘어야 펜으로 본다
PLAIN_SEC = 25               # 검정, 회색, 흰색은 글자나 커서일 수 있어 더 오래 쓰였을 때만 펜으로 본다
PART_SEC = 120


# ---------- 슬라이드 영역 ----------

def sample(video):
    """고르게 뽑은 화면들과, 각각의 GAP_SEC초 뒤 화면 (너비 WIDE로 줄인 것)."""
    fps, length, w, h = video_info(video)
    cap, now, later = open_video(video), [], []
    small = lambda f: cv2.resize(f, (WIDE, round(h * WIDE / w)), interpolation=cv2.INTER_AREA)
    for t in np.linspace(min(1, length / 10), max(0, length - 3), FRAMES):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, a = cap.read()
        for _ in range(max(1, round(GAP_SEC * fps))): cap.grab()
        good, b = cap.retrieve()
        if ok and good: now.append(small(a)); later.append(small(b))
    cap.release()
    if len(now) < 5: raise SystemExit(f"영상에서 화면을 읽지 못했습니다: {video}")
    return np.array(now), np.array(later)


def blur_gray(frames):
    return np.array([cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (3, 3), 0) for f in frames]).astype(np.float32)


def runs(row, gap):
    """True가 이어지는 구간들. gap 이하로 끊긴 것은 잇는다."""
    at = np.flatnonzero(row)
    if not len(at): return []
    cut = np.flatnonzero(np.diff(at) > gap + 1)
    return list(zip(at[np.r_[0, cut + 1]], at[np.r_[cut, len(at) - 1]] + 1))


def long_edges(edge, least):
    """늘 있는 테두리(edge) 가운데 긴 것들의 자리 (세로 테두리 기준. 가로는 돌려서 넣는다)."""
    found = [x for x in range(edge.shape[1]) if any(b - a >= least for a, b in runs(edge[:, x], 4))]
    return [int(round((a + b - 1) / 2)) for a, b in runs(np.isin(np.arange(edge.shape[1]), found), 1)]


def plain_share(img):
    """가장 많은 색 하나가 화면에서 차지하는 비율. 슬라이드는 바탕색이 넓고, 카메라로 찍은 화면은 같은 벽이라도 색이 조금씩 다르다."""
    q = img.reshape(-1, 3).astype(np.int32) >> 2
    return np.bincount(q[:, 0] << 12 | q[:, 1] << 6 | q[:, 2]).max() / len(q)


def moving_boxes(moves):
    """늘 움직이는 곳(교수 화면)들의 사각형."""
    h, w = moves.shape
    core = cv2.morphologyEx((moves > MOVES_FRAC).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    core = cv2.morphologyEx(core, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(core)
    out = []
    for x, y, bw, bh, size in stats[1:]:
        if size > 0.003 * w * h and moves[y:y + bh, x:x + bw].max() > 3 * MOVES_FRAC: out.append((int(x), int(y), int(x + bw), int(y + bh)))
    return out


def find_slide(now, later):
    """줄인 화면에서 슬라이드 사각형과 교수 화면들을 찾는다: ((x0, y0, x1, y1), [움직이는 사각형, ...], 테두리를 찾았는지)"""
    a, b = blur_gray(now), blur_gray(later)
    _, H, W = a.shape
    slides = np.array([plain_share(f) > PLAIN for f in now])       # 교수만 크게 나온 화면에서 움직인 것은 세지 않는다. 슬라이드 위의 교수 화면만 찾는다
    if slides.mean() < PLAIN_FRAC: slides[:] = True
    moves = (np.abs(a - b) > MOVES)[slides].mean(axis=0)
    people = moving_boxes(moves)
    changes = (np.percentile(a, 95, axis=0) - np.percentile(a, 5, axis=0)) > 25
    ev = np.zeros((H, W), bool); ev[:, 1:-1] = (np.abs(a[:, :, 2:] - a[:, :, :-2]) > EDGE).mean(axis=0) > EDGE_FRAC
    eh = np.zeros((H, W), bool); eh[1:-1] = (np.abs(a[:, 2:] - a[:, :-2]) > EDGE).mean(axis=0) > EDGE_FRAC
    xs, ys = [0] + long_edges(ev, 0.25 * H) + [W], [0] + long_edges(eh.T, 0.25 * W) + [H]
    boxes = [person_frame(p, xs, ys, ev, eh) for p in people]
    for x0, y0, x1, y1 in boxes: changes[max(0, y0 - 3):y1 + 3, max(0, x0 - 3):x1 + 3] = False
    total = np.pad(changes.astype(np.int64).cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    whole = total[-1, -1]
    if whole < 50: return (0, 0, W, H), boxes, False

    def solid(line, lo, hi):
        """이 테두리가 사각형의 변만큼 이어지는지. 교수 화면과 맞닿은 곳은 거기 비친 것에 따라 테두리가 보였다 안 보였다 하므로 세지 않는다."""
        seen = line[lo:hi]
        return (seen >= 0).sum() >= 0.3 * (hi - lo) and seen[seen >= 0].mean() >= 0.7
    near_v = {x: ev[:, max(0, x - 2):x + 3].any(axis=1).astype(int) for x in xs}
    near_h = {y: eh[max(0, y - 2):y + 3].any(axis=0).astype(int) for y in ys}
    for x0, y0, x1, y1 in boxes:
        for x in xs:
            if x0 - 5 <= x <= x1 + 5: near_v[x][y0:y1] = -1
        for y in ys:
            if y0 - 5 <= y <= y1 + 5: near_h[y][x0:x1] = -1
    found = []
    for i, x0 in enumerate(xs):
        for x1 in xs[i + 1:]:
            if x1 - x0 < 0.3 * W: continue
            for j, y0 in enumerate(ys):
                for y1 in ys[j + 1:]:
                    if y1 - y0 < 0.3 * H or not 1.1 <= (x1 - x0) / (y1 - y0) <= 2.4: continue
                    if total[y1, x1] - total[y0, x1] - total[y1, x0] + total[y0, x0] < COVERS * whole: continue
                    if all(pos in (0, end) or solid(line[pos], lo, hi) for pos, end, line, lo, hi in
                           ((x0, W, near_v, y0, y1), (x1, W, near_v, y0, y1), (y0, H, near_h, x0, x1), (y1, H, near_h, x0, x1))):
                        found.append((x0, y0, x1, y1))
    if not found: return (0, 0, W, H), boxes, False
    size = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    off = lambda r: min(abs((r[2] - r[0]) / (r[3] - r[1]) / s - 1) for s in SHAPES)
    found.sort(key=size)
    # 슬라이드 서식의 띠나 표 테두리에 걸리지 않게, 조금 더 큰 것 가운데 흔한 비율의 사각형이 있으면 그것으로 본다
    usual = [r for r in found if off(r) < 0.025 and size(r) < 1.6 * size(found[0])]
    best = usual[0] if usual else found[0]
    # 거의 같은 크기의 사각형이 여럿이면 (슬라이드 맨 위의 얇은 띠를 넣은 것과 뺀 것 등) 비율이 가장 잘 맞는 것
    best = min([best] + [r for r in usual if size(r) < 1.15 * size(best) and r != (0, 0, W, H)], key=off)
    return best, boxes, best != (0, 0, W, H)


def person_frame(box, xs, ys, ev, eh):
    """움직이는 곳을 둘러싼 화면 테두리가 있으면 그 사각형까지 넓힌다 (사람 둘레의 배경까지가 교수 화면이다)."""
    H, W = ev.shape
    x0, y0, x1, y1 = box
    pad_x, pad_y = max(4, (x1 - x0) // 12), max(4, (y1 - y0) // 12)
    plain = max(0, x0 - pad_x), max(0, y0 - pad_y), min(W, x1 + pad_x), min(H, y1 + pad_y)
    best = None
    # 움직이는 곳의 끝이 화면을 길게 나누는 테두리(슬라이드의 변 등)와 맞닿아 있으면 그것이 교수 화면의 변이기도 하다
    touch = lambda lines, pos: [q for q in lines if abs(q - pos) <= 5]
    for X0 in [0] + touch(xs, x0) + [x for x in range(1, x0 + 1) if ev[y0:y1, x].mean() > 0.6]:
        for X1 in touch(xs, x1) + [x for x in range(x1 - 1, W - 1) if ev[y0:y1, x].mean() > 0.6] + [W]:
            for Y0 in [0] + touch(ys, y0) + [y for y in range(1, y0 + 1) if eh[y, x0:x1].mean() > 0.6]:
                for Y1 in touch(ys, y1) + [y for y in range(y1 - 1, H - 1) if eh[y, x0:x1].mean() > 0.6] + [H]:
                    big = (X1 - X0) * (Y1 - Y0)
                    if big <= 5 * (x1 - x0) * (y1 - y0) and (best is None or big < best[0]): best = big, (X0, Y0, X1, Y1)
    return best[1] if best else plain


def sharpen(video, rect, shape):
    """줄인 화면에서 찾은 사각형의 변을 원래 크기의 화면에서 다시 잰다. 변마다 밝기가 가장 크게 바뀌는 자리로 옮긴다."""
    _, length, W, H = video_info(video)
    k = W / shape[1]
    x0, y0, x1, y1 = (int(round(v * k)) for v in rect)
    x1, y1 = min(x1, W), min(y1, H)
    cap, dx, dy = open_video(video), 0, 0
    mx, my = (x1 - x0) // 10, (y1 - y0) // 10
    for t in np.linspace(length * 0.05, length * 0.95, 24):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, f = cap.read()
        if not ok: continue
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
        dx = dx + np.minimum(np.abs(np.diff(g[y0 + my:y1 - my], axis=1)), 60).mean(axis=0)      # dx[i]: i열과 i+1열 사이
        dy = dy + np.minimum(np.abs(np.diff(g[:, x0 + mx:x1 - mx], axis=0)), 60).mean(axis=1)
    cap.release()
    r = int(np.ceil(2 * k)) + 1

    def snap(diff, pos, end):
        if pos <= r or pos >= end - r: return 0 if pos <= r else end
        lo = max(0, pos - 1 - r)
        return lo + int(np.argmax(diff[lo:pos + r])) + 1
    return snap(dx, x0, W), snap(dy, y0, H), snap(dx, x1, W), snap(dy, y1, H)


# ---------- 펜 색 ----------

def new_ink(job):
    """한 구간에서 새로 생겨 남아 있는 픽셀들의 색: [(초, 픽셀 수, 색 표본), ...]"""
    video, start, end, (x, y, w, h), covers = job
    k = view.BASE_W / w
    size = (view.BASE_W, round(h * k)) if k < 0.9 else (w, h)
    least = INK_MIN_PX * min(1, 1 / k) ** 2
    hide = np.zeros((h, w), np.uint8)
    for a, b, c, d in covers: hide[max(0, b - y):max(0, b + d - y), max(0, a - x):max(0, a + c - x)] = 1
    hide = cv2.dilate(cv2.resize(hide, size, interpolation=cv2.INTER_NEAREST), np.ones((9, 9), np.uint8)) > 0
    # 펜의 가운데만 남아 있으면 되므로 줄인 화면으로 본다. held: [(초, 화면, 앞 화면과 달라진 곳), ...]
    cap, held, out, next_sec = open_video(video), [], [], start
    for t in read_times(cap, start, end):
        if t + 1e-3 < next_sec: continue
        ok, frame = cap.retrieve()
        if not ok: break
        crop = frame[y:y + h, x:x + w]
        held.append((t, cv2.resize(crop, size, interpolation=cv2.INTER_AREA) if size != (w, h) else crop.copy()))
        next_sec = max(next_sec, int(t)) + 1
        if len(held) < STAY + 2: continue
        (_, before), (sec, seen) = held[0], held[1]
        diff = lambda p, q: cv2.absdiff(p, q).max(axis=2)
        moved = diff(before, seen) > 40
        moved[hide] = False
        if least <= moved.sum() <= INK_MAX * moved.size and (diff(before, held[-1][1]) > 40).mean() < 4 * INK_MAX:
            stays = moved.copy()
            for _, q in held[2:]: stays &= diff(seen, q) < 30
            stays = stays.astype(np.uint8)
            core = cv2.erode(stays, np.ones((3, 3), np.uint8)) > 0          # 바탕과 섞인 가장자리를 뺀 선의 가운데
            if core.sum() < least: core = cv2.erode(stays, np.ones((2, 2), np.uint8)) > 0
            if core.sum() >= least:
                colors = seen[core]
                ground = np.median(before.reshape(-1, 3)[::97], axis=0)      # 필기를 지워 드러난 바탕은 뺀다
                colors = colors[np.abs(colors.astype(np.float32) - ground).max(axis=1) > 60]
                if len(colors) >= least:
                    pick = colors if len(colors) <= 300 else colors[np.linspace(0, len(colors) - 1, 300).astype(int)]
                    out.append((sec, len(colors), pick))
        held.pop(0)
    cap.release()
    return out


def find_pens(video, rect, covers, workers):
    """필기한 펜들의 색을 찾는다: [{"name", "color": [R, G, B]}, ...] 많이 쓴 것부터."""
    fps, length, _, _ = video_info(video)
    jobs = [(video, a, b, rect, covers) for a, b in cut_video(0.0, None, length, fps, PART_SEC)]
    with ProcessPoolExecutor(min(workers, len(jobs)), initializer=one_core) as pool:
        found = [q for part in pool.map(new_ink, jobs) for q in part]
    if not found: return [], found
    sec = np.concatenate([np.full(len(c), s) for s, _, c in found])
    weight = np.concatenate([np.full(len(c), n / len(c)) for _, n, c in found])
    bgr = np.concatenate([c for _, _, c in found])
    hsv = cv2.cvtColor(bgr[None], cv2.COLOR_BGR2HSV)[0].astype(int)
    vivid = (hsv[:, 1] >= 90) & (hsv[:, 2] >= 70)
    pens, left = [], vivid.copy()

    def lively(mask):
        """이 색을 쓴 초의 수. 앞뒤 2초 안에도 쓴 초만 센다 (한 번에 나타나는 슬라이드 애니메이션 제외)."""
        s, c = np.unique(sec[mask], return_counts=True)
        s = s[c >= 3]
        return int(((np.diff(s, prepend=-9) <= 2.5) | (np.diff(s, append=1e9) <= 2.5)).sum())
    while left.any():
        hist = np.bincount(hsv[left, 0], weights=weight[left], minlength=180)
        near = sum(np.roll(hist, d) for d in range(-6, 7))
        peak = int(near.argmax())
        mine = left & (np.abs((hsv[:, 0] - peak + 90) % 180 - 90) <= 12)
        if near[peak] < PEN_SHARE * weight.sum(): break
        if lively(mine) >= PEN_SEC: pens.append((float(weight[mine].sum()), pure(bgr[mine], hsv[mine])))
        left &= np.abs((hsv[:, 0] - peak + 90) % 180 - 90) > 16
    plain = hsv[:, 1] < 60
    for mask in (plain & (hsv[:, 2] < 90), plain & (hsv[:, 2] > 200)):
        if weight[mask].sum() >= 0.3 * weight.sum() and lively(mask) >= PLAIN_SEC:
            pens.append((float(weight[mask].sum()), np.median(bgr[mask], axis=0)))
    pens.sort(key=lambda p: -p[0])
    return [{"name": view.color_name(c[::-1]), "color": [int(round(v)) for v in c[::-1]]} for _, c in pens], found


def pure(bgr, hsv):
    """펜의 원래 색: 바탕과 섞인 가장자리를 빼고, 색이 가장 뚜렷한 픽셀들의 가운데값."""
    return np.median(bgr[hsv[:, 1] >= np.percentile(hsv[:, 1], 60)], axis=0)


# ---------- 확인용 그림 ----------

def best_frame(video, found, rect):
    """확인용으로 보여 줄 화면: 필기가 가장 많이 이어진 때, 필기가 없으면 영상의 가운데."""
    _, length, _, _ = video_info(video)
    t = length / 2
    if found:
        secs = np.array([s for s, _, _ in found]); score = np.array([n for _, n, _ in found])
        t = float(max(secs, key=lambda s: score[(secs > s - 40) & (secs <= s)].sum())) + 1
    cap = open_video(video)
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, f = cap.read()
    cap.release()
    return f if ok else None


def draw(frame, data):
    img, thick = frame.copy(), max(2, frame.shape[1] // 400)
    x, y, w, h = data["slide"]
    cv2.rectangle(img, (x, y), (x + w - 1, y + h - 1), (0, 170, 0), thick)
    for a, b, c, d in data["cover"]: cv2.rectangle(img, (a, b), (a + c - 1, b + d - 1), (0, 140, 255), thick)
    for n, p in enumerate(data["pens"]):
        s = frame.shape[0] // 18
        cv2.rectangle(img, (8 + n * (s + 8), 8), (8 + n * (s + 8) + s, 8 + s), tuple(int(v) for v in p["color"][::-1]), -1)
        cv2.rectangle(img, (8 + n * (s + 8), 8), (8 + n * (s + 8) + s, 8 + s), (255, 255, 255), 2)
    return img


def save_jpg(path, img):
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tofile(str(path))


def main():
    ap = argparse.ArgumentParser(description="영상에서 슬라이드 영역과 펜 색 찾기")
    ap.add_argument("--video", default=VIDEO)
    ap.add_argument("--redo", action="store_true", help="view.json이 있어도 다시 찾는다")
    ap.add_argument("--workers", type=int, default=WORKERS)
    args = ap.parse_args()
    if Path(view.FILE).exists() and not args.redo:
        print(f"{view.FILE}이 이미 있어 그대로 씁니다."); return
    if not Path(args.video).exists():
        raise SystemExit(f"영상을 찾지 못했습니다: {args.video}")
    _, _, W, H = video_info(args.video)
    now, later = sample(args.video)
    rect, people, framed = find_slide(now, later)
    shape = now.shape[1:3]
    if framed: x0, y0, x1, y1 = sharpen(args.video, rect, shape)
    else: x0, y0, x1, y1 = 0, 0, W, H
    slide = [x0, y0, x1 - x0, y1 - y0]
    k, cover = W / shape[1], []
    pad = round(0.006 * W)                            # 교수 화면의 가장자리가 남지 않게 조금 넓게 잡는다
    for a, b, c, d in people:                         # 슬라이드에 겹친 교수 화면
        a, b, c, d = max(x0, int(a * k) - pad), max(y0, int(b * k) - pad), min(x1, int(np.ceil(c * k)) + pad), min(y1, int(np.ceil(d * k)) + pad)
        if c - a > 0.02 * W and d - b > 0.02 * H: cover.append([a, b, c - a, d - b])
    print(f"영상 {W}x{H}, 슬라이드 {slide}" + ("" if framed else " (테두리를 찾지 못해 화면 전체로 봄)") + (f", 겹친 화면 {cover}" if cover else ""), flush=True)
    pens, found = find_pens(args.video, tuple(slide), cover, args.workers)
    print("펜: " + (", ".join(f"{p['name']} {tuple(p['color'])}" for p in pens) or "필기를 찾지 못함"), flush=True)
    data = {"frame": [W, H], "slide": slide, "cover": cover, "pens": pens, "checked": False}
    view.save(data)
    frame = best_frame(args.video, found, slide)
    if frame is not None:
        save_jpg(Path("work/view/frame.jpg"), frame)
        save_jpg(Path("work/view/check.jpg"), draw(frame, data))
    print(f"→ {view.FILE}, work/view/check.jpg")


if __name__ == "__main__":
    main()
