<div align="center">

# `tests/recorder`

**Sessions, `experiment.bind`, Restart, and rows end to end through `nats/consumer`.**

![Bun](https://img.shields.io/badge/bun-test-000000?style=flat-square&logo=bun&logoColor=white) ![owner P5](https://img.shields.io/badge/owner-P5-6f42c1?style=flat-square) [![spec Verification › Recorder](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Recorder-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check bun test tests/recorder](https://img.shields.io/badge/check-bun%20test%20tests%2Frecorder-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make services-up && bun test tests/recorder`

**English** · [한국어](README.md)

</div>

---

The consumer lives in [`nats/consumer`](../../nats/consumer/README.en.md).

## Files

- [`harness.ts`](harness.ts)
- [`rows.test.ts`](rows.test.ts)
- [`sessions.test.ts`](sessions.test.ts)

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P5, see [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Recorder. The doc is the source of truth; this file only points to it. |
| ✅ **Check** | `make services-up && bun test tests/recorder` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
