<div align="center">

# `nats`

**Both NATS clients, in C on nats.c and protobuf-c.**

![C](https://img.shields.io/badge/C-A8B9CC?style=flat-square&logo=c&logoColor=white) ![NATS](https://img.shields.io/badge/NATS-27AAE1?style=flat-square&logo=natsdotio&logoColor=white) [![owner: P5, P0](https://img.shields.io/badge/owner-P5%2C%20P0-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Mac mini › NATS path](https://img.shields.io/badge/spec-Mac%20mini%20%E2%80%BA%20NATS%20path-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: make -C nats test](https://img.shields.io/badge/check-make%20--C%20nats%20test-2ea44f?style=flat-square)

**[Root README](../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make -C nats test`

**English** · [한국어](README.md)

</div>

---

`include/` and `gen/` are P0's contracts.

## Folders

| Folder | Holds |
| --- | --- |
| [`publisher/`](publisher/README.en.md) | The Pi160 GridState publisher, a child of the worker |
| [`consumer/`](consumer/README.en.md) | The Mac recorder consumer, a child of Bun |
| [`include/`](include/README.en.md) | `topst_nats.h`, shared by `io/nats` and the C publisher (P0) |
| [`gen/`](gen/README.en.md) | Generated protobuf-c code (P0) |
| [`tests/`](tests/README.en.md) | C tests |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P5; `include/` and `gen/` are P0's, see [BUILD_PLAN.md](../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini › NATS path, Mac mini › Recorder |
| ✅ **Check** | `make -C nats test` |

The doc owns the design and the rules; the code owns the exact values.

<p align="right"><a href="../README.en.md">↩ Back to top-level README</a></p>
