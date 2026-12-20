<div align="center">

# `src/topst_nav/io`

**코어를 둘러싼 I/O 셸.**

![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white) [![owner P4](https://img.shields.io/badge/owner-P4-6f42c1?style=flat-square)](../../../BUILD_PLAN.md) [![spec Pi160 › Worker](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Worker-0a7ea4?style=flat-square)](../../../docs/pi160-worker.md) ![check pytest tests/io](https://img.shields.io/badge/check-pytest%20tests/io-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../../README.md) · [문서](../../../docs/pi160-worker.md) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/io`

[English](README.en.md) · **한국어**

</div>

---

이벤트를 `step()`에 넣고, `step()`이 낸 효과를 실행합니다.

## 모듈

[`capture`](capture.py) · [`boards`](boards.py) · [`http`](http.py) · [`runtime`](runtime.py) · [`video`](video.py) · [`nats`](nats.py) · [`notify`](notify.py) · [`procs`](procs.py)

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P4, [BUILD_PLAN.md](../../../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [`docs/pi160-worker.md`](../../../docs/pi160-worker.md); [`docs/pi160-service.md`](../../../docs/pi160-service.md) |
| ✅ **검사** | `uv run pytest tests/io` |

<p align="right"><a href="../../../README.md">↩ 상위 README로</a></p>
