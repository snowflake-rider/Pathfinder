# Pi160 Service와 모니터링

systemd 유닛 `topst-nav.service` 하나가 Pi160에서 워커를 돌리고, 끝나거나 죽거나 멈추면 횟수 제한 없이 다시 띄운다.

- 워커 셸의 드레인은 [pi160-worker.md](pi160-worker.md)의 세션 절에 있다.
- 보드 실행(SSH 명령, D3-G zipapp) 세부는 Boards 문서에 있다.
- 실제 유닛 파일은 [`deploy/topst-nav.service`](../deploy/topst-nav.service), BEV-CAM 링크 규칙은 [`deploy/99-bev-cam.rules`](../deploy/99-bev-cam.rules)이다.

## 프로세스 트리

워커가 자기 프로세스 트리의 루트다. 인코더는 스레드로 돌리고, 나머지는 자식으로 띄운다. 그래서 재시작 한 번에 모두 새로 뜬다.

```text
systemd ── topst-nav.service
           └─ worker (asyncio, NavState와 인코더 스레드 소유)
              ├─ ssh → AI-G worker (C)        워커의 보드 포트로 되접속
              ├─ ssh → D3-G worker (Python)   SSH stdin으로 받은 zipapp, 같은 방식으로 되접속
              ├─ nats/publisher (C)           io/nats가 stdin에 GridState를 씀
              └─ ffmpeg                       /dev/bev-cam(BEV-CAM), 캡처가 열려 있는 동안만
```

## 유닛 설정

| 설정                                | 이유                                                                                                                                                                                           |
| ----------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Type=notify`                       | 워커가 포트를 연 뒤 `READY=1`을 보내면 시작된 것으로 친다.                                                                                                                                     |
| `Restart=always`                    | `systemctl stop`을 뺀 모든 종료(`Exit`, 크래시, kill 신호, 워치독 누락) 뒤에 다시 띄운다. `on-failure`는 Restart 뒤의 상태 0 종료를 건너뛴다.                                                  |
| `RestartSec=3`                      | 크래시 루프가 프레임 예산에 필요한 CPU를 먹지 않게 한다.                                                                                                                                       |
| `StartLimitIntervalSec=0`           | 시작 제한이 없다. systemd가 포기하거나 유닛을 failed로 두지 않는다.                                                                                                                            |
| `WatchdogSec=10`                    | 10초 동안 `WATCHDOG=1`이 없으면 죽이고 다시 띄운다. 워커의 드레인 상한(`DRAIN_BOUND_S`)은 이보다 짧다.                                                                                         |
| `KillMode=mixed`                    | SIGTERM은 워커에게만 간다. 워커가 자식을 드레인하고(퍼블리셔는 큐를 다 보냄) 143으로 끝난다. 그때나 `TimeoutStopSec`에 유닛에 남은 프로세스는 SIGKILL을 받으므로 워커보다 오래 사는 것이 없다. |
| `TimeoutStopSec=15`                 | SIGTERM 뒤 15초를 기다린 다음 남은 것에 SIGKILL을 보낸다. 드레인 상한보다 길다.                                                                                                                |
| `SuccessExitStatus=143`             | `systemctl stop`은 143(128 + SIGTERM)으로 끝난다. 정상 정지로 쳐서 유닛이 `failed`가 아닌 `inactive`가 된다.                                                                                   |
| `User=topst`, `Group=topst`         | root가 아닌 전용 사용자로 돈다. 보드 SSH 키와 `known_hosts`는 `/home/topst/.ssh`에 있다.                                                                                                       |
| `SupplementaryGroups=video`         | `/dev/bev-cam`을 열 수 있다.                                                                                                                                                                   |
| `StateDirectory=topst-nav`          | `/var/lib/topst-nav`를 topst 소유로 만든다. 바닥 기준 파일(`FLOOR_REFERENCE_PATH`)이 여기 있다.                                                                                                |
| `NoNewPrivileges=yes`, `UMask=0077` | 권한을 더 얻지 못하고, 만든 파일은 topst만 읽는다.                                                                                                                                             |

`/etc/topst-nav.env`(root 소유, 모드 0600)는 두 값을 준다. systemd가 사용자를 바꾸기 전에 읽는다.

- `TOPST_NATS_URL=nats://<user>:<pass>@<Mac>:4222`: 비밀번호가 들어 있으므로 인자가 아닌 환경 변수다. `ps`에 보이지 않는다. 워커와 `nats/publisher/`가 이 변수를 읽는다.
- `TOPST_NAV_ARGS`: `--aig-addr`, `--d3-addr`, `--allow`, `--video`, `--broadcast`. `--nats`는 쓰지 않는다.

`ExecStart`는 `/opt/topst-rebuild/.venv/bin/python -I -m topst_nav run $TOPST_NAV_ARGS`이다.

### 종료 상태

