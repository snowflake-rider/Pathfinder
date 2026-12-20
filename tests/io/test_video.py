"""io/video: the one-frame slot, and moq imported only with --video URL."""

import subprocess
import sys
import threading

import numpy as np

from tests.conftest import SESSION
from topst_nav.core.frame import FRAME_SHAPE
from topst_nav.core.ids import FrameKey
from topst_nav.core.plan import RenderedFrame
from topst_nav.io.video import OneFrameSlot
from topst_nav.replay.video import NullVideo


def test_slot_keeps_only_the_newest():
    slot: OneFrameSlot[int] = OneFrameSlot()
    assert slot.take() is None
    for i in range(5):
        slot.put(i)
    assert slot.take() == 4
    assert slot.take() is None


def test_slot_under_threads_never_returns_an_older_frame_after_a_newer_one():
    slot: OneFrameSlot[int] = OneFrameSlot()
    taken = []
    done = threading.Event()

    def consumer():
        while not done.is_set():
            item = slot.take()
            if item is not None:
                taken.append(item)

    t = threading.Thread(target=consumer)
    t.start()
    for i in range(20000):
        slot.put(i)
    done.set()
    t.join()
    assert taken == sorted(taken) and len(set(taken)) == len(taken)


def test_null_video_counts_frames():
    v = NullVideo()
    v.start()
    frame = RenderedFrame(FrameKey(SESSION, 3), np.zeros(FRAME_SHAPE, np.uint8))
    v.put(frame, 1)
    assert v.frames == 1 and v.last_key == FrameKey(SESSION, 3) and v.slot.take() == (frame, 1)


def test_moq_is_not_imported_by_replay_or_io():
    code = (
        "import sys, topst_nav.io.video, topst_nav.io.runtime, topst_nav.replay.run, topst_nav.cli;"
        "print('moq' in sys.modules)"
    )
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
