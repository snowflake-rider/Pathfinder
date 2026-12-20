<div align="center">

# `tests/fixtures`

**Shared golden data: `wire/` (board request and reply bytes) and `view/` (ViewState examples).**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest test_contracts.py](https://img.shields.io/badge/check-pytest%20test__contracts.py-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/test_contracts.py`

**English** · [한국어](README.md)

</div>

---

## Folders

| Folder | Holds |
| --- | --- |
| [`wire/`](wire/README.en.md) | Board request and reply bytes |
| [`view/`](view/README.en.md) | ViewState examples |
| [`calibrate/`](calibrate/README.en.md) | Fake BEV-CAM frames for the calibrate tests, made on the fly |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P0, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Protocol and schema, Viewer. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `uv run pytest tests/test_contracts.py` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