| 상태              | 원인                                              |
| ----------------- | ------------------------------------------------- |
| 0                 | Restart 명령                                      |
| 1                 | `CaptureEnded`                                    |
| 70 (`EXIT_CRASH`) | 보드 또는 퍼블리셔 실패, 시작 뒤나 시작 전의 예외 |
| 143               | `systemctl stop`                                  |
| 130               | 터미널에서 Ctrl-C                                 |

## 동작

### 생존 신호

1. 워커는 포트를 연 뒤 `READY=1`을 보낸다.
2. 그 뒤로는 진행이 있을 때만 `WATCHDOG=1`을 보낸다.
3. 루프가 멈추면 핑이 끊기고, systemd가 워커를 다시 띄운다.

### 자식

- 시작할 때 인코더 스레드를 띄우고, 두 보드 워커를 SSH로 실행하고, `nats/publisher/`를 띄운다.
- FFmpeg는 캡처가 열려 있는 동안 돈다. FFmpeg가 끝나면 `CaptureEnded`이고, Restart처럼 `Exit`로 워커가 끝난다.

다음 중 하나라도 일어나면 워커는 상태 70으로 멈추고 systemd가 유닛 전체를 다시 띄운다.

- 보드 연결이 끊김
- 보드 SSH 세션이 스스로 끝나거나 `ssh`가 시작되지 않음
- 실행 후 8초 안에 두 보드가 모두 연결되지 않음
- stdin이 열려 있는데 `nats/publisher/`가 끝남(드레인 중 종료는 정상)

### 크래시와 Restart

크래시, 멈춤, Restart, `CaptureEnded`는 모두 세션을 끝내고 같은 재실행 경로를 탄다.

1. 보드 연결을 먼저 닫는다. 두 보드가 EOF를 보고 끝난다.
2. 1.5초 뒤에도 남은 보드 세션에는 SIGTERM, 그 0.5초 뒤에 SIGKILL을 보낸다.
3. `Exit`이면 퍼블리셔가 큐에 남은 것을 보낸 뒤 끝난다. 크래시면 큐는 버려진다.
4. systemd가 유닛을 다시 띄운다.
5. 새 워커는 새 세션에서 캡처 STARTING, 게이트 닫힘 상태로 시작한다.

### 한 가지 형태

- 서비스는 곧바로 새 세션을 시작한다.
- 명령은 Restart 하나뿐이고, 크래시와 같은 경로를 탄다.
- 개발할 때는 터미널에서 워커를 실행한다.
  - Ctrl-C나 Restart로 끝난다.
  - 아무도 다시 띄우지 않는다.
  - `NOTIFY_SOCKET`이 없으면 notify 쓰기를 건너뛴다.

### D3-G로 코드 보내기

- 시작할 때마다 워커가 D3-G에 zipapp 하나를 SSH stdin으로 보낸다. 여기에 코드와 바닥 기준 파일이 들어 있다.
- 기준 파일은 Pi160의 `/var/lib/topst-nav/floor-reference.bin`에 있다.
- 워커를 멈춘 상태에서 `sudo -u topst /opt/topst-rebuild/.venv/bin/python -I -m topst_nav calibrate`로 한 번 쓴다. 그 뒤 `systemctl start topst-nav`가 새 기준을 보낸다.

### 비용

- AI-G는 워커가 재시작할 때마다 모델을 다시 읽는다. 몇 초 걸린다(추정).
- 그래서 Restart 뒤 경로는 `RestartSec`(3초)와 그 재로딩이 지난 뒤에야 보일 수 있다.
- 죽이고 다시 띄우는 테스트는 systemd가 있는 Linux가 필요하다.

## 설치

Pi160에 한 번 한다. 저장소는 `/opt/topst-rebuild`에 root 소유로 둔다. topst는 읽기만 한다.

### venv

```bash
cd /opt/topst-rebuild
sudo uv sync --locked --no-dev --python 3.13
```

- `uv.lock` 그대로 설치한다. 간접 의존성(예: `moq-ffi`)까지 lock의 버전이다.
- `topst_nav` 자체도 editable로 설치한다. `python -I`는 현재 폴더를 `sys.path`에 넣지 않으므로, 이것이 없으면 `ExecStart`가 시작하지 못한다.
- `requirements.txt`와 `requirements-dev.txt`는 lock을 `uv export`한 것이다. 각 파일 머리에 그 명령이 있고, `tests/io`가 lock과 같은지 검사한다.

### 사용자, SSH, 환경 파일

```bash
sudo useradd --system --user-group --groups video --create-home --home-dir /home/topst --shell /usr/sbin/nologin topst
sudo install -d -o topst -g topst /var/lib/topst-nav
sudo -u topst install -d -m 0700 /home/topst/.ssh
sudo -u topst ssh-keygen -t ed25519 -N '' -f /home/topst/.ssh/id_ed25519
sudo -u topst ssh topst@topst-ai-g true   # 호스트 키를 확인하고 known_hosts에 받는다. topst-d3-g도 같다.
sudo install -m 0600 -o root -g root topst-nav.env /etc/topst-nav.env
sudo install -m 0644 deploy/topst-nav.service /etc/systemd/system/
```

