<div align="center">

# `tests/io`

**MJPEG split, board framing, HTTP filter, `NOTIFY_SOCKET`, io/nats framing, Exit 0 and 1, the unit as text, BEV-CAM only.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P4](https://img.shields.io/badge/owner-P4-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/io](https://img.shields.io/badge/check-pytest%20tests%2Fio-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/io`

**English** · [한국어](README.md)

</div>

---

## Files

- [`test_boards.py`](test_boards.py)
- [`test_calibrate_fake_cam.py`](test_calibrate_fake_cam.py)
- [`test_capture.py`](test_capture.py)
- [`test_http.py`](test_http.py)
- [`test_launch.py`](test_launch.py)
- [`test_nats.py`](test_nats.py)
- [`test_notify.py`](test_notify.py)
- [`test_runtime.py`](test_runtime.py)
- [`test_unit_and_cli.py`](test_unit_and_cli.py)
- [`test_video.py`](test_video.py)
- [`helpers.py`](helpers.py)
- [`fakes/`](fakes/)

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P4, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Software faults, Liveness, BEV-CAM only. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `uv run pytest tests/io` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
