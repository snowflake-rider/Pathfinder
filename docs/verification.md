# 검증

무엇을 어떤 명령으로 검사하고, 각 검사가 무엇을 증명하는지 정리한다.

모든 검사는 오프라인으로 이 Mac에서 돌고, aarch64 검사는 pi0805(Pi160과 같은 Raspberry Pi 5)에서 돈다. 지난 버그는 하나하나 이름 붙은 테스트로 남아 있다. 정확한 경우는 테스트가 갖고, 이 문서는 각 묶음이 무엇을 증명하는지만 적는다.

## 명령 한눈에 보기

| 명령                                                            | 하는 일                                                      |
| --------------------------------------------------------------- | ------------------------------------------------------------ |
| `make verify`                                                   | `verify-nav`와 `verify-mac`을 차례로 실행한다. 전체 검사.    |
| `make verify-nav`                                               | 내비게이션 쪽: pytest, AI-G C 테스트, gate model             |
| `make verify-mac`                                               | Mac 쪽: 로컬 서비스를 띄운 뒤 C NATS 클라이언트와 Bun 테스트 |
| `uv run pytest tests/parity`                                    | parity 테스트만                                              |
| `make replay SCENARIO=<name>`                                   | 가짜 BEV-CAM과 가짜 보드로 worker를 replay 모드로 실행       |
| `.claude/skills/verify-topst-nav/verify.sh flow <scenario ...>` | replay 시나리오를 끝에서 끝까지 몰고 증거를 남김             |
| `bash tests/remote/boards_aarch64.sh`                           | pi0805에서 보드 코드 빌드와 테스트                           |
| `bash tests/remote/proof3_arm64.sh`                             | pi0805에서 고정된 venv로 영상 송출 smoke test                |

개발과 테스트 명령은 모두 `uv run …`으로 돈다. 테스트 폴더별 안내는 [tests/README.md](../tests/README.md)에 있다.

## make verify

### verify-nav

1. `uv run pytest -q tests`: core, io, parity, boards, e2e, traffic, 계약 테스트. `tests/recorder`, `tests/server`, `tests/ui`는 뺀다.
2. `make -C boards/aig test`: AI-G C 필터와 golden bytes, 가짜 NPU 런타임 위의 worker.
3. gate model: `uv run python -I .claude/skills/prove-nav-gate/model/check.py --impl impl_core --mutants`. 실제 core에 대해 돈다.

### verify-mac

1. `services-up`: `recorder/compose.yml`의 로컬 서비스를 띄운다.
2. `make -C nats test`: C NATS publisher와 consumer.
3. `bun test tests/recorder tests/server tests/ui`: 레코더, 서버, UI.

`tests/recorder`는 experiment 테이블을 비운다. 기본으로 `services-up`의 DB(포트 5433)를 쓰고, 다른 DB는 `TOPST_PG_PORT`로 가리킨다. 지킬 데이터가 없는 DB에서만 돌린다.

## 영역별로 증명하는 것

