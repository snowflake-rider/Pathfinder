<div align="center">

# `src/topst_nav`

**Pi160 내비게이션 패키지.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P0, P4](https://img.shields.io/badge/owner-P0%2C%20P4-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec Pi160 › Worker](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Worker-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check replay clear](https://img.shields.io/badge/check-replay%20clear-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run python -I -m topst_nav replay --scenario clear`

[English](README.en.md) · **한국어**

</div>

---

## 구성

| 경로 | 내용 |
| --- | --- |
| [`core/`](core/README.md) | 순수 리듀서 |
| [`io/`](io/README.md) | 셸 |
| [`replay/`](replay/README.md) | 페이크 |
| [`proto/`](proto/README.md) | 생성된 protobuf 코드 |
| [`cli.py`](cli.py) | 명령줄: `run`, `replay`, `calibrate` |
| [`__main__.py`](__main__.py) | `python -m topst_nav`의 진입점 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | `__init__.py`는 P0, `cli.py`와 `__main__.py`는 P4, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Pi160, Pi160 › Worker |
| ✅ **검사** | `uv run python -I -m topst_nav replay --scenario clear` |

설계 문서가 기준입니다. 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
