<div align="center">

# `tests/fixtures/calibrate`

**`tests/io/test_calibrate_fake_cam.py`용 가짜 BEV-CAM 프레임. `frames.py`가 실행 중에 만듭니다 (바이너리 파일 없음).**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![spec Boards › Floor detection](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Floor%20detection-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest test_calibrate_fake_cam.py](https://img.shields.io/badge/check-pytest%20test__calibrate__fake__cam.py-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest -q tests/io/test_calibrate_fake_cam.py`

[English](README.en.md) · **한국어**

</div>

---

## 파일

- [`frames.py`](frames.py)가 프레임을 만듭니다.
- [`tests/io/test_calibrate_fake_cam.py`](../../io/test_calibrate_fake_cam.py)가 그 프레임을 씁니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | [BUILD_PLAN.md](../../../BUILD_PLAN.md)에 명시되지 않음 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards › Floor detection › Empty-floor reference; Verification › Floor detection, BEV-CAM only. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| 👀 **눈으로 보기** | `uv run python -m tests.fixtures.calibrate.frames /tmp/frames` |
| ✅ **검사** | `uv run pytest -q tests/io/test_calibrate_fake_cam.py` |

<p align="right"><a href="../../../README.md">↩ 상위 README로</a></p>
