<div align="center">

# `boards/d3g`

**The D3-G floor worker (Python, OpenCV).**

![Python OpenCV](https://img.shields.io/badge/Python-OpenCV-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec Boards › D3-G worker](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20D3--G%20worker-0a7ea4?style=flat-square)](../../docs/boards.md) ![check pytest tests/boards](https://img.shields.io/badge/check-pytest%20tests/boards-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Docs](../../docs/boards.md) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/boards`

**English** · [한국어](README.md)

</div>

---

It ships as one zipapp over SSH stdin at each start.

## Files

| File | Role |
| --- | --- |
| [`worker.py`](worker.py) | The floor worker |
| [`__main__.py`](__main__.py) | Runs the worker: `python -m boards.d3g`, or the zipapp |
| [`build_zipapp.py`](build_zipapp.py) | Builds the zipapp |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P3, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [`docs/boards.md`](../../docs/boards.md): D3-G worker, Floor detection |
| ✅ **Check** | `uv run pytest tests/boards` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
