<div align="center">

# `tests/fixtures`

**공유 golden 데이터: `wire/` (보드 요청과 응답 바이트)와 `view/` (ViewState 예시).**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest test_contracts.py](https://img.shields.io/badge/check-pytest%20test__contracts.py-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/test_contracts.py`

[English](README.en.md) · **한국어**

</div>

---

## 폴더

| 폴더 | 담은 것 |
| --- | --- |
| [`wire/`](wire/README.md) | 보드 요청과 응답 바이트 |
| [`view/`](view/README.md) | ViewState 예시 |
| [`calibrate/`](calibrate/README.md) | 보정 테스트용 가짜 BEV-CAM 프레임, 실행 중에 생성 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P0, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Protocol and schema, Viewer. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `uv run pytest tests/test_contracts.py` |

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
