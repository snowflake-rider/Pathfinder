<div align="center">

# `boards/aig/tests`

**C tests for the AI-G worker.**

![C tests](https://img.shields.io/badge/C-tests-A8B9CC?style=flat-square&logo=c&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Verification › Protocol and schema](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Protocol%20and%20schema-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make test](https://img.shields.io/badge/check-make%20test-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make -C boards/aig test`

**English** · [한국어](README.md)

</div>

---

## Files

| File | Checks |
| --- | --- |
| [`test_filter.c`](test_filter.c) | The people-only filter |
| [`test_golden.c`](test_golden.c) | The golden reply bytes |
| [`test_npu_fake.c`](test_npu_fake.c) | The NPU worker against the fake NPU runtime in [`../fake_npu/`](../fake_npu/) |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P3, see [BUILD_PLAN.md](../../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Protocol and schema |
| ✅ **Check** | `make -C boards/aig test` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../../../README.en.md">↩ Back to top-level README</a></p>
