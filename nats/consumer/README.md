<div align="center">

# `nats/consumer`

**Mac 레코더 컨슈머. Bun의 자식 프로세스입니다.**

![C](https://img.shields.io/badge/C-A8B9CC?style=flat-square&logo=c&logoColor=white) ![NATS](https://img.shields.io/badge/NATS-27AAE1?style=flat-square&logo=natsdotio&logoColor=white) [![owner: P5](https://img.shields.io/badge/owner-P5-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec: Mac mini › Recorder › Consumer](https://img.shields.io/badge/spec-Mac%20mini%20%E2%80%BA%20Recorder%20%E2%80%BA%20Consumer-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: make -C nats test](https://img.shields.io/badge/check-make%20--C%20nats%20test-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make -C nats test`

[English](README.en.md) · **한국어**

</div>

---

컨슈머는 다음을 합니다.

- `recorder`로 CROSSWALK와 `hb.>`를 읽습니다.
- `received_at`을 찍습니다.
- libpq로 행을 씁니다.
- 저장한 뒤에 ack합니다.
- SQLSTATE class 23은 terminate합니다.
- SignalState와 Heartbeat마다 `ConsumerLine` JSON을 한 줄씩 출력합니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P5, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini › Recorder › Consumer |
| ✅ **검사** | `make -C nats test` |

기준은 문서이며, 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
