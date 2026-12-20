"""The empty-floor reference R: its file bytes and calibration (design doc: Floor detection › Empty-floor reference)."""

import struct

import numpy as np
import pytest

from topst_nav.core import floor
from topst_nav.core.floor import CALIBRATION_FRAMES, T, CalibrationRefusal, FloorReference, Refused
from topst_nav.core.frame import FRAME_SHAPE

GRAY = FRAME_SHAPE[:2]


def bgr(level) -> np.ndarray:
    return np.broadcast_to(np.asarray(level, np.uint8)[..., None], FRAME_SHAPE).copy()


def noisy_floor(seed: int, spread: int) -> tuple[np.ndarray, ...]:
    """CALIBRATION_FRAMES frames of a 120 floor whose pixels wander over 0..spread."""
    rng = np.random.default_rng(seed)
    base = rng.integers(0, spread + 1, (CALIBRATION_FRAMES, *GRAY), dtype=np.uint8)
    return tuple(bgr(120 + b) for b in base)


def test_round_trip_keeps_pixels_and_threshold():
    pixels = np.random.default_rng(1).integers(0, 256, GRAY, dtype=np.uint8)
    ref = FloorReference(pixels, threshold=31)
    back = FloorReference.from_bytes(ref.to_bytes())
    assert np.array_equal(back.pixels, pixels) and back.threshold == 31
    assert back.to_bytes() == ref.to_bytes()


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda raw: raw[:-1],
        lambda raw: raw + b"\0",
        lambda raw: b"",
        lambda raw: b"X" + raw[1:],  # magic, CRC then fails too
        lambda raw: raw[:100] + bytes([raw[100] ^ 1]) + raw[101:],  # one pixel bit: CRC
    ],
)
def test_from_bytes_refuses_bytes_to_bytes_never_makes(corrupt):
    raw = FloorReference(np.full(GRAY, 90, np.uint8)).to_bytes()
    with pytest.raises(ValueError):
        FloorReference.from_bytes(corrupt(raw))


def test_from_bytes_refuses_a_wrong_size_even_with_a_good_crc():
    import zlib

    raw = FloorReference(np.full(GRAY, 90, np.uint8)).to_bytes()
    body = raw[:8] + struct.pack("!HHB", 479, 640, T) + raw[13:-4]
    with pytest.raises(ValueError):
        FloorReference.from_bytes(body + struct.pack("!I", zlib.crc32(body)))


@pytest.mark.parametrize(
    "ref",
    [
        FloorReference(np.zeros((480, 639), np.uint8)),
        FloorReference(np.zeros(GRAY, np.int16)),
        FloorReference(np.zeros(FRAME_SHAPE, np.uint8)),
        FloorReference(np.zeros(GRAY, np.uint8), threshold=256),
    ],
)
def test_to_bytes_refuses_a_reference_from_bytes_would_refuse(ref):
    with pytest.raises(ValueError):
        ref.to_bytes()


def test_calibration_is_the_per_pixel_median_rounded_down():
    frames = (bgr(np.full(GRAY, 100)),) * 15 + (bgr(np.full(GRAY, 101)),) * 15
    ref = floor.calibrate(frames)
    assert isinstance(ref, FloorReference) and ref.threshold == T
    assert ref.pixels.dtype == np.uint8 and ref.pixels.shape == GRAY
    assert np.all(ref.pixels == 100)  # median 100.5, rounded down


def test_calibration_matches_numpy_median_on_noisy_frames():
    frames = noisy_floor(seed=2, spread=T)
    ref = floor.calibrate(frames, threshold=T)
    gray = np.stack([f[:, :, 0] for f in frames])
    assert isinstance(ref, FloorReference)
    assert np.array_equal(ref.pixels, np.floor(np.median(gray, axis=0)).astype(np.uint8))


def test_calibration_keeps_the_threshold_it_was_given():
    ref = floor.calibrate(noisy_floor(seed=3, spread=10), threshold=12)
    assert isinstance(ref, FloorReference) and ref.threshold == 12


def test_spread_of_exactly_t_is_accepted_and_t_plus_one_refused():
    frames = [bgr(np.full(GRAY, 120))] * CALIBRATION_FRAMES
    frames[0] = bgr(np.full(GRAY, 120 + T))
    assert isinstance(floor.calibrate(tuple(frames)), FloorReference)
    high = bgr(np.full(GRAY, 120))
    high[10, 20] = 120 + T + 1
    frames[0] = high
    refused = floor.calibrate(tuple(frames))
    assert isinstance(refused, Refused) and refused.reason is CalibrationRefusal.SPREAD
    assert "(20, 10)" in refused.detail


def test_a_frame_with_a_frame_detector_region_is_refused():
    frames = [bgr(np.full(GRAY, 170))] * CALIBRATION_FRAMES
    wall = frames[0].copy()
    wall[220:276, 20:620] = 160  # 10 levels off the floor: within T and ROW_CONTRAST, so neither check objects
    frames[7] = wall
    assert isinstance(floor.calibrate(tuple(frames)), FloorReference)
    # A real wall under a loose threshold: the spread passes, the frame detector's region refuses it.
    wall[220:276, 20:620] = 100
    frames[7] = wall
    refused = floor.calibrate(tuple(frames), threshold=100)
    assert isinstance(refused, Refused) and refused.reason is CalibrationRefusal.FRAME_REGION
    assert refused.detail.startswith("frame 7")


@pytest.mark.parametrize(
    "frames",
    [
        (bgr(np.full(GRAY, 120)),) * (CALIBRATION_FRAMES - 1),
        (bgr(np.full(GRAY, 120)),) * (CALIBRATION_FRAMES + 1),
        (),
        (bgr(np.full(GRAY, 120)),) * (CALIBRATION_FRAMES - 1) + (np.zeros((480, 640), np.uint8),),
        (bgr(np.full(GRAY, 120)),) * (CALIBRATION_FRAMES - 1) + (np.zeros((240, 320, 3), np.uint8),),
        (bgr(np.full(GRAY, 120)),) * (CALIBRATION_FRAMES - 1) + (np.zeros(FRAME_SHAPE, np.float32),),
    ],
)
def test_wrong_frame_count_or_shape_is_refused(frames):
    refused = floor.calibrate(frames)
    assert isinstance(refused, Refused) and refused.reason is CalibrationRefusal.FRAME_COUNT
