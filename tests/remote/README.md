<div align="center">

# `tests/remote`

**이 Mac 대신 실제 aarch64 Linux 호스트에서 돌리는 검사.**

![Bash](https://img.shields.io/badge/bash-script-4EAA25?style=flat-square&logo=gnubash&logoColor=white) [![spec Review](https://img.shields.io/badge/spec-Review-0a7ea4?style=flat-square)](../../docs/verification.md) ![check proof3_arm64.sh](https://img.shields.io/badge/check-proof3__arm64.sh-2ea44f?style=flat-square)

**[↑ 상위 폴더](../README.md) · [루트 README](../../README.md) · [문서](../../docs/verification.md) · [한눈에 보기](#한눈에-보기)**

한 줄로 검사: `bash tests/remote/proof3_arm64.sh`

[English](README.en.md) · **한국어**

</div>

---

[검증 문서](../../docs/verification.md)가 요구하는 arm64 VM을 대신합니다. Pi160, AI-G, D3-G에서는 절대 실행하지 않습니다.

| 스크립트 | 증명하는 것 |
| --- | --- |
| [`proof3_arm64.sh`](proof3_arm64.sh) | Review › "The venv publish smoke test" (Verification › Venv smoke test). [BUILD_PLAN.md](../../BUILD_PLAN.md)는 이것을 Review proof 4라고 부르며, 스크립트 이름은 proof 3을 그대로 씁니다. |
| [`boards_aarch64.sh`](boards_aarch64.sh) | 다른 패키지 소속입니다. 이 README는 목록에만 올립니다. 무엇을 검사하는지는 스크립트를 직접 읽으세요. |

## proof3_arm64.sh

Mac의 저장소 루트에서 실행합니다:

```bash
bash tests/remote/proof3_arm64.sh                         # host pi@pi0805
PROOF3_HOST=pi@other-host bash tests/remote/proof3_arm64.sh
```

처음 실패한 단계에서 0이 아닌 값으로 끝납니다:

<details>
<summary><b>단계 자세히 보기 (6)</b></summary>

1. **새 복사본.** 호스트에서 `rm -rf ~/pathfinder-proof3/repo`를 실행한 뒤 작업 트리를 그곳에 복사합니다. 복사 대상은 `git ls-files` (추적 파일과 무시되지 않은 미추적 파일)이므로 `.venv`, `node_modules`, `.git`, 빌드 출력은 남겨 둡니다.
2. **Pi160의 venv.** [`docs/pi160-service.md`](../../docs/pi160-service.md)의 설치 명령을 씁니다: `uv sync --locked --no-dev --python 3.13`. `uv.lock` 그대로 설치하고 `topst_nav` 자체도 설치합니다. 이어서 `uv run` 없이 `.venv/bin/python -I -m topst_nav --help`를 실행해, 다시 sync하기 전에 유닛의 `ExecStart` 형태가 그 venv에서 도는지 확인합니다. `UV_PYTHON_DOWNLOADS=never`로 uv가 호스트 자체의 Python 3.13을 쓰게 하고, uv 캐시는 `~/pathfinder-proof3/uv-cache`에 둡니다. 스크립트는 설치된 모든 배포판을 wheel 태그와 함께 나열합니다. `manylinux`, `musllinux`, `any` 태그는 PyPI의 바이너리 wheel입니다. 태그가 `linux_aarch64`뿐이면 호스트에서 빌드한 wheel이며, 목록에 `SOURCE BUILD`로 표시됩니다.
3. **Python 테스트 묶음.** `uv run --locked pytest -q`를 실행하되 테스트 하나, `test_generated_code_is_fresh`는 뺍니다. 호스트에 protoc가 없기 때문입니다. 테스트 묶음은 저장소에 커밋된 생성 코드를 쓰고, 최신 여부 검사는 Mac의 `make verify`가 합니다.
4. **Replay 끝에서 끝까지.** `verify.sh preflight`, 그다음 `verify.sh flow clear person no_reference crc_bad stall`을 실행합니다. 이어서 evidence view 하나가 경로를 보여 주는지 확인합니다 (`route_visible: true`, `path: []`, `motion_clearance: null`).
5. **이 Mac의 moq-relay 0.22.0.** 스크립트가 `cargo install moq-relay --version =0.22.0 --locked`로 `/private/tmp/claude-<uid>/pathfinder-proof3/relay`에 한 번 빌드합니다. `CARGO_HOME`과 target 폴더도 그곳에 있으므로 `~/.cargo`는 건드리지 않습니다. 이후 실행은 그 빌드를 다시 씁니다. relay는 Mac의 Tailscale IPv4에서만, 포트 4443으로 수신합니다 (UDP의 QUIC, 그리고 TCP의 HTTP 인증서 fingerprint). 인증서는 자체 서명이고 auth는 꺼져 있으며, 삭제된 spike와 같습니다 (`git show ab5eeec:spikes/moq-status-track/relay.toml`).
6. **10 s 송출.** 호스트에서 스크립트가 `python -I -m topst_nav replay --scenario clear --video http://<mac-ip>:4443`을 시작합니다. 이것은 가짜 BEV 카메라가 공급하는 저장소 자체의 `io/video.py` 인코더이므로 카메라 장치를 열지 않습니다. 호스트의 구독자가 relay를 통해 `bev-01`을 따라가며 도착한 H.264 프레임을 셉니다. `PROOF3_PUBLISH_S`초 (기본값 12) 뒤에 스크립트가 `POST /command {"kind":"restart"}`를 보내고, worker는 0으로 종료해야 합니다. 받은 프레임이 10 fps 이상으로 미디어 시간 10 s 이상에 걸치고 keyframe이 하나 이상 있으면 이 단계를 통과합니다.

</details>

종료할 때는 실패한 뒤에도 스크립트가 relay와, 호스트에서 `~/pathfinder-proof3/`로부터 시작한 모든 프로세스를 멈춥니다. 로그는 `~/pathfinder-proof3/logs/` (install, pytest, replay, publish, subscriber)와 `~/pathfinder-proof3/repo/.verify/evidence/`에 남습니다. relay 로그는 scratch 폴더에 있습니다.

### 설정

| 변수 | 기본값 | 뜻 |
| --- | --- | --- |
| `PROOF3_HOST` | `pi@pi0805` | 비밀번호 없는 SSH로 접속하는 aarch64 호스트 |
| `PROOF3_REMOTE_DIR` | `pathfinder-proof3` | 호스트에서 쓰는 유일한 폴더, 홈 기준 상대 경로 |
| `PROOF3_SCRATCH` | `/private/tmp/claude-$(id -u)/pathfinder-proof3` | Mac의 relay 빌드, 설정, 로그 |
| `PROOF3_RELAY_IP` | `tailscale ip -4` | relay가 바인드하고 호스트가 접속하는 주소 |
| `PROOF3_RELAY_PORT` | `4443` | relay 포트 |
| `PROOF3_PUBLISH_S` | `12` | Restart 전에 worker가 송출하는 시간 |
| `PROOF3_MIN_FPS` | `10` | 구독자가 볼 수 있는 가장 낮은 프레임 속도 |
| `PROOF3_VIDEO_PORT` | `8767` | 송출 실행의 replay HTTP 포트, verify.sh의 8766과 겹치지 않게 함 |
| `PROOF3_FLOWS` | `clear person no_reference crc_bad stall` | 실행할 verify.sh flow |

### 필요한 것

- **호스트:** `~/.local/bin/uv` (또는 PATH)에 uv가 있는 aarch64 Linux, Python 3.13, gcc와 make (C 보드 테스트용), 그리고 curl, lsof, rsync. sudo도 Docker도 필요 없습니다.
- **Mac:** 한 번의 relay 빌드에 쓸 cargo, Tailscale, rsync, git.

### 증명하지 않는 것

- **실제 Pi160.** pi0805는 Debian 13과 시스템 Python 3.13.5를 쓰는 Raspberry Pi 5입니다. Pi160 자체의 OS와 Python 패치 수준은 확인하지 않습니다.
- **`tailscale cert`의 TLS 인증서로 Pi160에서 Mac relay까지.** 여기서 relay는 자체 서명 인증서를 쓰고, 클라이언트는 `http://` fingerprint URL로 그 인증서를 고정합니다.
- **Viewer.** 여기서는 아무것도 `<moq-watch>`에서 영상을 재생하지 않습니다. 구독자는 화면 없는 moq-rs reader입니다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 📦 **담당** | [BUILD_PLAN.md](../../BUILD_PLAN.md)에 명시되지 않음 |
| 📐 **명세** | [`docs/verification.md`](../../docs/verification.md): "The venv publish smoke test", Venv smoke test |
| ✅ **검사** | `bash tests/remote/proof3_arm64.sh` |

<p align="right"><a href="../../README.md">↩ 상위 README로</a></p>
