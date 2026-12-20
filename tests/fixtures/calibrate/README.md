# calibrate fixtures

Fake BEV-CAM frames for `tests/io/test_calibrate_fake_cam.py`, made on the fly by `frames.py` (no binary files).

- **Spec:** design doc › Boards › Floor detection › Empty-floor reference; Verification › Floor detection, BEV-CAM only. The doc is the source of truth; this file only points to it.
- **Look by eye:** `uv run python -m tests.fixtures.calibrate.frames /tmp/frames`
- **Check:** `uv run pytest -q tests/io/test_calibrate_fake_cam.py`