| 영역              | 증명하는 것                                                                                                                                                                                                                                          | 테스트                                                    |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| 리듀서 표         | 지난 버그마다 이벤트 순서와 기대 상태, 효과를 표로 고정한다.                                                                                                                                                                                         | `tests/core`                                              |
| 속성 테스트       | 경로는 장애물을 지나지 않는다. gate는 세 번째 깨끗한 쌍에서만 열린다. 모든 `ViewState`는 `path: []`, `motion_clearance: null`이다. 한 프로세스 안에서 session은 바뀌지 않는다.                                                                       | `tests/core`                                              |
| 소프트웨어 결함   | 잘못된 답, 늦은 답, `seq`가 틀린 답, CRC가 안 맞는 답을 처리한다. 시작 뒤 무엇이든 예외를 던지면 worker는 시작한 부분을 모두 닫고 상태 70으로 끝난다. 죽은 worker는 새 session으로 다시 뜬다. kill 테스트는 systemd가 있는 Linux가 필요하다.         | `tests/core`, `tests/io` (`test_runtime_crash.py`)        |
| Session 식별      | Restart나 재시작마다 새 session을 받아 `(session, seq)`가 유일하다.                                                                                                                                                                                  | `tests/core`                                              |
| Parity            | 고정된 replay 레이아웃이 기대한 경로를 내고, 다르면 그 차이가 설명되어 있다.                                                                                                                                                                         | `tests/parity`                                            |
| 시간 예산         | `Budgets.validate()`는 합이 200 ms를 넘는 예산을 거부한다.                                                                                                                                                                                           | `tests/test_contracts.py`                                 |
| 프로토콜과 스키마 | C 헤더가 `core/protocol.py`와 맞다. golden bytes가 AI-G C 출력과 `parse_aig`를 묶는다. 잘리거나 이어 붙은 JPEG는 거부된다.                                                                                                                           | `tests/fixtures`, `boards/aig`                            |
| 바닥 감지         | 감지기가 기준 fixture와 일치한다. 얇고 기울어진 벽에는 경로가 나지 않는다. 보정은 나쁜 기준 이미지를 거부한다.                                                                                                                                       | `tests/boards`, `tests/parity`                            |
| 레코더            | session이 녹화에 묶이고, 행은 한 번만 저장되며, 모르는 값은 NULL로 남는다. 잘못된 메시지는 버려지고 행이 되지 않는다. 다시 재생된 backlog의 session은 열린 녹화나 Restart가 기다리는 이름을 가져가지 않는다.                                         | `tests/recorder` (`bind_backlog.test.ts`), `tests/server` |
| 서버 경계         | consumer가 뜨지 못하거나 읽기가 실패해도 서버는 살아 있고 consumer를 다시 띄운다. 페이지가 그릴 수 없는 `/view` 답은 거부한다. 녹화 이름 규칙은 Pi160에 Restart를 묻기 전에 확인한다. `POST /command`는 viewer 자기 포트의 loopback origin만 받는다. | `tests/server` (`boundaries.test.ts`)                     |
| View poll과 명령  | 페이지가 `/view`를 poll하고, 모든 상태에서 Restart를 보여 주며, LIVE가 아니면 영상을 숨긴다. Restart는 Ok와 새 session을 받는다.                                                                                                                     | `tests/ui`, `tests/server`                                |
| NATS publisher    | LIVE에서 새 프레임만 보내고, 3,600개가 쌓이면 가장 오래된 것을 버리며, 종료할 때 큐를 비운다.                                                                                                                                                        | `nats/tests`                                              |
| Liveness          | 그려진 LIVE 프레임만 watchdog을 깨운다. 멈춘 worker는 다시 시작된다.                                                                                                                                                                                 | `tests/io`                                                |
| 순수 core         | `core/`는 I/O나 시계를 import하지 않고, `NavState`는 `core/state.py`만 만든다.                                                                                                                                                                       | `tests/core`                                              |
| 신호등 쪽         | 신호등 프로세스 없이도 내비게이션이 돌고, 어떤 신호등 판독도 `step()` trace를 바꾸지 않는다.                                                                                                                                                         | `tests/traffic`                                           |
| BEV-CAM만         | 카메라를 여는 모듈은 `io/capture` 하나뿐이고, 그 모듈은 BEV-CAM만 연다.                                                                                                                                                                              | `tests/io`                                                |

## Gate model

[prove-nav-gate](../.claude/skills/prove-nav-gate/SKILL.md)는 범위를 정한 model check다. 프레임, 보드 답(제때와 늦게), 타임아웃, Tick, `CaptureStarted`, `CaptureEnded`, Restart, capture 상태에 없는 이벤트, watchdog 만료가 일어날 수 있는 모든 순서를 시도하고, 매 단계 뒤에 일곱 약속을 확인한다.