- 공개 키 `/home/topst/.ssh/id_ed25519.pub`를 두 보드 topst 사용자의 `authorized_keys`에 넣는다.
- 워커는 `StrictHostKeyChecking=yes`로 접속하므로 두 보드의 호스트 키가 `known_hosts`에 미리 있어야 한다.
- `video` 그룹은 손으로 돌리는 `calibrate`에 필요하다. 서비스는 `SupplementaryGroups=video`로 따로 받는다.

### BEV-CAM 링크

캡처는 `/dev/bev-cam` 하나만 연다. [`deploy/99-bev-cam.rules`](../deploy/99-bev-cam.rules)가 BEV-CAM에만 이 링크를 만든다.

1. `ls -l /dev/v4l/by-id/`에서 BEV-CAM의 `/dev/videoN`을 찾는다. 링크 이름만 보므로 카메라를 열지 않는다.
2. `udevadm info --attribute-walk --name=/dev/videoN`에서 `idVendor`가 있는 첫 부모의 `idVendor`, `idProduct`, `serial`을 읽는다. sysfs만 읽고 장치를 열지 않는다.
3. 규칙의 `XXXX` 자리에 그 값을 넣고 설치한다.

   ```bash
   sudo install -m 0644 deploy/99-bev-cam.rules /etc/udev/rules.d/
   sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=video4linux
   ls -l /dev/bev-cam
   ```

- 규칙은 BEV-CAM에만 맞아야 한다. 로버의 전면 카메라와 vendor, product가 같으면 `serial`이 둘을 가른다.
- `ATTR{index}=="0"`은 UVC 메타데이터 노드가 아닌 캡처 노드를 고른다.
- 값을 넣지 않으면 규칙이 아무것에도 맞지 않는다. 링크가 없으면 워커는 캡처를 시작하지 않는다. `/dev/video*`로 대신 여는 경로는 없다.

## 모니터링 (Beszel)

아직 만들지 않은 계획이다. Beszel은 사람에게 Pi160의 상태(CPU 부하와 온도, 메모리, 디스크, 네트워크, systemd 서비스)를 보여 준다. 어떤 내비게이션 결정도 Beszel 지표를 읽지 않는다.

### 구성

| 부분  | 위치     | 형태                                                          | 포트              |
| ----- | -------- | ------------------------------------------------------------- | ----------------- |
| Hub   | Mac mini | Docker 컨테이너 `henrygd/beszel`, NATS·TimescaleDB 옆         | 8090, 웹 UI       |
| Agent | Pi160    | `beszel-agent` 바이너리(arm64), systemd 서비스 `beszel-agent` | 45876, hub가 접속 |

### 연결

- **Tailscale 위 SSH 모드.** Hub가 Pi160의 Tailscale 주소(이름 `pi160`) 45876 포트로 agent에 접속한다. Agent는 hub의 ED25519 키만 받고 셸을 주지 않는다.
- **터널 없음.** NATS와 별개의 Tailscale 연결이라 NATS가 내려가도 동작한다.
- **한 주소에만 바인드.** `LISTEN`은 Pi160의 Tailscale IPv4(`tailscale ip -4`)이다. `0.0.0.0`이나 보드 네트워크 주소 `192.168.0.50`은 쓰지 않는다. 유닛이 `tailscaled` 뒤에 시작하므로 부팅 때 바인드가 실패하지 않는다.
- **대안.** Hub 컨테이너가 tailnet 주소에 닿지 못하면 WebSocket 모드로 바꾼다. Agent가 `HUB_URL`로 `TOKEN`을 들고 나가서 접속한다.

### 내비게이션과 분리

- 별도 서비스다. 내비게이션 서비스는 이를 시작하지 않는다.
- Beszel 기본 하드닝에 `Nice=10`, `CPUQuota=10%`, `IOSchedulingClass=idle`을 더한다.
- 읽기 전용이다. BEV-CAM을 열지 않고 보드와 통신하지 않는다.
- 알림은 사람에게 간다. 생존 신호는 내비게이션 서비스의 systemd 워치독 하나뿐이다.

### 볼 것

- CPU 온도와 부하: 스로틀링이 계획과 렌더링을 늦추면 프레임이 200 ms 신선도 예산을 넘기고 경로가 stale로 숨겨진다.
- 메모리: 워커와 FFmpeg가 나눠 쓴다.
- 디스크: 로그가 SD 카드를 채운다.
- 네트워크: 보드 링크와 Mac 링크.
- `SERVICE_PATTERNS=topst-*,beszel*`에 맞는 서비스.

### Agent 유닛(초안)

- `tailscaled` 뒤에 시작한다.
- `LISTEN`, hub의 `KEY`, root 전용 `TOKEN_FILE`, `SERVICE_PATTERNS`를 설정한다.
- `Restart=on-failure`를 쓴다.
- 키와 토큰은 hub의 Add System 대화상자에서 받는다.
- 나머지는 Beszel 기본 유닛에 위의 낮은 우선순위 설정을 더한 것이다.

---

[문서 목차로](README.md)
