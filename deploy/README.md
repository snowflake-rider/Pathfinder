<div align="center">

# `deploy`

**Pi160 워커의 systemd 유닛과 BEV-CAM udev 규칙.**

![systemd unit](https://img.shields.io/badge/systemd-unit-FCC624?style=flat-square&logo=linux&logoColor=white) [![owner P4](https://img.shields.io/badge/owner-P4-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec Pi160 › Service](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Service-0a7ea4?style=flat-square)](../docs/pi160-service.md) ![check pytest tests/io](https://img.shields.io/badge/check-pytest%20tests/io-2ea44f?style=flat-square)

**[루트 README](../README.md) · [문서](../docs/pi160-service.md) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `uv run pytest tests/io`

[English](README.en.md) · **한국어**

</div>

---

[`topst-nav.service`](topst-nav.service)와 [`99-bev-cam.rules`](99-bev-cam.rules)는 여기서 텍스트로만 검사합니다. 이 Mac에는 절대 설치하지 않습니다.

- **유닛.** `topst` 사용자로 돌고, NATS URL은 `/etc/topst-nav.env`의 `TOPST_NATS_URL`로 받습니다.
- **udev 규칙.** BEV-CAM 하나에만 `/dev/bev-cam`을 만듭니다. `XXXX` 자리는 설치할 때 그 카메라의 값으로 채웁니다.
- **설치.** venv(`uv sync --locked --no-dev --python 3.13`), 사용자, SSH 키, 규칙 순서는 [`docs/pi160-service.md`](../docs/pi160-service.md)의 설치 절에 있습니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | P4, [BUILD_PLAN.md](../BUILD_PLAN.md) 참고 |
| 📐 **명세** | [`docs/pi160-service.md`](../docs/pi160-service.md) |
| ✅ **검사** | `uv run pytest tests/io` |

<p align="right"><a href="../README.md">↩ 상위 README로</a></p>
