<div align="center">

# `nats/consumer`

**The Mac recorder consumer: a child of Bun.**

![C](https://img.shields.io/badge/C-A8B9CC?style=flat-square&logo=c&logoColor=white) ![NATS](https://img.shields.io/badge/NATS-27AAE1?style=flat-square&logo=natsdotio&logoColor=white) [![owner: P5](https://img.shields.io/badge/owner-P5-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec: Mac mini › Recorder › Consumer](https://img.shields.io/badge/spec-Mac%20mini%20%E2%80%BA%20Recorder%20%E2%80%BA%20Consumer-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: make -C nats test](https://img.shields.io/badge/check-make%20--C%20nats%20test-2ea44f?style=flat-square)

**English** · [한국어](README.ko.md)

</div>

---

The consumer:

- reads CROSSWALK and `hb.>` as `recorder`;
- stamps `received_at`;
- writes rows through libpq;
- acks after save;
- terminates SQLSTATE class 23;
- prints a `ConsumerLine` JSON per SignalState and Heartbeat.

## At a glance

| | |
| --- | --- |
| 📦 **Owner** | P5, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini › Recorder › Consumer |
| ✅ **Check** | `make -C nats test` |

The doc is the source of truth; this file only points to it.

<p align="right"><a href="../../README.md">↩ Back to top-level README</a></p>
