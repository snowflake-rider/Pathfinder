<div align="center">

# `proto`

**`crosswalk.proto`와 `event_id.py` (uuid5).**

![Protocol Buffers](https://img.shields.io/badge/Protocol%20Buffers-4285F4?style=flat-square) ![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white) [![owner: P0](https://img.shields.io/badge/owner-P0-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec: Mac mini › Protobuf plan](https://img.shields.io/badge/spec-Mac%20mini%20%E2%80%BA%20Protobuf%20plan-0a7ea4?style=flat-square)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) ![check: make proto + pytest](https://img.shields.io/badge/check-make%20proto%20%2B%20pytest-2ea44f?style=flat-square)

**[루트 README](../README.md) · [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make proto && uv run pytest tests/test_contracts.py`

[English](README.en.md) · **한국어**

</div>

---

| 파일 | 내용 |
| --- | --- |
| [`crosswalk.proto`](crosswalk.proto) | GridState. SignalState와 Heartbeat는 signal-node에서 복사 |
| [`event_id.py`](event_id.py) | event_id (uuid5) |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P0, [BUILD_PLAN.md](../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) › Mac mini › Protobuf plan, Mac mini › NATS path |
| ✅ **검사** | `make proto && uv run pytest tests/test_contracts.py` |

설계와 규칙은 문서가 정하고, 정확한 값은 코드가 정합니다.

<p align="right"><a href="../README.md">↩ 상위 README로</a></p>
