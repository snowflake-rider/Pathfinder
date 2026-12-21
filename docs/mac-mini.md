# Mac mini

Mac mini는 Pi160의 내비게이션과 신호등 쪽(signal-node)이 보내는 정보를 받아 TimescaleDB에 기록하고, 뷰어 페이지를 제공한다.

- 내비게이션 판단은 Pi160이 혼자 내린다.
- Pi160의 어떤 일도 Mac을 기다리지 않는다.
- 기록은 내비게이션을 막지 않는다.

## 프로세스

| 프로세스                     | 역할                                                                                                                                                                                                |
| ---------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| NATS 서버 (JetStream)        | Mac의 Tailscale 주소, 포트 4222에서 Pi160과 signal-node의 메시지를 받는다. 레코더가 저장할 때까지 스트림 `CROSSWALK`에 보관한다.                                                                    |
| Bun 서버, `recorder/main.ts` | `127.0.0.1:8765`의 단일 프로세스. 뷰어 페이지를 제공하고, 세션 API를 실행하고, C 컨슈머를 띄운다. `GET /view`와 `POST /command`는 Pi160으로 넘기고, `GET /signal`과 `GET /recording`은 직접 답한다. |
| C 컨슈머, `nats/consumer/`   | Bun의 자식 프로세스. `CROSSWALK`를 읽어 TimescaleDB에 행을 쓰고, 신호등 판독과 heartbeat를 Bun에 넘긴다. 종료되면 Bun이 다시 띄운다.                                                                |
| TimescaleDB                  | `experiment` 스키마의 테이블: 기록, 그리드 판독, 신호등 판독.                                                                                                                                       |
| MoQ relay, `moq-relay`       | Pi160의 영상을 Tailscale로 페이지에 전달한다. `tailscale cert` 인증서를 쓰며, 매달 cron 작업이 인증서를 갱신하고 relay를 재시작한다. tailnet에서 HTTPS 인증서가 켜져 있어야 한다.                   |

NATS와 TimescaleDB의 로컬 포트와 로그인은 [`recorder/compose.yml`](../recorder/compose.yml)에 있다.

## 레코더

레코더는 Pi160과 signal-node가 발행한 내용을 TimescaleDB에 저장하고, Pi160의 판독을 기록(recording) 단위로 묶는다. 자세한 코드 안내는 [`recorder/README.md`](../recorder/README.md)에 있다.

| 내용      | 위치                  |
| --------- | --------------------- |
| 테이블    | `recorder/schema.sql` |
| bind 함수 | `recorder/bind.sql`   |
| 세션 API  | `recorder/session.ts` |
| 컨슈머    | `nats/consumer/`      |

- 저장과 Restart는 서로 끼어들지 않는다. 둘 다 `experiment.sessions`에 같은 잠금을 잡는다.
- 두 프로세스(Bun, 컨슈머) 모두 DB 역할 `recorder`로 로그인한다.

### 세션과 기록

- **세션**은 Pi160 worker 프로세스의 한 번의 실행이다. **기록**은 세션 하나를 저장한 것이다.
- worker는 프로세스가 시작될 때마다 새 `SessionId`를 만든다. 다른 곳은 만들지 않으며, 같은 ID는 두 번 쓰이지 않는다.
- Restart나 crash가 세션을 끝낸다. systemd가 worker를 다시 띄우고, 새 프로세스가 새 `SessionId`를 만든다.
- Pi160의 모든 메시지는 `SessionId`와 프레임 번호 `frame_seq`를 싣는다. 그리드 행마다 둘 다 저장되므로 행은 자기 프레임과 기록에 연결된다.
- crash는 레코더에 알려지지 않는다. 예전 세션에 행이 더 들어오지 않을 뿐이다.

### 세션 API

세션 API는 Mac에서만 실행되고 Pi160에서는 실행되지 않는다. 그래서 내비게이션은 Mac에 의존하지 않는다.

