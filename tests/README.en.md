<div align="center">

# `tests`

**Every test outside the C folders.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![Bun](https://img.shields.io/badge/bun-test-000000?style=flat-square&logo=bun&logoColor=white) ![owner P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square) [![spec Verification](https://img.shields.io/badge/spec-Verification-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make verify](https://img.shields.io/badge/check-make%20verify-2ea44f?style=flat-square)

**[Root README](../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make verify`

**English** · [한국어](README.md)

</div>

---

[`conftest.py`](conftest.py) and [`test_contracts.py`](test_contracts.py) are P0's.

## Folders

| Folder | Owner | Runs with |
| --- | --- | --- |
| [`core/`](core/README.en.md) | P1, P2, P3 (per file) | `uv run pytest` |
| [`io/`](io/README.en.md) | P4 | `uv run pytest` |
| [`parity/`](parity/README.en.md) | P2, P3 (per file) | `uv run pytest` |
| [`boards/`](boards/README.en.md) | P3 | `uv run pytest` |
| [`e2e/`](e2e/README.en.md), [`traffic/`](traffic/README.en.md) | P7 | `uv run pytest` |
| [`recorder/`](recorder/README.en.md) | P5 | `bun test` |
| [`server/`](server/README.en.md), [`ui/`](ui/README.en.md) | P6 | `bun test` |
| [`fixtures/`](fixtures/README.en.md) | P0 | — |
| [`remote/`](remote/README.en.md) | not in BUILD_PLAN.md | `bash tests/remote/proof3_arm64.sh` |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P0 (shared files), then per folder, see [BUILD_PLAN.md](../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `make verify` |

<p align="right"><a href="../README.en.md">↩ Back to top-level README</a></p>
