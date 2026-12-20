<div align="center">

# `nats/publisher`

**Pi160 GridState 퍼블리셔. worker의 자식 프로세스입니다.**

![C](https://img.shields.io/badge/C-A8B9CC?style=flat-square&logo=c&logoColor=white) ![NATS](https://img.shields.io/badge/NATS-27AAE1?style=flat-square&logo=natsdotio&logoColor=white) [![owner: P5](https://img.shields.io/badge/owner-P5-6f42c1?style=flat-square)](../../BUILD_PLAN.md) [![spec: Mac mini › NATS path › Publisher and transport](https://img.shields.io/badge/spec-Mac%20mini%20%E2%80%BA%20NATS%20path%20%E2%80%BA%20Publisher%20and%20transport-0a7ea4?style=flat-square)](../../docs/mac-mini.md) ![check: make -C nats test](https://img.shields.io/badge/check-make%20--C%20nats%20test-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [문서](../../docs/mac-mini.md) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make -C nats test`

[English](README.en.md) · **한국어**

</div>

---

퍼블리셔는 다음을 합니다.

- stdin에서 길이 접두사가 붙은 GridState를 읽습니다.
- 3600개 메시지 큐를 유지합니다.
- `Nats-Msg-Id` = event_id로 JetStream에 발행합니다.
- ack가 올 때까지 같은 메시지를 다시 보냅니다. 서버 재시작 직후의 no responders도 재시도하고, JetStream이 거부할 때만 69로 종료합니다.
- stdin EOF에서 flush하고 종료합니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P5, [BUILD_PLAN.md](../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [`docs/mac-mini.md`](../../docs/mac-mini.md): NATS path › Publisher and transport |
| ✅ **검사** | `make -C nats test` |

기준은 문서이며, 이 파일은 문서를 가리키기만 합니다.

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
