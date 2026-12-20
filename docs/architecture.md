# 전체 구조와 흐름

프레임 한 장이 카메라에서 화면까지 가는 길, 시작과 Restart, 기록, 보정을 단계별로 설명하고 각 상태를 누가 가지는지 정리한다.

[← 문서 목록](README.md)

## 역할 분담

- Pi160이 모든 내비게이션 판단을 한다.
- 보드(AI-G, D3-G)는 감지만 한다.
- Mac은 영상을 보여 주고, 운영자의 명령을 전달하고, 기록한다.
- 브라우저는 내비게이션 상태를 갖지 않는다. `ViewState`를 보여 주고 명령을 보낼 뿐이다.

## 시스템 흐름

```mermaid
flowchart LR
    CAM["BEV-CAM"] -- "Ethernet" --> W
    subgraph PI["Pi160"]
        W["worker<br/>step() / NavState"]
        ENC["H.264 encoder<br/>MoQ publisher"]
        PUB["C NATS publisher"]
        W --> ENC
        W -. "GridState" .-> PUB
    end
    W -- "JPEG" --> AIG["AI-G<br/>사람 박스"]
    W -- "JPEG" --> D3G["D3-G<br/>바닥 영역"]
    AIG -- "reply" --> W
    D3G -- "reply" --> W
    subgraph MAC["Mac mini"]
        RELAY["moq-relay"]
        BUN["Bun 서버<br/>뷰어 페이지 · 프록시"]
        JS["NATS JetStream<br/>CROSSWALK"]
        CON["C consumer"]
        DB[("TimescaleDB")]
        JS -.-> CON -.-> DB
    end
    ENC -- "MoQ 영상" --> RELAY
    PUB -. "Tailscale" .-> JS
    SIG["signal-node"] -. "SignalState" .-> JS
    BR["브라우저"] -- "GET /view · POST /command" --> BUN
    BUN -- "Tailscale 프록시" --> W
    RELAY -- "moq-watch" --> BR
```

실선은 내비게이션 경로(카메라 → Pi160 → 보드 → 영상, 그리고 뷰어의 상태 조회와 명령)이고, 점선은 기록 경로다. 내비게이션은 기록 경로를 기다리지 않는다.

## 상태 소유권

| 상태 | 유일한 작성자 | 읽는 쪽 |
| --- | --- | --- |
| `NavState`: 모든 내비게이션 상태 | worker 안의 `step()` | `ViewState`를 만드는 `view()` |
| `SessionId`: worker 프로세스마다 하나, 세션 하나가 기록 하나 | 프로세스가 시작할 때 worker의 셸. 아무것도 이어 붙이지 않는다 | 모두. `FrameKey = (session, seq)` 안에 들어 있다 |
| 테이프 모서리, 바닥 기준 | 보정, 손으로 | D3-G, 그리고 계획하고 격자를 그릴 때의 Pi160 |
| 기록 세션 | `experiment.bind`와 세션 API의 Restart | consumer |
| DB 행 | 레코더의 consumer | 사람 |
| 신호등 값 | 별도로 실행되는 signal-node | 레코더 |

정확한 시간 값은 [`src/topst_nav/core/budgets.py`](../src/topst_nav/core/budgets.py)에 있다.

## 프레임 한 장: 카메라에서 화면까지

1. **캡처.** BEV-CAM이 Ethernet으로 Pi160에 들어온다. `io/capture`가 캡처 시각과 함께 `FrameCaptured`를 낸다.
2. **보내기.** 프레임이 inflight가 되면 `step()`이 그것을 한 번 디코드해 `(session, seq)` 키를 가진 불변 `Frame`으로 만들고, JPEG를 AI-G와 D3-G에 보낸다.
3. **답.** AI-G는 사람 박스를, D3-G는 영역 목록 두 개를 돌려준다.
   - 각 답은 결과 또는 `Reject`가 된다.
   - `board_reply_ms`(150 ms) 안에 답하지 않은 보드는 다음 Tick에서 시간 초과가 된다.
   - 이미 inflight가 아닌 프레임에 대한 답은 버린다.
