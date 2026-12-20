# Pi160 Core

Pi160은 모든 주행 판단을 내리고, 그 판단은 순수한 core의 `step()` 하나에서만 일어나요.

## Pi160이 하는 일

- systemd 유닛 `topst-nav.service` 하나가 내비게이션 워커를 돌려요.
- 워커는 순수한 core 위에서 돌고, 영상 인코더도 직접 돌려요.
- 두 보드 워커(AI-G, D3-G)와 C NATS publisher를 자식 프로세스로 띄워요.

| 항목      | 값                                                                                                                                                                                                      |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| OS        | Debian 13, 64-bit (`moq-ffi`의 Linux Arm wheel이 aarch64뿐이라 64-bit 필수)                                                                                                                             |
| Python    | 3.13, uv가 만든 venv, `python -I`로 실행                                                                                                                                                                |
| 패키지    | `requirements.txt`에 정확히 다섯 개: numpy, opencv-python-headless, protobuf, moq-rs, simplejpeg                                                                                                        |
| JPEG 검사 | `decode_strict`는 디코더를 돌리기 전에 JPEG 헤더(SOF)의 크기가 640x480인지 봐요. 아니면 디코드하지 않고 `TRUNCATED`로 reject해요. 그다음 simplejpeg가 엄격한 scan 검사를 하고, cv2가 픽셀을 디코드해요. |

## Core의 기본 규칙

- core는 순수해요. I/O도 없고 시계도 직접 읽지 않아요.
  - Pi160에서 돌아요. `grid`와 `floor`는 D3-G에서도 돌아요.
- 모든 내비게이션 상태는 `NavState`에 있어요. 바꿀 수 있는 건 `step()` 하나뿐이에요.
- "지금 길을 보여줘도 돼?"에 답하는 건 `route_visible()` 하나뿐이에요.
- `step(state, event, now_ns, budgets)`는 이벤트 하나를 받아 새 상태와 effect 목록을 돌려줘요.
  - 워커의 shell이 이벤트를 넣고 effect를 실행해요.
- 코드: [`src/topst_nav/core/`](../src/topst_nav/core/README.md) ([`state.py`](../src/topst_nav/core/state.py), [`gate.py`](../src/topst_nav/core/gate.py), [`budgets.py`](../src/topst_nav/core/budgets.py))

## 한 프레임이 지나가는 길

- 카메라(BEV-CAM) 프레임 하나가 두 보드에 동시에 가요.
  - AI-G는 보이는 사람을 답해요.
  - D3-G는 찾은 장애물 영역을 답해요.
  - 한 프레임에 대한 두 답이 한 쌍(pair)이에요.
- 깨끗한 쌍은 계획하고 길과 함께 그려요.
- 그 밖의 경우는 모두 hold예요: 사람, 빈 D3-G 목록, 잘못된 답, 보드 시간 초과.
  - hold된 프레임도 그려요. 길만 빼고요.

```mermaid
flowchart TD
    A[FrameCaptured<br/>LIVE이고 두 보드가 한가함] --> B[inflight가 되어 두 보드로 감]
    B --> C{BoardReplied / Tick}
    C -->|AI-G가 사람을 봄| H[hold: 길 없이 그림<br/>gate 카운트 0]
    C -->|board_reply_ms 지나도 답 없음| H
    C -->|Reject 또는 frame_regions 비어 있음| H
    C -->|깨끗한 쌍 완성| P[plan, draw<br/>gate 카운트 +1]
    P --> V{route_visible?<br/>깨끗한 쌍 3번 연속}
    V -->|예| R[길과 함께 그림]
    V -->|아니오| N[길 없이 그림]
    H --> E[inflight 비움]
    R --> E
    N --> E
```

## Gate

- gate는 연속된 깨끗한 쌍의 수와 마지막 쌍의 `captured_ns`를 세요.
- 길은 신선하고 사람이 없는 쌍이 3번 연속 와야 다시 보여요.
- 사람, 오래된 입력, 안 온 답, 잘못된 답은 모두 길을 숨기고 카운트를 0으로 돌려요.
- 두 쌍이 `frame_fresh_ms`보다 멀리 떨어져 있어도 카운트가 0이 돼요.
- 완전한 쌍만 세요.

### Gate 약속

[`prove-nav-gate`](../.claude/skills/prove-nav-gate/SKILL.md) 검사기가 실제 core에 대해 이 약속을 확인해요.

