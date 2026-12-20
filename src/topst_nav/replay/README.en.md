<div align="center">

# `src/topst_nav/replay`

**Fakes for running the worker on this Mac.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P4, P0](https://img.shields.io/badge/owner-P4%2C%20P0-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Verification › Build order](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Build%20order-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make replay](https://img.shields.io/badge/check-make%20replay-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make replay SCENARIO=clear`

**English** · [한국어](README.md)

</div>

---

## Files

| File | Holds |
| --- | --- |
| [`camera.py`](camera.py) | Fake camera |
| [`boards.py`](boards.py) | Fake boards |
| [`video.py`](video.py) | Null video sink |
| [`nats.py`](nats.py) | Fake NATS publisher |
| [`run.py`](run.py) | The replay runner |
| [`scenarios.py`](scenarios.py) | The scenario names |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P4; `scenarios.py` is P0's, see [BUILD_PLAN.md](../../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Build order, Pi160 › Worker |
| ✅ **Check** | `make replay SCENARIO=clear`, then `curl -s 127.0.0.1:8766/view` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../../../README.en.md">↩ Back to top-level README</a></p>
