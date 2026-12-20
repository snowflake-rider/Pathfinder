<div align="center">

# `tests`

**C 폴더 밖의 모든 테스트.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![Bun](https://img.shields.io/badge/bun-test-000000?style=flat-square&logo=bun&logoColor=white) ![owner P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make verify](https://img.shields.io/badge/check-make%20verify-2ea44f?style=flat-square)

**[루트 README](../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make verify`

[English](README.en.md) · **한국어**

</div>

---

[`conftest.py`](conftest.py)와 [`test_contracts.py`](test_contracts.py)는 P0 담당입니다.

## 폴더

| 폴더 | 담당 | 실행 명령 |
| --- | --- | --- |
| [`core/`](core/README.md) | P1, P2, P3 (파일별) | `uv run pytest` |
| [`io/`](io/README.md) | P4 | `uv run pytest` |
| [`parity/`](parity/README.md) | P2, P3 (파일별) | `uv run pytest` |
| [`boards/`](boards/README.md) | P3 | `uv run pytest` |
| [`e2e/`](e2e/README.md), [`traffic/`](traffic/README.md) | P7 | `uv run pytest` |
| [`recorder/`](recorder/README.md) | P5 | `bun test` |
| [`server/`](server/README.md), [`ui/`](ui/README.md) | P6 | `bun test` |
| [`fixtures/`](fixtures/README.md) | P0 | — |
| [`remote/`](remote/README.md) | BUILD_PLAN.md에 없음 | `bash tests/remote/proof3_arm64.sh` |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P0 (공유 파일), 그다음 폴더별, [BUILD_PLAN.md](../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `make verify` |

<p align="right"><a href="../README.md">↩ 상위 README로</a></p>
