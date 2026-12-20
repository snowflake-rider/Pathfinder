# Pi160 Service와 모니터링

systemd 유닛 `topst-nav.service` 하나가 Pi160에서 워커를 돌리고, 끝나거나 죽거나 멈추면 횟수 제한 없이 다시 띄웁니다.

- 워커 셸의 드레인은 [pi160-worker.md](pi160-worker.md)의 세션 절에 있습니다.
- 보드 실행(SSH 명령, D3-G zipapp) 세부는 Boards 문서에 있습니다.
- 실제 유닛 파일은 [`deploy/topst-nav.service`](../deploy/topst-nav.service)입니다.

## 프로세스 트리

워커가 자기 프로세스 트리의 루트입니다. 인코더는 스레드로 돌리고, 나머지는 자식으로 띄웁니다. 그래서 재시작 한 번에 모두 새로 뜹니다.

```text
systemd ── topst-nav.service
           └─ worker (asyncio, NavState와 인코더 스레드 소유)
              ├─ ssh → AI-G worker (C)        워커의 보드 포트로 되접속
              ├─ ssh → D3-G worker (Python)   SSH stdin으로 받은 zipapp, 같은 방식으로 되접속
              ├─ nats/publisher (C)           io/nats가 stdin에 GridState를 씀
              └─ ffmpeg                       BEV-CAM, 캡처가 열려 있는 동안만
```

## 유닛 설정

| 설정 | 이유 |
| --- | --- |
| `Type=notify` | 워커가 포트를 연 뒤 `READY=1`을 보내면 시작된 것으로 칩니다. |
| `Restart=always` | `systemctl stop`을 뺀 모든 종료(`Exit`, 크래시, kill 신호, 워치독 누락) 뒤에 다시 띄웁니다. `on-failure`는 Restart 뒤의 상태 0 종료를 건너뜁니다. |
| `RestartSec=3` | 크래시 루프가 프레임 예산에 필요한 CPU를 먹지 않게 합니다. |
| `StartLimitIntervalSec=0` | 시작 제한이 없습니다. systemd가 포기하거나 유닛을 failed로 두지 않습니다. |
| `WatchdogSec=10` | 10초 동안 `WATCHDOG=1`이 없으면 죽이고 다시 띄웁니다. |
| `KillMode=control-group` | 정지·재시작 신호가 유닛의 모든 프로세스에 가므로 워커보다 오래 사는 것이 없습니다. |
| `TimeoutStopSec=15` | SIGTERM 뒤 15초를 기다린 다음 남은 것에 SIGKILL을 보냅니다. |
| `SuccessExitStatus=143` | `systemctl stop`은 143(128 + SIGTERM)으로 끝납니다. 정상 정지로 쳐서 유닛이 `failed`가 아닌 `inactive`가 됩니다. |

실행 인자는 `/etc/topst-nav.env`의 `TOPST_NAV_ARGS`로 줍니다(`--aig-addr`, `--d3-addr`, `--allow`, `--nats`, `--video`, `--broadcast`). `ExecStart`는 `/opt/topst-rebuild/.venv/bin/python -I -m topst_nav run $TOPST_NAV_ARGS`입니다.

### 종료 상태

| 상태 | 원인 |
| --- | --- |
| 0 | Restart 명령 |
| 1 | `CaptureEnded` |
| 70 (`EXIT_CRASH`) | 보드 또는 퍼블리셔 실패 |
| 143 | `systemctl stop` |

## 동작

### 생존 신호

1. 워커는 포트를 연 뒤 `READY=1`을 보냅니다.
2. 그 뒤로는 진행이 있을 때만 `WATCHDOG=1`을 보냅니다.
3. 루프가 멈추면 핑이 끊기고, systemd가 워커를 다시 띄웁니다.

### 자식

- 시작할 때 인코더 스레드를 띄우고, 두 보드 워커를 SSH로 실행하고, `nats/publisher/`를 띄웁니다.
- FFmpeg는 캡처가 열려 있는 동안 돕니다. FFmpeg가 끝나면 `CaptureEnded`이고, Restart처럼 `Exit`로 워커가 끝납니다.

다음 중 하나라도 일어나면 워커는 상태 70으로 멈추고 systemd가 유닛 전체를 다시 띄웁니다.

- 보드 연결이 끊김
- 보드 SSH 세션이 스스로 끝나거나 `ssh`가 시작되지 않음
- 실행 후 8초 안에 두 보드가 모두 연결되지 않음
- stdin이 열려 있는데 `nats/publisher/`가 끝남(드레인 중 종료는 정상)

### 크래시와 Restart

크래시, 멈춤, Restart, `CaptureEnded`는 모두 세션을 끝내고 같은 재실행 경로를 탑니다.

