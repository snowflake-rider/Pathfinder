<div align="center">

# `tests/fixtures/calibrate`

**Fake BEV-CAM frames for `tests/io/test_calibrate_fake_cam.py`, made on the fly by `frames.py` (no binary files).**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![spec Boards › Floor detection](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Floor%20detection-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest test_calibrate_fake_cam.py](https://img.shields.io/badge/check-pytest%20test__calibrate__fake__cam.py-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest -q tests/io/test_calibrate_fake_cam.py`

**English** · [한국어](README.md)

</div>

---

## Files

- [`frames.py`](frames.py) makes the frames.
- [`tests/io/test_calibrate_fake_cam.py`](../../io/test_calibrate_fake_cam.py) uses them.

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | Not named in [BUILD_PLAN.md](../../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards › Floor detection › Empty-floor reference; Verification › Floor detection, BEV-CAM only. The doc is the source of truth; this file only points to it. |
| 👀 **Look by eye** | `uv run python -m tests.fixtures.calibrate.frames /tmp/frames` |
| ✅ **Check** | `uv run pytest -q tests/io/test_calibrate_fake_cam.py` |

<p align="right"><a href="../../../README.en.md">↩ Back to top-level README</a></p>
