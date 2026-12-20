<div align="center">

# `tests/fixtures/wire`

**Golden bytes: AI-G request and reply, D3-G ok, `NO_REFERENCE`, bad schema.**

![pytest](https://img.shields.io/badge/pytest-tests-0A9EDC?style=flat-square&logo=pytest&logoColor=white) ![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) ![owner P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square) [![spec Boards › Exchange](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Exchange-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check pytest test_contracts.py](https://img.shields.io/badge/check-pytest%20test__contracts.py-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/test_contracts.py`

**English** · [한국어](README.md)

</div>

---

## Files

| File | Holds |
| --- | --- |
| [`aig_request.bin`](aig_request.bin) | AI-G request |
| [`aig_reply_golden.jsonl`](aig_reply_golden.jsonl) | AI-G reply |
| [`d3_reply_ok.jsonl`](d3_reply_ok.jsonl) | D3-G ok |
| [`d3_reply_no_reference.jsonl`](d3_reply_no_reference.jsonl) | `NO_REFERENCE` |
| [`d3_reply_bad_schema.jsonl`](d3_reply_bad_schema.jsonl) | Bad schema |
| [`aig_boxes_mixed.json`](aig_boxes_mixed.json) | Mixed-class detector result, input to the AI-G reply |
| [`make_wire.py`](make_wire.py) | Writes the files above; its docstring describes each one |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P0, see [BUILD_PLAN.md](../../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards › Exchange. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `uv run pytest tests/test_contracts.py` |

<p align="right"><a href="../../../README.en.md">↩ Back to top-level README</a></p>
