"""
영상을 구간으로 나눠 읽는다. 영상을 여러 구간으로 나눠 동시에 처리하는 스크립트들이 함께 쓴다.
(build_timeline.py, ink_events.py, move_ink.py)
"""
import os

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


def read_times(cap, start=0.0, end=None):
    """start부터 end 앞까지 프레임마다 그 시각(초)을 돌려준다. 그림이 필요하면 받은 자리에서 cap.retrieve()를 부른다.
    시각은 프레임 번호로 세지 않고 영상에 기록된 값을 쓴다 (프레임 간격이 일정하지 않은 영상 대비)."""
    if start > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, start - 2) * 1000)   # 조금 앞에서부터 읽으며 start까지 간다
    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if t + 1e-3 < start: continue
        if end is not None and t + 1e-3 >= end: break
        yield t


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


def cut_video(start, end, length, fps, part_sec):
    """[start, end)를 part_sec초씩 나눈 구간 목록. 나누는 자리는 프레임과 프레임 사이로 잡는다. end가 None이면 영상 끝까지."""
    stop = min(length, end) if end is not None else length
    cuts = [start] + [(round(t * fps) - 0.5) / fps for t in np.arange(start + part_sec, stop - 1, part_sec)] + [end]
    return list(zip(cuts[:-1], cuts[1:]))


def one_core():
    """구간을 맡은 프로세스마다 코어 하나씩만 쓰게 한다."""
    cv2.setNumThreads(1)