1. 경로는 깨끗하고 새로운 쌍이 연속 세 번 온 뒤에만 보이고, AI-G가 사람을 보고하는 동안에는 절대 보이지 않는다.
2. 화면의 경로는 이 session의 가장 새 계획이다.
3. `inflight`를 떠나는 프레임은 같은 `step()`에서 그려진다.
4. 새 프레임은 두 보드가 모두 비었을 때만 나간다. 실제 capture task처럼 보드가 바쁘든 아니든 모든 LIVE 상태에서 프레임을 넣고, 넣은 이벤트가 아니라 `step()`이 내는 `SendToBoards`를 본다.
5. Restart는 모든 상태에서 Ok로 답하고, Restart와 watchdog 만료는 모두 새 프로세스를 시작한다.
6. capture 상태에 해당 규칙이 없는 이벤트는 아무것도 바꾸지 않고 `PublishView`만 낸다.
7. 프레임을 그린 LIVE `step()`만 watchdog을 깨운다.

- 범위: session 3개, session마다 프레임 8개, 시간 단위 4개.
- `--mutants`는 먼저 일부러 망가뜨린 변형 8개를 돌려 각각이 잡히는지 본다. 하나라도 안 잡히면 검사가 눈을 잃은 것이다.
- 종료 코드: `0` 모두 성립, `1` 약속이 깨짐, `2` 변형을 못 잡음.
- gate 규칙이나 `core/state.py`, `gate.py`, `budgets.py`를 바꾸면 다시 돌린다.

## Replay 시나리오

[verify-topst-nav](../.claude/skills/verify-topst-nav/SKILL.md)는 뷰어처럼 `GET /view`와 `POST /command`만으로 replay worker를 몬다. `step()`이나 `NavState`를 직접 건드리지 않으므로, `make verify`와는 다른 것을 증명한다. 증거는 `.verify/evidence/<run id>/`에 남는다.

| 시나리오        | 보는 것                                                                |
| --------------- | ---------------------------------------------------------------------- |
| `clear`         | 기준 이미지가 있고 길이 막히지 않음: 세 쌍 뒤에 경로가 보인다          |
| `person`        | AI-G가 사람을 보고: 프레임을 잡고 경로를 숨긴다                        |
| `no_reference`  | D3-G가 `NO_REFERENCE`로 거부: 이유 `recalibrate`                       |
| `crc_bad`       | 보드 답의 crc가 프레임과 다름: `Reject(CRC_MISMATCH)`                  |
| `stall`         | 보드가 끝내 답하지 않음: 아무것도 그려지지 않고 watchdog ping이 멈춘다 |
| `wall`          | 건널목을 가로막는 벽: `NO_PATH`                                        |
| `empty`         | D3-G 영역 목록이 비어 있음: `Reject(EMPTY)`                            |
| `board_timeout` | 보드가 `board_reply_ms`를 넘김: 프레임을 잡고 gate를 초기화한다        |
| `capture_end`   | 카메라 스트림이 끝남: `Exit(CAPTURE_ENDED)`, 상태 1                    |

- 각 flow는 시나리오의 핵심 상태를 기다리고, `path`와 `motion_clearance`를 확인하고, Restart를 보낸 뒤 새 session에서 같은 상태를 다시 확인한다.
- 기본 증명은 `verify.sh flow clear person no_reference crc_bad stall`, 이어서 `flow wall empty board_timeout capture_end`.
- `tests/e2e`가 같은 시나리오를 pytest로 돌린다.

## aarch64 원격 검사

pi0805에서만 돈다. Pi160, AI-G, D3-G에서는 절대 실행하지 않는다. 자세한 단계와 설정은 [tests/remote/README.md](../tests/remote/README.md)에 있다.

- **보드 worker** (`boards_aarch64.sh`, 호스트는 `BOARDS_HOST`, 기본 `pi@pi0805`)
  - AI-G NPU worker가 gcc `-Werror`로 빌드되고 가짜 NPU 런타임에서 돈다.
  - `tests/boards`와 바닥 parity 테스트가 호스트 Python 3.13에서 돈다.
  - D3-G worker의 답이 모든 parity fixture에서 이 Mac의 답과 바이트 단위로 같다.
