<div align="center">

# `tests/core`

**Reducer 표, gate와 command 속성 테스트, 응답 파싱, 순수성 (P1); planner와 draw (P2); floor (P3).**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P1, P2, P3](https://img.shields.io/badge/owner-P1%2C%20P2%2C%20P3-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/core](https://img.shields.io/badge/check-pytest%20tests%2Fcore-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/core`

[English](README.en.md) · **한국어**

</div>

---

## 파일

| 파일 | 다루는 것 | 담당 |
| --- | --- | --- |
| [`test_tables.py`](test_tables.py) | Reducer 표 | P1 |
| [`test_gate_props.py`](test_gate_props.py) | Gate 속성 테스트 | P1 |
| [`test_commands_props.py`](test_commands_props.py) | Command 속성 테스트 | P1 |
| [`test_replies.py`](test_replies.py) | 응답 파싱 | P1 |
| [`test_purity.py`](test_purity.py) | 순수성 | P1 |
| [`test_plan_props.py`](test_plan_props.py) | Planner | P2 |
| [`test_draw.py`](test_draw.py) | Draw | P2 |
| [`test_floor_ref.py`](test_floor_ref.py) | Floor | P3 |
| [`test_floor_props.py`](test_floor_props.py) | Floor | P3 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P1, P2, P3 (파일별), [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Reducer tables, Property tests, Pure core. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `uv run pytest tests/core` |

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
