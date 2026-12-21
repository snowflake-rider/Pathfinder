# 신호등 쪽

신호등 쪽은 보행자 신호의 색과 남은 초를 읽어 브라우저에 배지로 보여 줄 뿐이며, 어떤 판독도 내비게이션 결정에 영향을 주지 않는다.

## 독립 규칙

어떤 신호등 판독도 내비게이션 결정에 영향을 주지 않는다.

- worker는 신호등 쪽에서 아무것도 import하지 않고, 아무것도 구독하지 않는다.
- 판독은 프레임의 수명, gate, 경로 표시 여부를 바꾸지 않는다.
- Pi160이 경로를 영상 그림에 그린다. 배지는 영상 옆에 있고, 영상 위에 겹치지 않으며, 경로 모양을 바꾸지 않는다.
- 어떤 신호등도 움직임을 명령하지 않는다.
- 어떤 결정도 기기 사이의 시계를 비교하지 않는다.

내비게이션과 공유하는 것은 세 가지뿐이다.

- protobuf 스키마 하나 (`proto/crosswalk.proto`)
- NATS subject 이름
- JetStream stream `CROSSWALK`

## signal-node

신호 정보의 유일한 출처는 [`signal-node/`](../signal-node/README.md)다. Team Athena의 [Project-Athena-SignalNode](https://github.com/Ljunh23/Project-Athena-SignalNode)에서 그대로 옮겨 온 코드다. Pi 5 노드(C, `pi/`)와 그 AI-G의 추론 서버(C++, `aig/`)가 들어 있다. `make verify`는 signal-node를 빌드하지 않는다. 내비게이션 코드는 이 폴더에서 아무것도 import하지 않는다.

```text
USB webcam ─▶ Pi 5 node (C: capture, 7-segment digit reading, stabilizer, publisher)
                 │  ▲
   TCP :9000     ▼  │  detections
              its own AI-G, 192.168.0.100 (YOLO server), direct Ethernet cable

Pi 5 node ─▶ wlan0, Tailscale ─▶ Mac NATS server
               crosswalk.hh.<node_id>.state   SignalState
               hb.<node_id>                   Heartbeat
```

| 메시지 | Subject | 주기 |
| --- | --- | --- |
| `SignalState` | `crosswalk.hh.<node_id>.state` | 추론한 프레임마다 하나 |
| `Heartbeat` | `hb.<node_id>` | 1초마다 하나, JetStream에 저장하지 않음 |

- `SignalState`에는 session이나 run ID가 없다.
- signal-node는 자체 Pi 5와 AI-G에서 따로 시작한다.
  ```bash
  ./build/hh_node --aig 192.168.0.100:9000 --nats nats://<user>:<pass>@<Mac Tailscale name>:4222 --node-id hh-01
  ```
- 자체 publish 전용 NATS 로그인을 쓴다.
- 그 데이터는 Pi160을 거치지 않는다.

필드는 [mac-mini.md](mac-mini.md)의 Protobuf 부분에 있다.

## Mac이 맞춘다

Mac이 signal-node의 메시지에 맞추고, 그 반대는 없다.

- 저장소의 proto(`proto/crosswalk.proto`)는 [`signal-node/proto/crosswalk.proto`](../signal-node/proto/crosswalk.proto)의 `SignalState`와 `Heartbeat`를 바이트 단위로 그대로 옮긴다.
- `SignalState` 하나가 `experiment.traffic`의 행 하나가 된다. 읽을 수 없는 타이머나 모르는 신호는 0이 아니라 NULL로 저장한다.
- Heartbeat는 저장하지 않는다. Bun이 node마다 가장 최근 것만 갖고 있으며, 배지에만 쓴다.

## 브라우저 배지

- 가장 최근 `SignalState`의 색과 남은 초를 보여 준다. `GET /signal`에서 읽는다 ([viewer.md](viewer.md)).
- 그 node에서 2초 동안 새 판독이 없으면 회색("no signal")이 된다.
- 그 node의 heartbeat가 offline이라고 하는 동안에도 회색이 된다.
- 나이는 Mac의 시계로만 잰다.
- 배지는 사용자가 바꿀 수 있는 기본값이다.

## 가짜 신호등

이름이 `MOCK · `로 시작하는 녹화에서는 배지가 `GET /signal`을 무시한다.

- 녹화 시작 시각부터 고정된 10초 주기를 센다. 시작 시각은 `GET /recording`에서 읽는다.
- 같은 배지로 영상 옆에 보인다.

## 검증

- `uv run pytest tests/traffic`: 신호등 프로세스 없이 내비게이션이 돌고, 어떤 판독 순서도 `step()` trace를 바꾸지 않는다. worker가 신호등 모듈이나 메시지를 import하거나 구독하지 않는지도 본다.
- 신호 행의 NULL 규칙은 레코더 테스트(`tests/recorder`)가 본다.
- `cmake -S signal-node/pi -B signal-node/pi/build -DBUILD_NODE=OFF && cmake --build signal-node/pi/build && signal-node/pi/build/hh_tests`: 하드웨어 없이 signal-node의 7-segment 판독과 안정화를 본다.

자세한 내용은 [verification.md](verification.md).

[← 문서 목록](README.md)
