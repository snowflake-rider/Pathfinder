<div align="center">

# `deploy`

**The systemd unit for the Pi160 worker, and the BEV-CAM udev rule.**

![systemd unit](https://img.shields.io/badge/systemd-unit-FCC624?style=flat-square&logo=linux&logoColor=white) [![owner P4](https://img.shields.io/badge/owner-P4-6f42c1?style=flat-square)](../BUILD_PLAN.md) [![spec Pi160 › Service](https://img.shields.io/badge/spec-Pi160%20%E2%80%BA%20Service-0a7ea4?style=flat-square)](../docs/pi160-service.md) ![check pytest tests/io](https://img.shields.io/badge/check-pytest%20tests/io-2ea44f?style=flat-square)

**[Root README](../README.en.md) · [Docs](../docs/pi160-service.md) · [At a glance](#at-a-glance)**

Check in one line: `uv run pytest tests/io`

**English** · [한국어](README.md)

</div>

---

[`topst-nav.service`](topst-nav.service) and [`99-bev-cam.rules`](99-bev-cam.rules) are checked as text here. They are never installed on this Server.

- **Unit.** Runs as the `topst` user and takes the NATS URL from `TOPST_NATS_URL` in `/etc/topst-nav.env`.
- **udev rule.** Makes `/dev/bev-cam` for the BEV-CAM alone. Fill in the `XXXX` values with that camera's own at install.
- **Install.** The venv (`uv sync --locked --no-dev --python 3.13`), the user, the SSH key and the rule, in order, are in the install section of [`docs/pi160-service.md`](../docs/pi160-service.md).

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | P4, see [BUILD_PLAN.md](../BUILD_PLAN.md) |
| 📐 **Spec** | [`docs/pi160-service.md`](../docs/pi160-service.md) |
| ✅ **Check** | `uv run pytest tests/io` |

<p align="right"><a href="../README.en.md">↩ Back to top-level README</a></p>
