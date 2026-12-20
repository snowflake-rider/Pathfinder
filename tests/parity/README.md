<div align="center">

# `tests/parity`

**Planner와 floor 결과를 topst-mini의 layout에서 topst-mini와 비교합니다.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P2, P3](https://img.shields.io/badge/owner-P2%2C%20P3-6f42c1?style=flat-square) [![spec Verification › Parity](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Parity-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/parity](https://img.shields.io/badge/check-pytest%20tests%2Fparity-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/parity`

[English](README.en.md) · **한국어**

</div>

---

`gen_*_expected.py`는 topst-mini 자체 venv에서 실행합니다.

## 파일

| 파일 | 담당 |
| --- | --- |
| [`test_planner_parity.py`](test_planner_parity.py) | P2 |
| [`gen_planner_expected.py`](gen_planner_expected.py) | P2 |
| [`test_floor_parity.py`](test_floor_parity.py) | P3 |
| [`gen_floor_expected.py`](gen_floor_expected.py) | P3 |
| [`fixtures/`](fixtures/README.md) | P2, P3 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P2 (planner 파일), P3 (floor 파일), [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Parity. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `uv run pytest tests/parity` |

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
