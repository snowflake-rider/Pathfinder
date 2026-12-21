<div align="center">

# `tests/remote`

**Checks that run on a real aarch64 Linux host instead of this Server.**

![Bash](https://img.shields.io/badge/bash-script-4EAA25?style=flat-square&logo=gnubash&logoColor=white) [![spec Review](https://img.shields.io/badge/spec-Review-0a7ea4?style=flat-square)](../../docs/verification.md) ![check proof3_arm64.sh](https://img.shields.io/badge/check-proof3__arm64.sh-2ea44f?style=flat-square)

**[↑ Parent folder](../README.en.md) · [Root README](../../README.en.md) · [Docs](../../docs/verification.md) · [At a glance](#at-a-glance)**

Check in one line: `bash tests/remote/proof3_arm64.sh`

**English** · [한국어](README.md)

</div>

---

They stand in for the arm64 VM that [the verification doc](../../docs/verification.md) asks for. They never run on Pi160, AI-G or D3-G.

| Script | Proves |
| --- | --- |
| [`proof3_arm64.sh`](proof3_arm64.sh) | Review › "The venv publish smoke test" (Verification › Venv smoke test). [BUILD_PLAN.md](../../BUILD_PLAN.md) calls it Review proof 4; the script keeps the name proof 3. |
| [`boards_aarch64.sh`](boards_aarch64.sh) | Belongs to another package. This README only lists it. Read the script itself for what it checks. |

## proof3_arm64.sh

Run it from the Server, at the repo root:

```bash
bash tests/remote/proof3_arm64.sh                         # host pi@pi0805
PROOF3_HOST=pi@other-host bash tests/remote/proof3_arm64.sh
```

It exits non-zero at the first failed step:

<details>
<summary><b>Show every step (6)</b></summary>

1. **Fresh copy.** It runs `rm -rf ~/pathfinder-proof3/repo` on the host, then copies the working tree there. The copy is `git ls-files` (tracked plus untracked, not ignored), so `.venv`, `node_modules`, `.git` and build output stay behind.
2. **Pi160's venv.** It uses the install command in [`docs/pi160-service.md`](../../docs/pi160-service.md): `uv sync --locked --no-dev --python 3.13`. That installs exactly `uv.lock`, and `topst_nav` itself. Then it runs `.venv/bin/python -I -m topst_nav --help` without `uv run`, so the unit's `ExecStart` form is checked from that venv before anything re-syncs. `UV_PYTHON_DOWNLOADS=never` makes uv use the host's own Python 3.13, and the uv cache lives in `~/pathfinder-proof3/uv-cache`. The script lists every installed distribution with its wheel tag. A `manylinux`, `musllinux` or `any` tag is a binary wheel from PyPI. A bare `linux_aarch64` tag means the wheel was built on the host, and the list marks it `SOURCE BUILD`.
3. **Python suite.** It runs `uv run --locked pytest -q` with one test left out, `test_generated_code_is_fresh`, because the host has no protoc. The suite uses the generated code committed in the repo, and `make verify` on the Server runs the freshness check.
4. **Replay end to end.** It runs `verify.sh preflight`, then `verify.sh flow clear person no_reference crc_bad stall`. Then it checks that one evidence view shows a route (`route_visible: true`, `path: []`, `motion_clearance: null`).
5. **moq-relay 0.22.0 on this Server.** The script builds it once with `cargo install moq-relay --version =0.22.0 --locked` into `/private/tmp/claude-<uid>/pathfinder-proof3/relay`. `CARGO_HOME` and the target folder live there too, so `~/.cargo` is not touched. Later runs reuse that build. The relay listens only on the Server's Tailscale IPv4 (QUIC on UDP, plus the HTTP certificate fingerprint on TCP), on port 4443. Its certificate is self-signed and auth is off, as in the removed spike (`git show ab5eeec:spikes/moq-status-track/relay.toml`).
6. **10 s publish.** On the host, the script starts `python -I -m topst_nav replay --scenario clear --video http://<server-ip>:4443`. That is the repo's own `io/video.py` encoder, fed by the fake BEV camera, so no camera device is opened. A subscriber on the host follows `bev-01` through the relay and counts the H.264 frames that arrive. After `PROOF3_PUBLISH_S` seconds (default 12) the script sends `POST /command {"kind":"restart"}`, and the worker must exit 0. The step passes when the frames received span at least 10 s of media time at 10 fps or more, with at least one keyframe.

</details>

On exit, even after a failure, the script stops the relay and every process started from `~/pathfinder-proof3/` on the host. Logs stay in `~/pathfinder-proof3/logs/` (install, pytest, replay, publish, subscriber) and `~/pathfinder-proof3/repo/.verify/evidence/`. The relay log is in the scratch folder.

### Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `PROOF3_HOST` | `pi@pi0805` | aarch64 host, reached with passwordless SSH |
| `PROOF3_REMOTE_DIR` | `pathfinder-proof3` | the only folder written on the host, relative to its home |
| `PROOF3_SCRATCH` | `/private/tmp/claude-$(id -u)/pathfinder-proof3` | relay build, config and log on the Server |
| `PROOF3_RELAY_IP` | `tailscale ip -4` | address the relay binds and the host dials |
| `PROOF3_RELAY_PORT` | `4443` | relay port |
| `PROOF3_PUBLISH_S` | `12` | how long the worker publishes before Restart |
| `PROOF3_MIN_FPS` | `10` | lowest frame rate the subscriber may see |
| `PROOF3_VIDEO_PORT` | `8767` | replay HTTP port for the publish run, kept off verify.sh's 8766 |
| `PROOF3_FLOWS` | `clear person no_reference crc_bad stall` | verify.sh flows to run |

### Needs

- **The host:** aarch64 Linux with uv at `~/.local/bin/uv` (or on PATH), Python 3.13, gcc and make (for the C board tests), plus curl, lsof and rsync. No sudo, no Docker.
- **The Server:** cargo for the one-time relay build, Tailscale, rsync and git.

### What it does not prove

- **The real Pi160.** pi0805 is a Raspberry Pi 5 running Debian 13 with the system Python 3.13.5. Pi160's own OS and Python patch level are not checked.
- **Pi160 to the Server relay over the TLS certificate from `tailscale cert`.** The relay here uses a self-signed certificate, and the client pins it through the `http://` fingerprint URL.
- **The viewer.** Nothing here plays the video in `<moq-watch>`. The subscriber is a headless moq-rs reader.

## At a glance

| Item | Details |
| --- | --- |
| 📦 **Owner** | Not named in [BUILD_PLAN.md](../../BUILD_PLAN.md) |
| 📐 **Spec** | [`docs/verification.md`](../../docs/verification.md): "The venv publish smoke test", Venv smoke test |
| ✅ **Check** | `bash tests/remote/proof3_arm64.sh` |

<p align="right"><a href="../../README.en.md">↩ Back to top-level README</a></p>
