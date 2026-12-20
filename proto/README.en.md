<div align="center">

# `proto`

**`crosswalk.proto` and `event_id.py` (uuid5).**

![Protocol Buffers](https://img.shields.io/badge/Protocol%20Buffers-4285F4?style=flat-square) ![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white) [![owner: P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Mac mini › Protobuf plan](https://img.shields.io/badge/spec-Mac%20mini%20%E2%80%BA%20Protobuf%20plan-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: make proto + pytest](https://img.shields.io/badge/check-make%20proto%20%2B%20pytest-2ea44f?style=flat-square)

**[Root README](../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make proto && uv run pytest tests/test_contracts.py`

**English** · [한국어](README.md)

</div>

---

| File | Holds |
| --- | --- |
| [`crosswalk.proto`](crosswalk.proto) | GridState; SignalState and Heartbeat copied from signal-node |
| [`event_id.py`](event_id.py) | event_id (uuid5) |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P0, see [BUILD_PLAN.md](../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini › Protobuf plan, Mac mini › NATS path |
| ✅ **Check** | `make proto && uv run pytest tests/test_contracts.py` |

The doc owns the design and the rules; the code owns the exact values.

<p align="right"><a href="../README.en.md">↩ Back to top-level README</a></p>
