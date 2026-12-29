"""
영상을 구간으로 나눠 읽는다. 영상을 여러 구간으로 나눠 동시에 처리하는 스크립트들이 함께 쓴다.
(build_timeline.py, ink_events.py, move_ink.py)
"""
import json
import os
import subprocess
from fractions import Fraction

import cv2
import numpy as np

WORKERS = max(1, (os.cpu_count() or 2) // 2)   # 동시에 처리할 구간 수 (실제 코어 수만큼)


def open_video(path):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"영상을 열지 못했습니다: {path}")
    return cap


def video_info(path):
    """(초당 프레임 수, 길이(초), 가로, 세로). 길이는 영상에 적힌 값이라 끝에서 조금 다를 수 있다."""
    cap = open_video(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    info = fps, cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps, int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return info


# 영상에 적힌 색 규격의 이름 → H.264 번호
MATRIX = {"bt709": 1, "bt470bg": 5, "smpte170m": 6, "smpte240m": 7, "bt2020nc": 9}
PRIMARIES = {"bt709": 1, "bt470m": 4, "bt470bg": 5, "smpte170m": 6, "smpte240m": 7, "film": 8, "bt2020": 9}
TRANSFER = {"bt709": 1, "bt470m": 4, "gamma22": 4, "bt470bg": 5, "gamma28": 5, "smpte170m": 6, "smpte240m": 7, "iec61966-2-1": 13, "bt2020-10": 14, "bt2020-12": 15}


def color_args(path):
    """OpenCV로 읽어 고친 프레임을 ffmpeg로 다시 영상으로 만들 때 줄 색 설정. 원래 영상과 같은 색으로 보이게 한다.
    OpenCV와 ffmpeg는 영상에 적힌 색 규격과 상관없이 늘 같은 식으로 색을 바꾸므로, 화면의 값은 그대로 돌아온다. 원래 영상에 적혀 있던 규격만 다시 적어 주면 된다."""
    args = ["-sws_flags", "bicubic+accurate_rnd+full_chroma_int"]        # 흰 바탕이 옅은 초록빛을 띠지 않게 정확히 반올림한다
    try:
        got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space,color_transfer,color_primaries",
                              "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
        s = json.loads(got.stdout)["streams"][0]
    except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired):
        return args
    tags = [f"{key}={table[s[name]]}" for key, table, name in (("matrix_coefficients", MATRIX, "color_space"), ("transfer_characteristics", TRANSFER, "color_transfer"),
                                                               ("colour_primaries", PRIMARIES, "color_primaries")) if s.get(name) in table]
    return args + (["-bsf:v", "h264_metadata=" + ":".join(tags + ["video_full_range_flag=0"])] if tags else [])


def steady(path):
    """프레임 간격이 일정한 영상인지. 화면 녹화나 화상회의 프로그램은 화면이 바뀔 때만 프레임을 남기기도 한다."""
    try:
        got = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate,avg_frame_rate", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=30)
        s = json.loads(got.stdout)["streams"][0]
        a, b = (float(Fraction(s[k])) for k in ("r_frame_rate", "avg_frame_rate"))
    except (OSError, ValueError, KeyError, IndexError, ZeroDivisionError, subprocess.TimeoutExpired):
        return True
    return abs(a - b) <= 0.01 * b


def read_times(cap, start=0.0, end=None):
    """start부터 end 앞까지 프레임마다 그 시각(초)을 돌려준다. 그림이 필요하면 받은 자리에서 cap.retrieve()를 부른다.
    시각은 프레임 번호로 세지 않고 영상에 기록된 값을 쓴다 (프레임 간격이 일정하지 않은 영상 대비)."""
    back, more = 2.0, True
    while start > 0 and more:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start - back) * 1000)   # 조금 앞에서부터 읽으며 start까지 간다
        more = cap.grab()
        # 프레임 간격이 일정하지 않은 영상은 start를 지나친 곳으로 가기도 한다. 그러면 더 앞에서부터 읽는다
        if more and cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0 <= start + 1e-3 or back > start: break
        back *= 3
    else: more = cap.grab()
    while more:
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if end is not None and t + 1e-3 >= end: break
        if t + 1e-3 >= start: yield t
        more = cap.grab()


def read_frames(path, start=0.0, end=None):
    """start부터 end 앞까지의 프레임을 차례로 돌려준다: (시각, 프레임). end가 None이면 끝까지."""
    cap = open_video(path)
    try:
        for t in read_times(cap, start, end):
            ok, frame = cap.retrieve()
            if not ok: break
            yield t, frame
    finally:
        cap.release()


def last_before(cap, t):
    """t 바로 앞의 프레임. 프레임이 드문 영상에서 t에 보이고 있던 화면이다. 없으면 None."""
    for back in (10, 120):
        last = None
        for _ in read_times(cap, max(0.001, t - back), t):
            ok, frame = cap.retrieve()
            if ok: last = frame
        if last is not None: return last
    return None


def frame_at(cap, t):
    """t에 보이는 프레임. 읽지 못하면 None."""
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, frame = cap.read()
    if not ok: return None
    return frame if abs(cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0 - t) < 0.5 else last_before(cap, t + 2e-3)    # 프레임 간격이 일정하지 않은 영상은 다른 시각으로 가기도 한다


def cut_video(start, end, length, fps, part_sec):
    """[start, end)를 part_sec초씩 나눈 구간 목록. 나누는 자리는 프레임과 프레임 사이로 잡는다. end가 None이면 영상 끝까지."""
    stop = min(length, end) if end is not None else length
    cuts = [start] + [(round(t * fps) - 0.5) / fps for t in np.arange(start + part_sec, stop - 1, part_sec)] + [end]
    return list(zip(cuts[:-1], cuts[1:]))


def one_core():
    """구간을 맡은 프로세스마다 코어 하나씩만 쓰게 한다."""
    cv2.setNumThreads(1)
