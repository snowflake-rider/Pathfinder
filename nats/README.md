<div align="center">

# `nats`

**두 NATS 클라이언트. nats.c와 protobuf-c 위에서 C로 작성했습니다.**

![C](https://img.shields.io/badge/C-A8B9CC?style=flat-square&logo=c&logoColor=white) ![NATS](https://img.shields.io/badge/NATS-27AAE1?style=flat-square&logo=natsdotio&logoColor=white) [![owner: P5, P0](https://img.shields.io/badge/owner-P5%2C%20P0-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Mac mini › NATS path](https://img.shields.io/badge/spec-Mac%20mini%20%E2%80%BA%20NATS%20path-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: make -C nats test](https://img.shields.io/badge/check-make%20--C%20nats%20test-2ea44f?style=flat-square)

**[루트 README](../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make -C nats test`

[English](README.en.md) · **한국어**

</div>

---

`include/`와 `gen/`은 P0의 계약입니다.

## 폴더

| 폴더 | 내용 |
| --- | --- |
| [`publisher/`](publisher/README.md) | Pi160 GridState 퍼블리셔. worker의 자식 프로세스 |
| [`consumer/`](consumer/README.md) | Mac 레코더 컨슈머. Bun의 자식 프로세스 |
| [`include/`](include/README.md) | `io/nats`와 C 퍼블리셔가 공유하는 `topst_nats.h` (P0) |
| [`gen/`](gen/README.md) | 생성된 protobuf-c 코드 (P0) |
| [`tests/`](tests/README.md) | C 테스트 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P5. `include/`와 `gen/`은 P0 담당, [BUILD_PLAN.md](../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini › NATS path, Mac mini › Recorder |
| ✅ **검사** | `make -C nats test` |

설계와 규칙은 문서가 정하고, 정확한 값은 코드가 정합니다.

<p align="right"><a href="../README.md">↩ 상위 README로</a></p>
