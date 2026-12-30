"""
강의자료 파일 없이, 영상만 보고 "몇 초에 몇 페이지가 떠 있는지" 표(timeline.csv)를 만든다.
강의자료가 있으면 build_timeline.py가 슬라이드 그림과 견주어 같은 표를 만든다.

사용법 (차시 폴더에서):
    python ..\\..\\scripts\\find_pages.py

필요한 것: lecture01.mp4, view.json (find_view.py 결과: 슬라이드 영역과 펜 색)
결과: timeline.csv (칸은 build_timeline.py와 같다. score는 그 페이지의 첫 화면과 닮은 정도, margin은 다음으로 닮은 페이지와의 차이),
      work\\check\\ (구간마다 [구간 끝 무렵의 화면 | 그 페이지의 첫 화면])

방법:
    1초마다 한 장씩 보고, 필기를 뺀 나머지가 지금 페이지와 같으면 같은 페이지, 다르면 앞에 나온 페이지 가운데서 찾고, 없으면 새 페이지로 친다.
    넘어가는 도중의 화면을 페이지로 세지 않도록, 다음 1초에도 그대로인 화면만 새 페이지로 본다.
    글머리표가 하나씩 나타나는 슬라이드는 나타날 때마다 새 페이지가 된다 (화면에 보이는 만큼만 영어로 바꿔야 하기 때문이다).
    페이지 번호는 처음 나온 순서다.
    슬라이드의 글자색이 펜과 비슷할 수 있으므로 (남색 글자와 파란 펜 등), 페이지가 처음 나왔을 때 이미 있던 펜 색은 그 페이지의 글자로 본다.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import cv2
import numpy as np

import build_timeline as bt
import view
from frames import WORKERS, one_core, open_video, read_times, video_info
from view import RECT, SMALL

SAME = 0.95          # 상관계수가 이 이상이고 필기 밖에서 다른 픽셀이 view.NEW_PX 이하면 같은 페이지
BURST = 0.01         # 펜 색이 1초 사이에 화면의 이만큼 넘게, 이만큼 많은 조각으로 나타나면 필기가 아니라, 펜과 같은 색 글자로 된 새 페이지로 본다
BURST_PARTS = 12     # (필기는 1초에 몇 획뿐이다. 형광펜은 넓게 칠해도 한 덩어리다)
PASSING = 3          # 화면이 이만큼(초) 넘게 계속 달라지면 넘어가는 도중이 아니라, 움직이는 그림이 있는 페이지이거나 재생 중인 영상이다
MOVING = 0.4         # 움직이는 곳이 화면의 이 비율 이하면 나머지로 페이지를 알아본다
PART_SEC = 60


def read_part(job):
    """한 구간에서 1초마다 한 장: ([(초, 줄인 화면의 JPEG, 필기 자리), ...], 마지막 프레임 시각)"""
    video, start, end = job
    one_core()
    x, y, w, h = RECT
    out, next_sec, last_t, cap = [], start, 0.0, open_video(video)
    for last_t in read_times(cap, start, end):
        if last_t + 1e-3 < next_sec: continue
        ok, frame = cap.retrieve()
        if not ok: break
        sec = max(next_sec, int(last_t)); next_sec = sec + 1
        crop = frame[y:y + h, x:x + w]
        small = cv2.resize(crop, SMALL, interpolation=cv2.INTER_AREA)
        ink = cv2.resize(view.pen_mask(crop), SMALL, interpolation=cv2.INTER_AREA) > 30      # 가는 선은 줄이면 색이 옅어지므로 원래 크기에서 찾는다
        out.append((sec, cv2.imencode(".png", small, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1], np.packbits(ink)))
    cap.release()
    return out, last_t


class Screen:
    """1초마다 본 화면 한 장. 긴 영상에서 메모리가 모자라지 않게, 압축한 채로 들고 있다가 볼 때 푼다."""

    def __init__(self, sec, png, ink):
        self.sec, self.png, self.packed = sec, png, ink

    color = property(lambda self: opened(self)[0])
    gray = property(lambda self: opened(self)[1])
    ink = property(lambda self: opened(self)[2])


@lru_cache(maxsize=8)
def opened(s):
    color = cv2.imdecode(s.png, cv2.IMREAD_COLOR)
    return color, bt.prep(color), np.unpackbits(s.packed, count=SMALL[0] * SMALL[1]).reshape(SMALL[1], SMALL[0]).astype(np.uint8) * 255


class Page:
    """지금까지 나온 페이지 하나. own은 처음 나왔을 때 이미 있던 펜 색 (이 페이지의 글자). moving은 늘 움직여서 비교하지 않는 곳."""

    def __init__(self, s, moving=None):
        self.gray, self.color, self.own, self.moving = s.gray, s.color, cv2.dilate(s.ink, np.ones((5, 5), np.uint8)), moving
        self.ground = view.Ground(s.color)

    def drawn(self, s):
        """이 화면에서 필기로 볼 자리."""
        return s.ink & cv2.bitwise_not(self.own)

    def compare(self, s, moving=None):
        """(닮은 정도, 필기 밖에서 다른 픽셀 수). moving: 이 화면에서 움직이고 있어 비교하지 않을 곳"""
        colored = self.ground.ink(s.ink, s.color)
        ink = colored & cv2.bitwise_not(self.own)
        keep = cv2.dilate(ink, np.ones((3, 3), np.uint8)) == 0
        if bt.COVER is not None: keep &= ~bt.COVER
        for m in (self.moving, moving):
            if m is not None: keep &= ~m; ink = ink | m.astype(np.uint8) * 255
        if keep.sum() < 100: return 0.0, 1 << 30
        return view.likeness(s.gray[keep], self.gray[keep]), view.residue(s.gray, self.gray, ink, colored)


def burst(page, before, s):
    """이 페이지에 없던 펜 색 글자가 한꺼번에 많이 나타났는지."""
    fresh = page.drawn(s) & cv2.bitwise_not(cv2.dilate(before.ink, np.ones((5, 5), np.uint8)))
    if bt.COVER is not None: fresh[bt.COVER] = 0
    return (fresh > 0).mean() > BURST and cv2.connectedComponents(fresh)[0] > BURST_PARTS


def moving_part(shots):
    """이어진 화면들에서 계속 달라지는 곳. 그런 곳이 너무 넓으면 (영상을 틀어 놓은 것 등) None."""
    m = np.zeros((SMALL[1], SMALL[0]), np.uint8)
    for a, b in zip(shots, shots[1:]): m |= (np.abs(a.gray - b.gray) > 25).astype(np.uint8)
    m = cv2.dilate(m, np.ones((9, 9), np.uint8))
    return m > 0 if m.mean() <= MOVING else None


def same(look):
    return look[0] >= SAME and look[1] <= view.NEW_PX


def find_pages(screens):
    """화면을 차례로 보며 페이지를 나눈다: ([(초, 페이지 순번, 닮은 정도, 필기량), ...], 페이지 목록)"""
    pages, rows, cur, passing, last = [], [], None, 0, None      # passing: 넘어가는 도중이라 아직 어느 페이지인지 모르는 화면 수, last: 지금 페이지를 마지막으로 본 화면
    for n, s in enumerate(screens):
        look = pages[cur].compare(s) if cur is not None else (0.0, 0)
        text = cur is not None and same(look) and burst(pages[cur], last, s)
        if cur is None or not same(look) or text:
            after = screens[n + 1] if n + 1 < len(screens) else None
            new = Page(s)
            steady = after is not None and same(new.compare(after))
            if not steady and after is not None and passing >= PASSING:       # 한참 동안 멈추지 않는다: 움직이는 곳을 빼고 본다
                new.moving = moving_part(screens[n - PASSING:n + 2])
                steady = new.moving is not None and same(new.compare(after))
            if steady or cur is None:
                looks = [p.compare(s, new.moving) for p in pages]
                old = [k for k, q in enumerate(looks) if same(q) and not (text and (k == cur or burst(pages[k], last, s)))]
                if old: cur = min(old, key=lambda k: looks[k][1]); look = looks[cur]
                else: pages.append(new); cur = len(pages) - 1; look = (1.0, 0)
                if old and new.moving is not None: pages[cur].moving = new.moving
                # 넘어가던 화면은 넘어간 페이지로 친다. 영상을 틀어 놓은 것처럼 길었으면 마지막 몇 초만 그렇게 하고, 그 앞은 앞 페이지에 둔다
                back = passing if passing <= PASSING or new.moving is not None else 1
                for k in range(len(rows) - back, len(rows)): rows[k] = (rows[k][0], cur) + rows[k][2:]
                passing, last = 0, s
            else: passing += 1
        else: passing, last = 0, s
        rows.append((s.sec, cur, look[0], float((s.ink > 0).mean())))
    return rows, pages


def tidy(rows, pages):
    """영상 맨 앞의 넘어가던 화면처럼 잠깐만 나온 페이지를 없애고, 나온 순서대로 번호를 다시 매긴다."""
    merged = bt.merge_rows([(sec, k, score, 1.0, ink) for sec, k, score, ink in rows])
    order = []
    for m in merged:
        if m["idx"] not in order: order.append(m["idx"])
    for m in merged:
        m["rows"] = [(sec, order.index(k) if k in order else order.index(m["idx"]), score, margin, ink) for sec, k, score, margin, ink in m["rows"]]
        m["idx"] = order.index(m["idx"])
    return merged, [pages[k] for k in order]


def main():
    ap = argparse.ArgumentParser(description="강의자료 없이 영상만으로 페이지 시간표 만들기")
    ap.add_argument("--video", default="lecture01.mp4")
    ap.add_argument("--out", default="timeline.csv")
    ap.add_argument("--check", default="work/check")
    ap.add_argument("--workers", type=int, default=WORKERS, help=f"동시에 읽을 구간 수 (기본: 이 컴퓨터의 코어 수 {WORKERS})")
    args = ap.parse_args()

    _, length, width, height = video_info(args.video)
    if (width, height) != view.FRAME:
        raise SystemExit(f"영상은 {width}x{height}인데 view.json은 {view.FRAME[0]}x{view.FRAME[1]} 화면에서 정한 것입니다. find_view.py --redo로 다시 찾으세요.")
    starts = list(range(0, max(1, int(length)), PART_SEC))
    with ProcessPoolExecutor(min(args.workers, len(starts))) as pool:
        parts = list(pool.map(read_part, [(args.video, a, b) for a, b in zip(starts, starts[1:] + [None])]))
    screens = [Screen(*q) for part, _ in parts for q in part]
    if not screens:
        raise SystemExit("프레임을 읽지 못했습니다.")
    print(f"영상 {width}x{height}, 화면 {len(screens)}장을 봄", flush=True)
    merged, pages = tidy(*find_pages(screens))

    # 다음으로 닮은 페이지와의 차이: 작으면 두 페이지를 헷갈렸을 수 있으니 확인용 표에 남긴다
    by_sec = {s.sec: s for s in screens}
    for m in merged:
        mid = by_sec[m["rows"][len(m["rows"]) // 2][0]]
        looks = [p.compare(mid)[0] for p in pages]
        rest = max((q for k, q in enumerate(looks) if k != m["idx"]), default=0.0)
        m["rows"] = [(sec, k, score, looks[m["idx"]] - rest, ink) for sec, k, score, _, ink in m["rows"]]
    bt.MIN_MARGIN = 0.0        # 글머리표가 하나씩 나타난 페이지끼리는 원래 거의 같다. 여기서는 닮은 정도만 본다
    for old in bt.Path(args.check).glob("*.jpg"): old.unlink()
    review = bt.save_table(merged, list(range(1, len(pages) + 1)), [p.color for p in pages], {s.sec: s.png for s in screens}, args.out, args.check)
    for m in merged:
        a, b = m["rows"][0][0], m["rows"][-1][0] + 1
        print(f"  {bt.fmt(a)} ~ {bt.fmt(b)}  {m['idx'] + 1}페이지")
    print(f"페이지 {len(pages)}개, 구간 {len(merged)}개" + (f", 확인이 필요한 구간 {review}개" if review else "") + f" → {args.out}")
    if len(pages) > 6 * length / 60 and len(pages) > 30:
        print("[주의] 페이지가 너무 많이 나뉘었습니다. 펜 색이나 슬라이드 영역이 맞는지 확인하세요 (view.json).")


if __name__ == "__main__":
    main()
