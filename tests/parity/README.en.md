<div align="center">

# `tests/parity`

**Planner and floor results compared with topst-mini on its layouts.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P2, P3](https://img.shields.io/badge/owner-P2%2C%20P3-6f42c1?style=flat-square) [![spec Verification › Parity](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Parity-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/parity](https://img.shields.io/badge/check-pytest%20tests%2Fparity-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/parity`

**English** · [한국어](README.md)

</div>

---

`gen_*_expected.py` runs under topst-mini's own venv.

## Files

| File | Owner |
| --- | --- |
| [`test_planner_parity.py`](test_planner_parity.py) | P2 |
| [`gen_planner_expected.py`](gen_planner_expected.py) | P2 |
| [`test_floor_parity.py`](test_floor_parity.py) | P3 |
| [`gen_floor_expected.py`](gen_floor_expected.py) | P3 |
| [`fixtures/`](fixtures/README.en.md) | P2, P3 |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P2 (planner files), P3 (floor files), see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Parity. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `uv run pytest tests/parity` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