| 동작           | 규칙                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 바인딩         | 모든 `/view` 응답과 모든 `GridState`가 `experiment.bind`를 호출한다. 컨슈머는 메시지의 JetStream 저장 시각(Mac 시계)을 넘기고, `/view` 프록시는 시각 없이 호출하므로 지금 시각이 쓰인다. 이 시각이 새 세션의 `seen_at`이 된다. 이미 기록이 있는 세션은 열렸든 닫혔든 그 기록을 받는다. 새 세션이 열린 기록의 세션보다 먼저 보였거나, 기다리는 Restart 기록이 열린 시각보다 먼저 보였으면 backlog 세션이다. backlog 세션은 자기 `seen_at`에 시작하고 끝나는 닫힌 기록을 받는다. 그 세션의 행은 늦은 행 규칙대로 이 기록에 들어간다. 열린 기록이나 기다리는 기록은 그대로 둔다. 그 밖에는 Restart로 만든 기록이 세션 없이 기다리고 있으면 새 세션이 그 기록을 가져간다. 아니면 열린 기록을 닫고, 이름 없는 새 기록을 연다. |
| 늦은 행        | 바인딩 후 모든 그리드 행은 자기 `SessionId`의 기록에 들어간다. Restart 뒤에 도착한 행도 같다. Pi160 시계와 Mac 시계를 비교하지 않는다.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Restart        | 뷰어의 Restart는 이름(선택)을 담아 `POST /command`를 보낸다. Bun은 Pi160에 묻기 전에 이름을 검사하고, 어긋나면 `400 BAD_NAME`으로 답하며 Pi160은 재시작하지 않는다. 이름이 없으면 이름 없는 기록을 연다. Bun은 Pi160에 이름 없는 `Restart` 명령을 보내므로 이름은 Mac을 떠나지 않는다. Bun은 `experiment.sessions` 잠금을 잡고 경계 시각을 읽은 뒤, 잠금을 쥔 채 Pi160에 묻는다. 그래서 다시 뜬 세션의 bind는 새 기록이 열린 뒤에만 돌고, 그 세션의 메시지는 언제나 경계 시각 뒤에 보여 backlog로 분류되지 않는다. Pi160이 `Ok`로 답하면 그 시각에 열린 기록을 닫고 그 이름으로 새 기록을 연다. Pi160이 답하지 않으면 트랜잭션을 되돌리고, 응답은 `RESTARTING`이며 기록은 바뀌지 않는다.                                 |
| 이름 규칙      | `recorder/wire.ts`의 `checkName` 하나를 서버와 페이지가 같이 쓴다. 제어 문자(C0, DEL, C1)가 없어야 하고, 앞뒤 공백을 자른 뒤 1–60 UTF-16 코드 단위여야 한다.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| Origin         | Restart는 `Origin`이 이 Bun 프로세스의 포트에 있는 `127.0.0.1`, `localhost`, `[::1]` 중 하나일 때만 받는다. 그 밖에는 `403 BAD_ORIGIN`이다.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `/view` 프록시 | Pi160의 응답을 `recorder/wire.ts`의 `isViewState`로 검사한다. 페이지도 같은 함수를 쓴다. 모르는 숨김 사유나 잘못된 `rejects` 같은 유효하지 않은 뷰는 응답이 없을 때와 같이 `502`로 답한다. 유효한 뷰는 먼저 세션을 bind한 뒤 넘긴다. bind가 실패해도 뷰는 넘기고 로그를 남긴다.                                                                                                                                                                                                                                                                                                                                                                                                                                          |

