<div align="center">

# `tests/io`

**MJPEG 분할, 보드 framing, HTTP 필터, `NOTIFY_SOCKET`, io/nats framing, Exit 0과 1, 텍스트로 본 unit, BEV-CAM only.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P4](https://img.shields.io/badge/owner-P4-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/io](https://img.shields.io/badge/check-pytest%20tests%2Fio-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/io`

[English](README.en.md) · **한국어**

</div>

---

## 파일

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

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P4, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Software faults, Liveness, BEV-CAM only. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `uv run pytest tests/io` |

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
