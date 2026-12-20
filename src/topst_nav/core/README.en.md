<div align="center">

# `src/topst_nav/core`

**The pure navigation core.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P0–P3](https://img.shields.io/badge/owner-P0%E2%80%93P3-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Pi160 › Core](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Core-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/core](https://img.shields.io/badge/check-pytest%20tests/core-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/core`

**English** · [한국어](README.md)

</div>

---

All state is `NavState` and changes only through `step()`. No I/O, no clock reads.

## Files

| File | Owner |
| --- | --- |
| [`ids.py`](ids.py), [`budgets.py`](budgets.py), [`protocol.py`](protocol.py) | P0 |
| [`state.py`](state.py), [`gate.py`](gate.py), [`replies.py`](replies.py), [`frame.py`](frame.py) | P1 |
| [`plan.py`](plan.py), [`grid.py`](grid.py) | P2 |
| [`floor.py`](floor.py) | P3 |

P0 writes every file as typed stubs first; each stub carries `# OWNER: Pn`.

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P0, P1, P2, P3 (per file), see [BUILD_PLAN.md](../../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Pi160 › Core, Boards › Floor detection |
| ✅ **Check** | `uv run pytest tests/core`, then the gate model ([`prove-nav-gate`](../../../.claude/skills/prove-nav-gate/SKILL.md)) |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../../../README.en.md">↩ Back to top-level README</a></p>
