<div align="center">

# `src/topst_nav`

**The Pi160 navigation package.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P0, P4](https://img.shields.io/badge/owner-P0%2C%20P4-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec Pi160 › Worker](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Worker-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check replay clear](https://img.shields.io/badge/check-replay%20clear-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run python -I -m topst_nav replay --scenario clear`

**English** · [한국어](README.md)

</div>

---

## Contents

| Path | Holds |
| --- | --- |
| [`core/`](core/README.en.md) | Pure reducer |
| [`io/`](io/README.en.md) | Shell |
| [`replay/`](replay/README.en.md) | Fakes |
| [`proto/`](proto/README.en.md) | Generated protobuf code |
| [`cli.py`](cli.py) | Command line: `run`, `replay`, `calibrate` |
| [`__main__.py`](__main__.py) | Entry point for `python -m topst_nav` |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P0 for `__init__.py`; P4 for `cli.py` and `__main__.py`, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Pi160, Pi160 › Worker |
| ✅ **Check** | `uv run python -I -m topst_nav replay --scenario clear` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
