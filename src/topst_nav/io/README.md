<div align="center">

# `src/topst_nav/io`

**The I/O shell around the core.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P4](https://img.shields.io/badge/owner-P4-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Pi160 › Worker](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Worker-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest tests/io](https://img.shields.io/badge/check-pytest%20tests/io-2ea44f?style=flat-square)

**English** · [한국어](README.ko.md)

</div>

---

It feeds events to `step()` and carries out its effects.

## Modules

[`capture`](capture.py) · [`boards`](boards.py) · [`http`](http.py) · [`runtime`](runtime.py) · [`video`](video.py) · [`nats`](nats.py) · [`notify`](notify.py)

## At a glance

| | |
| --- | --- |
| 📦 **Owner** | P4, see [BUILD_PLAN.md](../../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Pi160 › Worker, Pi160 › Service |
| ✅ **Check** | `uv run pytest tests/io` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../../../README.md">↩ Back to top-level README</a></p>
