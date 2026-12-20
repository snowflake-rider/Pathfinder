<div align="center">

# `src/topst_nav/replay`

**이 Mac에서 워커를 돌리기 위한 페이크 모음.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P4, P0](https://img.shields.io/badge/owner-P4%2C%20P0-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Verification › Build order](https://img.shields.io/badge/spec-Verification%20%E2%80%BA%20Build%20order-0a7ea4?style=flat-square)](../../../docs/verification.md) ![check make replay](https://img.shields.io/badge/check-make%20replay-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../../README.md) · [문서](../../../docs/verification.md) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `make replay SCENARIO=clear`

[English](README.en.md) · **한국어**

</div>

---

## 파일

| 파일 | 내용 |
| --- | --- |
| [`camera.py`](camera.py) | 가짜 카메라 |
| [`boards.py`](boards.py) | 가짜 보드 |
| [`video.py`](video.py) | 널(null) 비디오 싱크 |
| [`nats.py`](nats.py) | 가짜 NATS 퍼블리셔 |
| [`run.py`](run.py) | 리플레이 러너 |
| [`scenarios.py`](scenarios.py) | 시나리오 이름 |

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P4, 단 `scenarios.py`는 P0, [BUILD_PLAN.md](../../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [`docs/verification.md`](../../../docs/verification.md): Build order; [`docs/pi160-worker.md`](../../../docs/pi160-worker.md) |
| ✅ **검사** | `make replay SCENARIO=clear`, 그다음 `curl -s 127.0.0.1:8766/view` |

<p align="right"><a href="../../../README.md">↩ 상위 README로</a></p>
