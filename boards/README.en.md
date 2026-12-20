<div align="center">

# `boards`

**Code that runs on the two boards, launched by the worker over SSH.**

![C board worker](https://img.shields.io/badge/C-board%20worker-A8B9CC?style=flat-square&logo=c&logoColor=white) ![Python OpenCV](https://img.shields.io/badge/Python-OpenCV-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec Boards › Launch](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Launch-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make test + pytest](https://img.shields.io/badge/check-make%20test%20%2B%20pytest-2ea44f?style=flat-square)

**[Root README](../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make -C boards/aig test && uv run pytest tests/boards`

**English** · [한국어](README.md)

</div>

---

## Folders

| Folder | Holds |
| --- | --- |
| [`aig/`](aig/README.en.md) | AI-G C worker |
| [`d3g/`](d3g/README.en.md) | D3-G floor worker |

## Fake NPU

[`aig/fake_npu/`](aig/fake_npu/) builds as `libtcndnpu.so.1` with the API of topst-mini `grid-navigation/topst/phase1_worker.c:59-71`. `make -C boards/aig fake-npu-test` (part of `test`) runs the board worker against it.

## Linux aarch64

`bash tests/remote/boards_aarch64.sh` ([source](../tests/remote/boards_aarch64.sh)) runs the C tests with gcc, [`tests/boards`](../tests/boards/), the floor parity tests and the D3-G zipapp on `BOARDS_HOST` (default `pi@pi0805`), in `~/pathfinder-boards` there. It uses fixture JPEGs only.

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P3, see [BUILD_PLAN.md](../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards, Boards › Launch |
| ✅ **Check** | `make -C boards/aig test && uv run pytest tests/boards` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../README.en.md">↩ Back to top-level README</a></p>
