<div align="center">

# `tests/core`

**Reducer tables, gate and command property tests, reply parsing, purity (P1); planner and draw (P2); floor (P3).**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P1, P2, P3](https://img.shields.io/badge/owner-P1%2C%20P2%2C%20P3-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/core](https://img.shields.io/badge/check-pytest%20tests%2Fcore-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/core`

**English** · [한국어](README.md)

</div>

---

## Files

| File | Covers | Owner |
| --- | --- | --- |
| [`test_tables.py`](test_tables.py) | Reducer tables | P1 |
| [`test_gate_props.py`](test_gate_props.py) | Gate property tests | P1 |
| [`test_commands_props.py`](test_commands_props.py) | Command property tests | P1 |
| [`test_replies.py`](test_replies.py) | Reply parsing | P1 |
| [`test_purity.py`](test_purity.py) | Purity | P1 |
| [`test_plan_props.py`](test_plan_props.py) | Planner | P2 |
| [`test_draw.py`](test_draw.py) | Draw | P2 |
| [`test_floor_ref.py`](test_floor_ref.py) | Floor | P3 |
| [`test_floor_props.py`](test_floor_props.py) | Floor | P3 |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P1, P2, P3 (per file), see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Reducer tables, Property tests, Pure core. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `uv run pytest tests/core` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
