<div align="center">

# `recorder`

**Mac 쪽: 페이지를 서빙하고 `nats/consumer`를 띄우는 Bun 프로세스 하나.**

![TypeScript / Bun](https://img.shields.io/badge/TypeScript%20%2F%20Bun-000000?style=flat-square&logo=bun&logoColor=white) ![TimescaleDB](https://img.shields.io/badge/TimescaleDB-FDB515?style=flat-square&logo=timescale&logoColor=black) [![owner: P0, P5, P6](https://img.shields.io/badge/owner-P0%2C%20P5%2C%20P6-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Mac mini](https://img.shields.io/badge/spec-Mac%20mini-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: services-up + bun test](https://img.shields.io/badge/check-services--up%20%2B%20bun%20test-2ea44f?style=flat-square)

**[루트 README](../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make services-up && bun test tests/recorder tests/server`

[English](README.en.md) · **한국어**

</div>

---

- **Bun 프로세스:** `main.ts`, `http.ts`, `session.ts`. 페이지를 서빙하고 [`nats/consumer`](../nats/consumer/README.md)를 띄웁니다.
- **TimescaleDB:** `schema.sql`과 `bind.sql`.
- **로컬 NATS와 TimescaleDB:** `compose.yml`.

| 파일 | 담당 |
| --- | --- |
| [`schema.sql`](schema.sql), [`contracts.ts`](contracts.ts) | P0 |
| [`bind.sql`](bind.sql), [`compose.yml`](compose.yml) | P5 |
| [`main.ts`](main.ts), [`http.ts`](http.ts), [`session.ts`](session.ts) | P6 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P0, P5, P6 (파일별, 위 표 참고), [BUILD_PLAN.md](../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini, Mac mini › Recorder, Viewer › Routes |
| ✅ **검사** | `make services-up && bun test tests/recorder tests/server` |

설계와 규칙은 문서가 정하고, 정확한 값은 코드가 정합니다.

<p align="right"><a href="../README.md">↩ 상위 README로</a></p>