- **Venv smoke test** (`proof3_arm64.sh`, 호스트는 `PROOF3_HOST`, 기본 `pi@pi0805`)
  - 고정된 venv가 wheel만으로 설치된다.
  - pytest 묶음과 replay flow 5개가 통과한다.
  - `io/video`가 moq-relay를 거쳐 구독자에게 H.264를 보낸다. 10 fps 이상, 미디어 시간 10 s 이상, keyframe 하나 이상이어야 통과한다.
  - 의존성 고정 버전을 올리면 merge 전에 이 검사를 통과해야 한다.

## 자동 검사가 다루지 않는 것

- 실제 AI-G 보드 위의 NPU 감지기
- 실제 BEV-CAM에서의 `python -m topst_nav calibrate`
- 실제 AI-G와 D3-G로의 SSH 보드 실행. 가짜 `ssh`로만 시뮬레이션한다.
- 실제 카메라와 보드를 쓰는 live 모드
- 브라우저의 영상 재생과 `tailscale cert` 인증서를 쓰는 relay
- NATS 서버 재시작 뒤 publisher 재연결과 큐 넘침의 끝에서 끝까지 흐름
- 단독 stale 구간, 얇은 벽, 사람이 아닌 AI-G 상자는 replay 시나리오가 없고 unit과 parity 테스트만 다룬다.

## 빌드 순서

1~6단계는 내비게이션이며 먼저 온다. 7~11단계는 이들을 막지 않는다. 내비게이션은 Mac 없이도 그대로 돈다.

| 단계 | 내용                                                                   | 검사                                            |
| ---- | ---------------------------------------------------------------------- | ----------------------------------------------- |
| 1    | 뼈대: 프로젝트 파일, Makefile, core id와 프로토콜, C 헤더와 proto 검사 | `make verify`                                   |
| 2    | gate와 명령을 갖춘 core 리듀서                                         | `tests/core`, gate model                        |
| 3    | 순수 함수인 planner와 바닥 감지기                                      | `tests/core`, `tests/parity`                    |
| 4    | io 셸: capture, boards, runtime, http, notify                          | `tests/io`                                      |
| 5    | 서비스: systemd 유닛, replay 끝에서 끝까지                             | `make replay`, `tests/e2e`, Linux의 kill 테스트 |
| 6    | 보드 worker: AI-G의 C, D3-G의 Python                                   | `make -C boards/aig test`, `tests/parity`       |
| 7    | 레코더: 스키마, C publisher와 consumer, session API                    | `make -C nats test`, `bun test tests/recorder`  |
| 8    | 가짜 신호등과 신호등 배지                                              | `bun test tests/ui`, `tests/traffic`            |
| 9    | MoQ 영상을 송출하는 인코더 스레드                                      | Venv smoke test                                 |
| 10   | Mac의 moq-relay와 `tailscale cert`                                     | Restart 뒤 영상을 손으로 확인                   |
| 11   | UI와 Bun 서버                                                          | `make replay`에 대한 View poll과 명령           |

## 도구

- Python 3.13은 uv로 돈다. systemd는 venv의 `python -I`를 직접 실행한다.
- TypeScript는 bun으로 돈다.
- C NATS 클라이언트 두 개는 nats.c, protobuf-c, libpq 위에서 `make -C nats`로 빌드한다.

## 저장소 구조

```text
src/topst_nav/
  core/          순수 내비게이션 로직: gate, floor, plan, state
  io/            카메라, 보드, SSH 실행, http, video, nats
  replay/        가짜 카메라와 가짜 보드
boards/aig/      AI-G의 C worker
boards/d3g/      D3-G의 Python OpenCV worker
protocol/        공유 C wire 상수
proto/           protobuf 스키마
nats/            C publisher와 consumer
deploy/          systemd 유닛
recorder/        Bun 서버, session API, DB 스키마
ui/              뷰어 페이지
tests/           테스트 영역마다 폴더 하나
.claude/skills/  prove-nav-gate, verify-topst-nav
```

[← 문서 목록](README.md)