1. 보드 연결을 먼저 닫습니다. 두 보드가 EOF를 보고 끝납니다.
2. 2초 뒤에도 남은 보드 세션에는 SIGTERM, 그 1초 뒤에 SIGKILL을 보냅니다.
3. `Exit`이면 퍼블리셔가 큐에 남은 것을 보낸 뒤 끝납니다. 크래시면 큐는 버려집니다.
4. systemd가 유닛을 다시 띄웁니다.
5. 새 워커는 새 세션에서 캡처 STARTING, 게이트 닫힘 상태로 시작합니다.

### 한 가지 형태

- 서비스는 곧바로 새 세션을 시작합니다.
- 명령은 Restart 하나뿐이고, 크래시와 같은 경로를 탑니다.
- 개발할 때는 터미널에서 워커를 실행합니다.
  - Ctrl-C나 Restart로 끝납니다.
  - 아무도 다시 띄우지 않습니다.
  - `NOTIFY_SOCKET`이 없으면 notify 쓰기를 건너뜁니다.

### D3-G로 코드 보내기

- 시작할 때마다 워커가 D3-G에 zipapp 하나를 SSH stdin으로 보냅니다. 여기에 코드와 바닥 기준 파일이 들어 있습니다.
- 기준 파일은 Pi160의 `/var/lib/topst-nav/floor-reference.bin`에 있습니다.
- 워커를 멈춘 상태에서 `python -m topst_nav calibrate`로 한 번 씁니다. 그 뒤 `systemctl start topst-nav`가 새 기준을 보냅니다.

### 비용

- AI-G는 워커가 재시작할 때마다 모델을 다시 읽습니다. 몇 초 걸립니다(추정).
- 그래서 Restart 뒤 경로는 `RestartSec`(3초)와 그 재로딩이 지난 뒤에야 보일 수 있습니다.
- 죽이고 다시 띄우는 테스트는 systemd가 있는 Linux가 필요합니다.

## 모니터링 (Beszel)

아직 만들지 않은 계획입니다. Beszel은 사람에게 Pi160의 상태(CPU 부하와 온도, 메모리, 디스크, 네트워크, systemd 서비스)를 보여 줍니다. 어떤 내비게이션 결정도 Beszel 지표를 읽지 않습니다.

### 구성

| 부분 | 위치 | 형태 | 포트 |
| --- | --- | --- | --- |
| Hub | Mac mini | Docker 컨테이너 `henrygd/beszel`, NATS·TimescaleDB 옆 | 8090, 웹 UI |
| Agent | Pi160 | `beszel-agent` 바이너리(arm64), systemd 서비스 `beszel-agent` | 45876, hub가 접속 |

### 연결

- **Tailscale 위 SSH 모드.** Hub가 Pi160의 Tailscale 주소(이름 `pi160`) 45876 포트로 agent에 접속합니다. Agent는 hub의 ED25519 키만 받고 셸을 주지 않습니다.
- **터널 없음.** NATS와 별개의 Tailscale 연결이라 NATS가 내려가도 동작합니다.
- **한 주소에만 바인드.** `LISTEN`은 Pi160의 Tailscale IPv4(`tailscale ip -4`)입니다. `0.0.0.0`이나 보드 네트워크 주소 `192.168.0.50`은 쓰지 않습니다. 유닛이 `tailscaled` 뒤에 시작하므로 부팅 때 바인드가 실패하지 않습니다.
- **대안.** Hub 컨테이너가 tailnet 주소에 닿지 못하면 WebSocket 모드로 바꿉니다. Agent가 `HUB_URL`로 `TOKEN`을 들고 나가서 접속합니다.

### 내비게이션과 분리

- 별도 서비스입니다. 내비게이션 서비스는 이를 시작하지 않습니다.
- Beszel 기본 하드닝에 `Nice=10`, `CPUQuota=10%`, `IOSchedulingClass=idle`을 더합니다.
- 읽기 전용입니다. BEV-CAM을 열지 않고 보드와 통신하지 않습니다.
- 알림은 사람에게 갑니다. 생존 신호는 내비게이션 서비스의 systemd 워치독 하나뿐입니다.

### 볼 것

- CPU 온도와 부하: 스로틀링이 계획과 렌더링을 늦추면 프레임이 200 ms 신선도 예산을 넘기고 경로가 stale로 숨겨집니다.
- 메모리: 워커와 FFmpeg가 나눠 씁니다.
- 디스크: 로그가 SD 카드를 채웁니다.
- 네트워크: 보드 링크와 Mac 링크.
- `SERVICE_PATTERNS=topst-*,beszel*`에 맞는 서비스.

### Agent 유닛(초안)

- `tailscaled` 뒤에 시작합니다.
- `LISTEN`, hub의 `KEY`, root 전용 `TOKEN_FILE`, `SERVICE_PATTERNS`를 설정합니다.
- `Restart=on-failure`를 씁니다.
- 키와 토큰은 hub의 Add System 대화상자에서 받습니다.
- 나머지는 Beszel 기본 유닛에 위의 낮은 우선순위 설정을 더한 것입니다.

---

[문서 목차로](README.md)