1. 사람도 오래된 입력도 없는 깨끗한 쌍이 3번 와야만 길을 그려요.
2. 그린 길은 언제나 이 세션의 가장 새 계획이에요.
3. inflight를 떠나는 프레임은 모두 그려요.
4. 새 프레임은 두 보드가 모두 한가할 때까지 기다려요.
5. Restart는 언제나 Ok로 답하고 새 프로세스를 시작해요.
6. 지금 capture 상태에 맞는 규칙이 없는 이벤트는 아무것도 바꾸지 않아요.
7. 감시견 신호는 LIVE에서 프레임을 그린 `step()`만 보내요.

## 타입

| 타입                     | 뜻                                                                                                             |
| ------------------------ | -------------------------------------------------------------------------------------------------------------- |
| `FrameKey(session, seq)` | 프레임의 정체. 보드 wire에는 `seq`만 실려요.                                                                   |
| `Frame`                  | key, `captured_ns`(Pi160 monotonic clock), JPEG, 디코드한 픽셀. inflight가 되는 프레임만 디코드해요.           |
| `AigReply`               | AI-G가 찾은 사람 박스들. 사람이 아닌 박스는 `Reject(WRONG_CLASS)`예요.                                         |
| `D3Reply`                | 영역 목록 두 개: `frame_regions`(프레임 검출기 목록), `reference_regions`(빈 바닥 기준과의 차이로만 찾은 목록) |
| `Reject(reason)`         | 잘못된 답. `/view`에서 개수를 세요. 조용히 버리지 않아요.                                                      |
| `Gate`                   | 깨끗한 쌍 카운트와 마지막 쌍의 `captured_ns`                                                                   |
| `NavState`               | `capture`, `session`, `inflight`, `aig_pending`, `d3_pending`, `shown`, `drawn`, `gate`, `rejects`             |

- `RejectReason`: `TRUNCATED`, `JOINED`, `CRC_MISMATCH`, `WRONG_SEQ`, `SCHEMA`, `EMPTY`, `NO_REFERENCE`, `WRONG_CLASS`.
- 답 파싱에서 double에 담기지 않을 만큼 큰 수는 `Reject(SCHEMA)`예요. 세는 hold가 되고, `step()` 밖으로 예외가 나가지 않아요.
- `aig_pending`, `d3_pending`은 각 보드가 아직 답해야 할 `seq`예요. `None`이면 그 보드는 한가해요.
- `shown`은 가장 새 계획, `drawn`은 가장 새로 그린 프레임이에요.
- `step()`이 부르는 순수 helper:
  - `observe()`: D3-G 영역을 모두 장애물로 바꿔요. 사람은 절대 장애물이 되지 않아요.
  - `plan()`: 길 하나 또는 길 없음을 돌려줘요.
  - `draw()`: 프레임을 그려요.
  - `to_points()`: 길을 grid 점으로 바꿔요.

## 이벤트와 effect

| 이벤트                         | `step()`이 하는 일                                                                                         |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| `FrameCaptured`                | LIVE이고 두 보드가 한가하면 그 프레임이 inflight가 되어 두 보드로 가요.                                    |
| `BoardReplied`                 | `seq`로 inflight 프레임과 맞춰요. 사람이 있으면 바로 hold해요. 두 답이 다 오면 계획하고 그리거나 hold해요. |
| `Tick` (`tick_ms`마다)         | 촬영 뒤 `board_reply_ms`가 지났으면 inflight 프레임을 시간 초과로 hold해요.                                |
| `CommandReceived(Restart)`     | 어느 상태에서든 `ReplyCommand(Ok)`, 그다음 `Exit(RESTART)`.                                                |
| `CaptureStarted`               | STARTING을 LIVE로 바꿔요.                                                                                  |
| `CaptureEnded`                 | 어느 상태에서든 `Exit(CAPTURE_ENDED)`만 내요. 다른 건 안 바뀌어요.                                         |
| 지금 상태에 규칙이 없는 이벤트 | 무시해요. 상태는 그대로이고 `PublishView`만 내요.                                                          |

| effect                           | 뜻                                  |
| -------------------------------- | ----------------------------------- |
| `SendToBoards`                   | inflight 프레임을 두 보드로 보내요. |
| `PublishFrame`                   | 그린 프레임을 인코더로 보내요.      |
| `PublishView`                    | 모든 `step()`이 내요.               |
| `ReplyCommand(Ok)`               | Restart에 대한 답이에요.            |
| `Exit(RESTART or CAPTURE_ENDED)` | 프로세스를 끝내요.                  |
| `Watchdog`                       | systemd 감시견 신호예요.            |

