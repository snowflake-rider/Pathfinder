<div align="center">

# `tests/recorder`

**세션, `experiment.bind`, Restart, 그리고 `nats/consumer`를 거쳐 끝에서 끝까지 가는 row.**

![Bun](https://img.shields.io/badge/bun-test-000000?style=flat-square&logo=bun&logoColor=white) ![owner P5](https://img.shields.io/badge/owner-P5-6f42c1?style=flat-square) [![spec Verification › Recorder](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Recorder-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check bun test tests/recorder](https://img.shields.io/badge/check-bun%20test%20tests%2Frecorder-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make services-up && bun test tests/recorder`

[English](README.en.md) · **한국어**

</div>

---

Consumer 코드는 [`nats/consumer`](../../nats/consumer/README.md)에 있습니다.

## 파일

- [`harness.ts`](harness.ts)
- [`rows.test.ts`](rows.test.ts)
- [`sessions.test.ts`](sessions.test.ts)

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P5, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Verification › Recorder. 설계 문서가 기준이며, 이 파일은 그곳을 가리키기만 합니다. |
| ✅ **검사** | `make services-up && bun test tests/recorder` |

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