4. **계획.** 두 답이 모두 오면 `step()`이 `plan()`을 부른다.
   - 그 JPEG에서 나온 D3-G 영역을 전부 넘기고, AI-G에서는 아무것도 넘기지 않는다.
   - `frame_regions`가 비어 있으면 `Reject(EMPTY)`가 되고 계획하지 않는다.
5. **그리기.** 같은 `step()` 안에서 그 계획이 표시할 계획이 되고, `draw()`가 프레임을 그린다. 시간 초과나 `Reject`로 끝난 프레임도 경로 없이 그려진다.
6. **영상 내보내기.** 그린 프레임은 인코더의 한 칸짜리 슬롯으로 가고 `inflight`가 비워진다. 인코더 스레드가 가장 새 프레임을 H.264로 인코딩해 MoQ로 Mac의 relay에 보낸다.
7. **상태 내보내기.** `view()`가 `ViewState`를 만들고, 셸이 가장 새것을 `GET /view`로 제공한다.

리듀서 코드: [`src/topst_nav/core/state.py`](../src/topst_nav/core/state.py).

## 시작과 Restart

캡처 상태는 STARTING과 LIVE 두 가지이고, 어디서 나가든 새 세션으로 다시 시작한다.

시작:

1. systemd가 worker를 `topst-nav.service`로 띄운다. 셸이 새 `SessionId`를 만들고, 첫 `step()` 전에 `init(session)`을 부른다.
2. worker가 보드 포트를 연다.
   - 자식 프로세스를 띄운다: SSH로 AI-G와 D3-G worker, 그리고 C NATS publisher.
   - D3-G는 코드와 바닥 기준을 zipapp 하나로 받는다.
   - 포트가 열리면 `READY=1`을 보낸다.
   - 그다음 FFmpeg로 BEV-CAM을 연다.
3. 두 보드는 8초 안에 접속해 와야 한다. 아니면 worker가 종료하고 systemd가 다시 띄운다([`src/topst_nav/io/launch.py`](../src/topst_nav/io/launch.py)).
4. 셸은 첫 JPEG가 오고 두 보드가 모두 접속한 뒤에야 `CaptureStarted`를 넣는다. 그래서 보드에 너무 이른 프레임이 가지 않는다. 캡처는 STARTING에서 LIVE로 바뀐다.
5. gate는 닫힌 상태로 시작한다. 그래서 경로는 사람 없는 새 쌍이 연속 3번 온 뒤에 처음 보인다.
6. 브라우저가 뷰어를 연다. 첫 `GET /view`에 캡처 상태가 나온다. Restart는 모든 상태에서 허용된다.

Restart:

1. 탭이 `POST /command`로 `Restart`를 보낸다. 기록 이름 `name`은 선택이다.
   - 요청은 Mac의 Bun 서버를 거치고, 서버가 이름을 보관한다.
   - `step()`은 어떤 캡처 상태에서든 `Ok`로 답한 뒤 `Exit`을 낸다.
2. 셸이 답을 보내고 종료한다. systemd가 worker를 다시 띄우고, 새 `SessionId`와 새로 띄운 보드로 시작 과정이 다시 돈다.
3. `CaptureEnded`, 크래시, watchdog이 잡은 멈춤도 같은 재시작을 거친다. 어느 경우든 세션은 끝나고, 기록을 이어 붙이지 않는다.
4. 모든 탭은 다음 `/view` 폴링에서 새 세션을 본다. 그래서 어느 탭이든, 새로고침한 뒤에도 Restart할 수 있다.

## 경로와 사람

