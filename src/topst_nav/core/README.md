<div align="center">

# `src/topst_nav/core`

**순수 내비게이션 코어.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P0–P3](https://img.shields.io/badge/owner-P0%E2%80%93P3-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Pi160 › Core](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Core-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/core](https://img.shields.io/badge/check-pytest%20tests/core-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/core`

[English](README.en.md) · **한국어**

</div>

---

모든 상태는 `NavState`에 있고 `step()`을 통해서만 바뀝니다. I/O도, 시계 읽기도 없습니다.

## 파일

| 파일 | 담당 |
| --- | --- |
| [`ids.py`](ids.py), [`budgets.py`](budgets.py), [`protocol.py`](protocol.py) | P0 |
| [`state.py`](state.py), [`gate.py`](gate.py), [`replies.py`](replies.py), [`frame.py`](frame.py) | P1 |
| [`plan.py`](plan.py), [`grid.py`](grid.py) | P2 |
| [`floor.py`](floor.py) | P3 |

P0가 먼저 모든 파일을 타입이 붙은 스텁으로 씁니다. 스텁마다 `# OWNER: Pn`이 들어 있습니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P0, P1, P2, P3(파일별), [BUILD_PLAN.md](../../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Pi160 › Core, Boards › Floor detection |
| ✅ **검사** | `uv run pytest tests/core`, 그다음 게이트 모델([`prove-nav-gate`](../../../.claude/skills/prove-nav-gate/SKILL.md)) |

설계 문서가 기준입니다. 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../../../README.md">↩ 상위 README로</a></p>