## 규칙

### 시간 예산 (Budgets)

| 값                      | 기본값 | 뜻                                                  |
| ----------------------- | ------ | --------------------------------------------------- |
| `frame_fresh_ms`        | 200    | 프레임이 신선한 시간                                |
| `board_reply_ms`        | 150    | 두 보드 답을 기다리는 한 마감, `captured_ns`부터 셈 |
| `plan_ms`               | 17     | 계획 시간 한도                                      |
| `frame_period_ms`       | 33     | BEV-CAM 30 fps                                      |
| `clean_pairs_to_resume` | 3      | 길을 다시 보이는 데 필요한 연속 깨끗한 쌍           |
| `tick_ms`               | 50     | `Tick` 주기. 마감은 다음 `Tick`에 판정돼요.         |

- `Budgets.validate()`는 시작할 때와 테스트에서 돌아요.
  - `frame_period_ms + board_reply_ms + plan_ms`가 `frame_fresh_ms`보다 크면 거부해요 (33 + 150 + 17 = 200).
  - `tick_ms`가 `board_reply_ms`보다 커도 거부해요.
- `plan_ms` 17은 잰 값이 아니라 정해 둔 한도예요.

### 사람이 보이면 바로 숨김 (Early person stop)

- AI-G 답에 사람이 있으면 그 `step()`에서 바로 hold해요. D3-G 답을 기다리지 않아요.
- 프레임은 길 없이, 사람 박스와 함께 그려요.
- 나중에 온 D3-G 답은 그 보드를 한가하게 할 뿐이에요.

### 한 번에 계획하고 그림 (Plan and draw in step())

- 깨끗하고 완전한 쌍은 그 쌍을 완성한 `step()` 안에서 계획하고 그려요.
- `shown`이 새 계획을 바로 받아요.
- 그 `step()`이 `PublishFrame`을 내고 `inflight`를 비워요. 기다리는 계획이나 그림은 없어요.

### 장애물 목록이 비면 막힘 (Empty list)

- 쌍이 완성되면 `step()`이 `d3.frame_regions`를 봐요.
- 비어 있으면 `Reject(EMPTY)`로 hold하고 계획하지 않아요.
- `reference_regions`는 이 막힘을 풀지 못해요. `frame_regions`가 비어 있지 않을 때만 장애물을 더해요.
- `EMPTY`는 `step()`만 정해요. D3-G가 보내는 값이 아니에요.

### 보낸 프레임은 꼭 그림 (Every frame drawn)

- 두 보드가 모두 한가할 때만 새 프레임이 inflight가 돼요. 프레임이 줄 서거나 서로 덮어쓰지 않아요.
- inflight 프레임은 쌍, 시간 초과, `Reject`, early person stop 중 어떻게 끝나든 꼭 그려요.
- `draw()`가 받는 것: 그 프레임의 D3-G 영역 전부, AI-G가 찾은 사람, 그리고 `route_visible()`일 때만 길.
- hold한 `step()`이 길 없이 그리고 `inflight`를 비워요.
- hold된 프레임을 아직 처리 중인 보드는 늦은 답이 올 때까지 바쁜 상태로 남아요.

### 명령 (Commands)

- 명령은 필드 없는 `Restart` 하나뿐이에요.
- `step()`은 어느 capture 상태에서든 바로 받아 `ReplyCommand(Ok)`, 그다음 `Exit(RESTART)`를 내요. 거절하지 않아요.
- 탭은 다음 `/view` 폴링에서 새 상태를 봐요.

### 재시작 (Restart)

- 워커 프로세스가 끝나면(`Restart`, `CaptureEnded`, crash) 그 세션도 끝나요.
- `Exit`가 나오면 shell은 이벤트를 더 넣지 않고, 남은 일을 비우고 끝나요.
  - 종료 상태: `RESTART`는 0, `CAPTURE_ENDED`는 1.
- 보드 SSH 세션이 스스로 끝나는 건 `Exit` 사유가 아니라 crash예요.
- systemd는 어떤 종료든 워커와 보드를 다시 켜요.
- 새 프로세스는 깨끗하게 시작해요: 새 세션, capture STARTING, inflight도 drawn도 없음, 두 보드 한가함, gate 카운트 0.

