<div align="center">

# `recorder`

**The Mac side: one Bun process that serves the page and spawns `nats/consumer`.**

![TypeScript / Bun](https://img.shields.io/badge/TypeScript%20%2F%20Bun-000000?style=flat-square&logo=bun&logoColor=white) ![TimescaleDB](https://img.shields.io/badge/TimescaleDB-FDB515?style=flat-square&logo=timescale&logoColor=black) [![owner: P0, P5, P6](https://img.shields.io/badge/owner-P0%2C%20P5%2C%20P6-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Mac mini](https://img.shields.io/badge/spec-Mac%20mini-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: services-up + bun test](https://img.shields.io/badge/check-services--up%20%2B%20bun%20test-2ea44f?style=flat-square)

**[Root README](../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [At a glance](#at-a-glance)**

Check in one line: `make services-up && bun test tests/recorder tests/server`

**English** · [한국어](README.md)

</div>

---

- **The Bun process:** `main.ts`, `http.ts` and `session.ts`. It serves the page and spawns [`nats/consumer`](../nats/consumer/README.en.md).
- **TimescaleDB:** `schema.sql` and `bind.sql`.
- **Local NATS and TimescaleDB:** `compose.yml`.

| File | Owner |
| --- | --- |
| [`schema.sql`](schema.sql), [`contracts.ts`](contracts.ts) | P0 |
| [`bind.sql`](bind.sql), [`compose.yml`](compose.yml) | P5 |
| [`main.ts`](main.ts), [`http.ts`](http.ts), [`session.ts`](session.ts) | P6 |

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P0, P5, P6 (per file, table above), see [BUILD_PLAN.md](../BUILD_PLAN.md) |
| 📐 **Spec** | [design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini, Mac mini › Recorder, Viewer › Routes |
| ✅ **Check** | `make services-up && bun test tests/recorder tests/server` |

The doc owns the design and the rules; the code owns the exact values.

<p align="right"><a href="../README.en.md">↩ Back to top-level README</a></p>