Bun은 다음 두 경로에 직접 답한다. 응답 형식은 [뷰어 › HTTP 경로](viewer.md#http-경로)에 있다.

- `GET /recording`: 열린 기록.
- `GET /signal`: 노드별 최신 `SignalState`와 `Heartbeat`.

### 컨슈머

컨슈머는 nats.c, protobuf-c, libpq로 만든 C 프로그램이다.

- 메시지를 읽을 때 Mac 시계로 `received_at`을 찍고, 행에 그 시각을 저장한다.
- `GridState`의 행과 `experiment.bind` 호출은 한 문장에서 실행된다. bind에는 메시지의 JetStream 저장 시각(Mac 시계)을 넘긴다. 저장 시각 메타데이터가 없는 메시지는 거부하고 센다.
- 행이 저장된 뒤에만 메시지를 ack한다. 저장에 실패하면 SQLSTATE 클래스에 따라 처리한다.
  - 다시 해도 같은 오류가 나는 클래스는 그 메시지를 곧바로 버린다. 데이터(22), 제약(23), 함수·테이블·열이 없거나 권한이 없음(42), 스키마 없음(3F), 함수가 낸 오류(P0), 그리고 아래 목록에 없는 모든 클래스다.
  - 예를 들어 `recorder/bind.sql`이 적용되지 않으면 모든 `GridState`가 42883으로 버려지고, 신호등 판독은 계속 저장된다.
  - 연결(08), 트랜잭션 상태(25), 롤백(40, 교착·직렬화), 자원(53), 객체 상태(55, 잠금), 운영자 개입(57), 시스템(58), 내부(XX) 오류는 1초 뒤 다시 전달받는다.
  - 다시 전달받는 메시지도 60번째 전달에서 실패하면 버린다. 어떤 메시지도 끝없이 재전달되지 않으므로, ack 대기가 쌓여 다른 메시지까지 멈추는 일이 없다.
  - 이 상한은 컨슈머가 메시지의 전달 횟수로 센다. durable에는 MaxDeliver를 두지 않는다. 서버가 버리면 로그도 수도 남지 않고, 설정이 다른 기존 durable에는 바인드가 실패하기 때문이다.
  - 데이터베이스 연결이 끊기면 메시지를 돌려주고(nak) 종료 상태 75로 끝난다. Bun이 다시 띄운다.
- 디코드되지 않거나 버린 메시지는 로그를 남기고 센다. 0으로 채운 행이 되지 않는다.
- 모르거나 없는 값은 0이 아니라 NULL 또는 `'UNKNOWN'`으로 쓴다.
- 중복 메시지는 버린다. 그리드 행은 먼저 `experiment.event_ids`에 자기 `event_id`를 등록하고, 신호등 행은 행 키로 확인한다.
- `SignalState`와 `Heartbeat`는 컨슈머 stdout의 한 줄로 Bun에도 전달된다. Bun은 노드별 최신 값을 보관하고, 2초 동안 새 줄이 없으면 그 노드를 silent로 본다. 이 시간은 Mac 시계로 잰다.
- 컨슈머가 종료되거나, 띄우지 못하거나(바이너리 없음, spawn 오류), stdout 읽기가 실패하면 Bun은 로그를 남기고 같은 간격(1초) 뒤에 다시 띄운다. 읽기가 실패하면 먼저 그 자식을 멈춘다. 어느 경우에도 서버는 계속 돈다.
- 재시도 간격과 종료 상태는 `nats/consumer/topst-consumer.c`에 있다.

### 테이블

`recorder/schema.sql`이 `experiment` 스키마에 테이블을 만든다. 모르는 값은 0이 아니라 NULL이다.

| 테이블                  | 한 행의 단위                                                                                                 |
| ----------------------- | ------------------------------------------------------------------------------------------------------------ |
| `experiment.sessions`   | 기록: 이름(선택), Mac 시계 기준 시작·종료 시각, `SessionId`, 그 세션의 첫 메시지가 Mac에 닿은 시각 `seen_at` |
| `experiment.detections` | `GridState`: 사람, 장애물 수, 경로 상태, 그려진 경로 점                                                      |
| `experiment.traffic`    | `SignalState`: 색, 남은 초, 신뢰도                                                                           |
| `experiment.event_ids`  | 저장된 `GridState`. 중복을 버리는 데 쓴다                                                                    |

- 한 번에 열린 기록은 최대 하나다.
- 뷰 `experiment.timeline`은 기록별, 초별로 최신 그리드 판독과 최신 신호등 판독을 남긴다. 둘 다 `received_at`으로 묶으므로 Pi 시계를 Mac 시계와 비교하지 않는다.

### 신호등 행

- 모든 `SignalState`는 `experiment.traffic`의 한 행이 된다. 타이머를 읽지 못한 판독도 마찬가지다.
- 신호등 행은 어떤 세션에도 속하지 않는다.
- timeline은 `received_at`이 기록의 시작과 종료 사이에 있으면 그 기록에 신호등 행을 넣는다. signal-node 자체 시계는 쓰지 않는다.
- 이 매칭은 timeline을 그리는 데만 쓰이고, 어떤 판단에도 들어가지 않는다.
- 기본값: signal-node의 모든 판독을 `experiment.traffic`에 기록한다. signal-node가 유일한 신호등 출처다.

## NATS 경로

Pi160과 signal-node는 Tailscale로 Mac의 NATS 서버에 직접 발행한다. JetStream은 메시지를 스트림 `CROSSWALK` 하나에 보관하고, C 컨슈머가 TimescaleDB에 저장할 때까지 둔다. NATS 서버는 메시지를 읽지 않고 저장·전달만 한다.

```mermaid
flowchart LR
  subgraph Pi160
    W["worker<br/>io/nats"] -->|"GridState (1초마다, LIVE)"| P["C publisher<br/>nats/publisher/"]
  end
  S["signal-node<br/>(Pi 5)"]
  subgraph Mac["Mac mini"]
    N[("NATS JetStream<br/>CROSSWALK")]
    C["C consumer<br/>nats/consumer/"]
    B["Bun<br/>recorder/main.ts"]
    T[("TimescaleDB<br/>experiment.*")]
  end
  P -->|"crosswalk.bev.bev-01.state<br/>Nats-Msg-Id = event_id"| N
  S -->|"crosswalk.hh.{node_id}.state"| N
  S -.->|"hb.{node_id} (core NATS, 저장 안 함)"| N
  N --> C
  C -->|"행 저장 후 ack"| T
  C -->|"stdout 한 줄<br/>SignalState, Heartbeat"| B
```

| 내용               | 위치                                            |
| ------------------ | ----------------------------------------------- |
| 스트림과 로그인    | `recorder/compose.yml`                          |
| C 클라이언트 두 개 | `nats/` ([`nats/README.md`](../nats/README.md)) |
| 공용 상수          | `nats/include/topst_nats.h`                     |

### 스트림과 subject

| Subject                         | 메시지        | 보내는 쪽                                         | 보관        | 저장 위치                                          |
| ------------------------------- | ------------- | ------------------------------------------------- | ----------- | -------------------------------------------------- |
| `crosswalk.bev.<node_id>.state` | `GridState`   | Pi160, LIVE일 때 1초마다                          | `CROSSWALK` | `experiment.detections`                            |
| `crosswalk.hh.<node_id>.state`  | `SignalState` | signal-node, 추론한 프레임마다 (기본 최대 10 fps) | `CROSSWALK` | `experiment.traffic`                               |
| `hb.<node_id>`                  | `Heartbeat`   | signal-node, 1초마다                              | core NATS만 | 저장 안 함. Bun이 배지용으로 노드별 최신 값만 보관 |

- Pi160의 `node_id`는 `bev-01`이므로 subject는 `crosswalk.bev.bev-01.state`다.
- 모든 메시지는 protobuf다.
- Pi160은 `Nats-Msg-Id` 헤더에 메시지의 `event_id`를 넣는다. 그래서 JetStream이 중복을 버린다.
- signal-node는 헤더를 보내지 않으므로 JetStream이 그 판독의 중복을 거르지 않는다. 대신 컨슈머가 행 키로 중복 신호등 판독을 버린다.

### 로그인

- NATS는 Mac의 Tailscale 주소, 포트 4222에서 듣는다.
- Tailscale ACL은 Pi160과 signal-node의 Pi 5만 이 포트에 닿게 한다.
- Pi160, signal-node, 레코더는 각자 로그인이 있다.
  - 발행자는 자기 subject에만 발행할 수 있다.
  - 레코더는 스트림을 읽고 ack하는 것만 할 수 있다.
- 정확한 권한은 `recorder/compose.yml`에 있다.

### 발행자와 전송

- `io/nats`는 worker 안의 작업이며, 내비게이션은 이 작업을 기다리지 않는다. 1초마다 worker 메모리에서 최신 `ViewState`를 읽는다.
- LIVE일 때, 아직 보내지 않은 프레임에 대해서만 `GridState`를 만들어 C 발행자 `nats/publisher/`에 넘긴다.
  - 발행자는 worker의 자식 프로세스다. worker는 NATS 라이브러리를 링크하지 않는다.
- 발행자는 각 메시지를 JetStream에 보낸다. 크기가 정해진 큐를 두며, 큐가 차면 가장 오래된 메시지를 버린다.
- 발행자는 ack가 올 때까지 같은 메시지를 다시 보내고, 그동안 큐는 그대로 둔다.
  - 시간 초과, 연결 끊김, no responders는 모두 재시도한다. no responders는 NATS 서버가 다시 시작된 직후 JetStream이나 스트림이 아직 준비되지 않았을 때 오는 답이다.
  - JetStream이 메시지를 거부하면(subject가 다른 스트림에 속함, 메시지가 너무 큼) 다시 보내도 같으므로 종료 상태 69로 끝난다.
- worker가 멈추면 발행자는 큐에 남은 것을 보내고 종료한다.
- `captured_at_ms`는 `io/nats`가 `ViewState`를 읽은 순간의 Pi160 시계 시각이다.
  - 시계는 `io/nats`가 읽으므로 `core/`에는 시계 읽기가 없다.
  - 이 시각은 timeline용으로 저장될 뿐, 내비게이션 판단에 쓰이지 않는다.

### signal-node

- signal-node는 자기 Pi 5에서 그대로 실행되고, Pi 5의 wlan0으로 Mac에 닿는다.
- Mac은 signal-node를 시작하거나 멈추지 않는다.
- 시작 명령은 [신호등 쪽](traffic.md)에 있다.

## Protobuf

`CROSSWALK`의 모든 메시지는 protobuf다. 스키마는 [`proto/crosswalk.proto`](../proto/crosswalk.proto) 하나로 두 발행자를 모두 다룬다. 필드에서 컬럼으로의 매핑은 `nats/consumer/decode.c`에 있다. 자세한 안내는 [`proto/README.md`](../proto/README.md)에 있다.

### 메시지

| 메시지        | 보내는 쪽   | 내용                                                                                 |
| ------------- | ----------- | ------------------------------------------------------------------------------------ |
| `GridState`   | Pi160       | `event_id`, 세션, 프레임 번호, 캡처 시각, 사람, 장애물 수, 경로 상태, 그려진 경로 점 |
| `SignalState` | signal-node | 신호 색, 남은 초, 신뢰도, 프레임 번호, Pi 5의 캡처 시각                              |
| `Heartbeat`   | signal-node | 최근 2초 동안 캡처와 추론이 성공했는지, 프레임 속도                                  |

- `SignalState`와 `Heartbeat`는 [`signal-node/proto/crosswalk.proto`](../signal-node/proto/crosswalk.proto)에서 복사했다. 이름, 타입, 필드 번호가 같아 wire 바이트가 동일하며, 절대 바꾸지 않는다.
- `GridState`는 DB 테이블에서 컬럼마다 필드 하나씩으로 만들었다. 경로 점(`route_points`)은 기록일 뿐 이동 명령이 아니다.
- Pi160의 `io/nats`는 Python `protobuf` 패키지로 인코딩한다. C 발행자, C 컨슈머, signal-node는 protobuf-c를 쓴다. nanopb는 쓰지 않는다.

### event_id

- `event_id`는 `node_id`, `session_id`, `frame_seq`의 uuid5다: `uuid5(NAMESPACE_URL, "<node_id>:<session_id>:<frame_seq>")`.
- [`proto/event_id.py`](../proto/event_id.py)가 만든다.
- 레코더는 `Nats-Msg-Id` 헤더에서 읽기만 하고 다시 계산하지 않는다.

### 필드와 컬럼

저장된 메시지 하나는 행 하나가 된다.

- 모르거나 없는 값은 0이 아니라 NULL 또는 `'UNKNOWN'`으로 저장한다. 예: `PERSON_UNKNOWN`은 `person_detected`에 NULL로 저장된다.
- `remaining_s`가 -1이거나 신호가 `SIGNAL_UNKNOWN`인 판독은 남은 초를 NULL로 저장한다.
- `event_id`는 `Nats-Msg-Id` 헤더에서 읽으며, 유도하지 않는다.
- `received_at`은 protobuf 필드가 아니다. 컨슈머가 Mac 시계로 찍는다.
- `Heartbeat`는 저장하지 않는다.

### 스키마 규칙 (`GridState`)

- **모름은 0 값이다.** proto3에서 빠진 필드는 0 값으로 읽힌다.
  - 그래서 모든 enum의 0 값은 UNKNOWN이다.
  - 빠질 수 있는 숫자는 모두 presence를 가진다. `obstacle_count`는 필드 하나짜리 `oneof`를 쓴다. protoc-c 1.5.2가 proto3 `optional`을 받지 않기 때문이다.
- **메시지 타입마다 subject 하나.**
- **필드 번호는 재사용하지 않는다.** 지운 필드의 번호는 `reserved`로 표시한다.
- **모든 메시지에 식별자.** 모든 `GridState`는 `session_id`와 `frame_seq`를 싣고, `event_id`는 이 둘에서 나온다. 재시작한 worker는 새 세션을 시작하므로 프레임이 예전 것과 겹치지 않는다.

signal-node의 메시지는 자기 규칙을 따른다. 예: 읽을 수 없는 `remaining_s`는 -1이다.

---

[← 문서 목록](README.md)