- Pi160은 `route_visible()`이 참인 동안에만 가장 최근에 끝난 계획을 그린다.
- 사람이 보이면 `route_visible()`이 즉시 거짓이 된다.
  - 화면은 보류된 프레임이 그려질 때까지 이전 프레임을 유지한다.
  - 보류된 프레임에는 사람 박스가 있고 경로는 없다.
  - 그래서 사람과 경로가 한 화면에 함께 나오지 않는다.
- START 위의 로버는 다른 장애물과 같다. 로버가 START에 들어오면 경로가 사라진다. 경로는 출발 전에 보기 위한 것이다.

## 기록과 Mac

세션 기록:

1. worker 프로세스 하나가 세션 하나다. 뷰어의 Restart가 새 세션을 시작한다. 세션 API는 그것을 `GET /view`가 알려 주는 `SessionId`에 묶는다.
2. LIVE 동안 1초에 한 번, worker의 NATS 작업이 가장 새 `ViewState`를 읽는다. `seq`가 새것이면 `GridState` protobuf를 C publisher에 넘기고, publisher가 Tailscale로 Mac의 NATS stream `CROSSWALK`에 보낸다.
3. consumer가 그것을 디코드해 `session_id`로 세션에 묶인 행을 쓴다. 저장한 뒤에만 ack한다.
4. Restart 뒤 탭은 레코더에 아무것도 보내지 않는다. SQL 함수 `experiment.bind`가 새 세션이 처음 나타날 때 기록에 묶는다. Restart의 `Ok`가 연 기록이거나, 크래시 뒤라면 새 기록이다. 어느 쪽이든 이전 기록은 닫힌다.

Mac의 다른 일:

- **뷰어.** Mac의 Bun 서버가 `ui/` 페이지를 제공한다. 페이지는 `GET /view`와 `POST /command`를 자기 origin에만 보내고, Bun 서버가 Tailscale로 Pi160에 프록시한다. 영상은 Mac의 MoQ relay에서 `<moq-watch>`로 재생한다.
- **view 폴링.** 탭은 `view_poll_ms`(250 ms, [`ui/app.ts`](../ui/app.ts))마다 `GET /view`를 한 번 보낸다. Pi160은 가장 새 `ViewState`로 바로 답한다.
- **신호등.** signal-node가 신호등 색과 남은 초를 읽어 `crosswalk.hh.<node_id>.state`에 `SignalState` protobuf로 보낸다.
  - `CROSSWALK`가 그것을 받고, 레코더가 `experiment.traffic`에 쓴다.
  - 신호등 행은 Mac 시계의 `received_at`으로 세션에 묶는다. `captured_at`은 쓰지 않는다.
  - 브라우저는 영상 옆 배지로 보여 준다.
  - 내비게이션은 이 값을 읽지 않는다.

## 보정

1. worker를 멈추고 격자를 비운 상태에서 운영자가 Pi160에서 손으로 한 번 `python -m topst_nav calibrate`를 실행한다. BEV-CAM을 읽어 기준 파일 R을 Pi160에 저장한다.
2. 시작할 때마다 R이 zipapp에 담겨 D3-G로 간다. 그래서 보정 뒤 `systemctl start topst-nav`를 하면 새 R이 간다.
3. D3-G는 같은 JPEG에서 영역 목록 두 개로 답한다.
   - `frame_regions`: 프레임 감지기에서 나온 것
   - `reference_regions`: R과의 차이에서 나온 것
   - 빈 목록 차단을 풀 수 있는 것은 `frame_regions`뿐이다.
4. 기준이 로드되지 않았으면 D3-G의 모든 답이 `Reject(NO_REFERENCE)`다.

## 처리하는 소프트웨어 오류

- `Reject`는 소프트웨어 오류를 뜻한다.
- 보드 답 타이머 `board_reply_ms`(150 ms)가 늦은 답을 시간 초과로 처리한다.
- 답 검사에서 잘못된 `seq`, 잘못된 스키마, CRC 불일치를 걸러 낸다.
- worker가 크래시하거나 멈추면 systemd가 다시 시작한다.