### 세션 (Session)

- shell이 프로세스를 시작할 때마다 새 `SessionId`를 만들어요. 다른 곳에서는 만들지 않아요.
- `seq`는 프로세스마다 0부터 시작해서 `(session, seq)`가 겹치지 않아요.
- 옛 프로세스에 보낸 답은 새 프로세스에 오지 않아요. 보드 연결이 끊기고 보드도 워커와 함께 다시 켜지니까요.

### 촬영 상태 (Capture transitions)

```text
STARTING --CaptureStarted--> LIVE
STARTING, LIVE --CommandReceived(Restart)--> Exit(RESTART)
STARTING, LIVE --CaptureEnded--> Exit(CAPTURE_ENDED)
```

- shell이 프로세스 시작 때 촬영을 열어서 `capture`는 STARTING에서 시작해요. 명령으로 열고 닫지 않아요.
- shell은 첫 JPEG와 두 보드 연결이 모두 들어온 뒤에만 `CaptureStarted`를 넣어요.
- `CaptureEnded`는 어느 상태에서든 소프트웨어 고장이에요.
- `FrameCaptured`, `BoardReplied`, `Tick`은 LIVE에서만 규칙이 있어요. `Restart`는 모든 상태에 있어요.

### 감시견 (Watchdog)

- LIVE에서 프레임을 그린 `step()`만 `Watchdog`을 내요. 계획했든 hold했든 상관없어요.
- 아무것도 그리지 않은 `Tick`은 세지 않아요. STARTING에서는 아무것도 세지 않아요.
  - 그래서 촬영이 열리다 멈추면 신호가 끊기고, systemd가 `WatchdogSec`(10초) 뒤에 유닛을 다시 켜요. 설정: [`deploy/topst-nav.service`](../deploy/topst-nav.service).
- inflight 프레임은 모두 그려지므로, LIVE에서 신호가 끊기는 건 루프가 멈췄거나 보드가 끝내 답하지 않을 때뿐이에요.
- shell이 `NOTIFY_SOCKET`에 써요.

### 늦게 온 결과 (Stale results)

- 보드 답은 `seq`로 `inflight`(가장 최근에 보낸 프레임)와 맞춰요.
- 다른 `seq`의 답은 그 보드의 pending 칸만 비워요(맞을 때만). `Reject`가 아니고 gate 카운트도 그대로예요.
  - 시간 초과된 프레임의 늦은 답, inflight가 없을 때 온 답, hold된 프레임의 늦은 답이 여기에 해당해요.
- 예외: inflight보다 큰 `seq`는 보낸 적이 없으니 `Reject(WRONG_SEQ)`예요.
- `seq`를 읽을 수 없는 답은 그 보드에 걸린 `seq`를 받아서 `step()`이 reject해요.

### 답 시간 초과 (Board timeout)

- 시간 초과는 reducer가 `Tick`에서 정해요. 프레임의 `captured_ns`와 `board_reply_ms`를 써요.
- 마감 하나가 두 보드를 함께 덮어요. `io/boards`는 시간 초과 이벤트를 내지 않아요.
- 시간 초과 `Tick` 전에 온 답은 늦었어도 쌍을 채워요.
- 마감 뒤 첫 `Tick`에 답이 하나라도 없으면 hold해요.
  - 이유는 `missing_reply`예요 (`RejectReason`이 아니에요). gate 카운트는 0이 돼요.

### 길 좌표 (Route points)

- 그리는 `step()`마다 `drawn`을 정해요.
- `route_points`는 그린 길의 grid 점이에요. hold된 프레임이나 길 없이 그린 프레임은 `()`예요.
- `view()`는 `shown`이 아니라 `drawn`을 보고해요.
- grid는 cell 단위 직교 좌표예요. START = (0, 0), GOAL = (8, 10).
- 이 점들은 Mac에 남기는 기록일 뿐, 로버가 따라갈 경로가 아니에요.
  - 필드 이름은 절대 `path`가 아니에요.
  - `path: []`와 `motion_clearance: null`은 그대로예요.
- hold에 필요한 view 정보(사람, 장애물 수, 숨긴 이유)는 `core/state.py`의 `Drawn` 비공개 subclass에 실려요.

---

[문서 목차로 돌아가기](README.md)
