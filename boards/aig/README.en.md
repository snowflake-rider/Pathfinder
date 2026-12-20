<div align="center">

# `boards/aig`

**The AI-G C worker.**

![C board worker](https://img.shields.io/badge/C-board%20worker-A8B9CC?style=flat-square&logo=c&logoColor=white) [![owner P3](https://img.shields.io/badge/owner-P3-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec Boards › Exchange](https://img.shields.io/badge/spec-Boards%20%E2%80%BA%20Exchange-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check make test](https://img.shields.io/badge/check-make%20test-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make -C boards/aig test`

**English** · [한국어](README.md)

</div>

---

YOLOv8s sits behind [`detector.h`](detector.h). The worker reports people (class 1) only.

## Files

| Path | Role |
| --- | --- |
| [`aig_worker.c`](aig_worker.c) | The worker |
| [`detector.h`](detector.h) | The detector interface in front of YOLOv8s |
| [`detector_stub.c`](detector_stub.c) | Serves tests on this Mac |
| [`detector_npu.c`](detector_npu.c) | Runs on the board; in tests it runs against the fake NPU runtime in [`fake_npu/`](fake_npu/) (`make fake-npu-test`) |
| [`tests/`](tests/README.en.md) | C tests |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P3, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Boards › Exchange, Boards › Launch |
| ✅ **Check** | `make -C boards/aig test` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
