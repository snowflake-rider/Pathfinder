# 개요

Pathfinder는 BEV-CAM 영상에서 바닥 장애물과 사람을 찾아 START에서 GOAL까지의 경로를 계획하고, 그 경로를 영상에 그려 보여 주는 내비게이션 시스템이다.

[← 문서 목록](README.md)

## 무엇인가

- Pi160이 BEV-CAM의 프레임마다 두 보드에 물어보고, 두 답을 합쳐 경로를 계획한 뒤 영상에 그린다.
- 보드는 감지만 한다. 내비게이션 판단은 Pi160만 한다.
- Mac mini는 영상을 보여 주고, Restart를 보내고, 모든 기록을 저장한다.
- 목표: 과거에 있었던 종류의 버그가 구조상 생길 수 없게 만들거나, 테스트로 잡는다.

| 장비 | 언어 |
| --- | --- |
| Pi160 | Python |
| AI-G | C (YOLOv8s) |
| D3-G | Python (OpenCV) |

## 범위

- 포함: Pi160, AI-G, D3-G의 내비게이션 (바닥 감지, 플래너, 그리기, HTTP 뷰어, 오프라인 재생)
- 포함: MoQ 영상 경로와 Mac 레코더
- 포함: 신호등 정보의 Mac 쪽 처리
- 나중에: Beszel 모니터링
- 제외: 로버 주행. 이 시스템은 로버를 움직이지 않는다.
- signal-node는 별도로 실행되며, 이 저장소는 그 코드를 바꾸지 않는다.

## 장비와 역할

장비마다 맡은 일이 하나씩 있다.

| 장비 | 하는 일 | 실행되는 것 |
| --- | --- | --- |
| Pi160 (노변 장치) | BEV-CAM을 읽고, 프레임마다 두 보드에 묻고, 경로를 계획해 영상에 그리고, `/view`와 `/command`를 제공한다 | systemd 아래의 내비게이션 worker. H.264 인코더와 MoQ publisher가 그 안에 있고, C NATS publisher가 자식 프로세스로 돈다 |
| TOPST AI-G (사람 감지) | YOLOv8s로 사람을 찾아 사람 박스만 보고한다 | C YOLOv8s worker |
| TOPST D3-G (바닥 장애물 감지) | 밝기로 바닥 장애물을 찾는다. 프레임 자체와 빈 바닥 기준(reference) 대비 두 가지로 찾는다. 장애물의 유일한 출처다 | Python OpenCV worker |
| signal-node (Pi 5 + 전용 AI-G) | USB 웹캠으로 신호등 색과 남은 초를 읽어 Mac에 보낸다. 브라우저 배지용이다 | 자체 C 노드와 YOLO 서버 |
| Mac mini (기지국) | 뷰어 페이지를 제공하고, 상태 조회와 명령을 Pi160으로 프록시하고, 영상을 중계하고, 모든 기록을 저장한다 | Bun 레코더(C consumer가 자식 프로세스), `moq-relay`, NATS JetStream, TimescaleDB |
| Mac의 브라우저 (운영 콘솔) | 영상, 상태, 신호등 배지를 보여 주고 Restart를 보낸다. Pi160에는 Mac을 거쳐서만 닿는다 | Mac이 제공하는 뷰어 페이지 |

내비게이션 경로는 기록 경로를 기다리지 않는다.

## 항상 지키는 규칙

- **입력.** BEV-CAM만 쓴다. 로버의 전방 카메라는 켜지도, 스트리밍하지도, 쓰지도 않는다.
- **경로.** 왼쪽 아래 START 셀에서 오른쪽 위 GOAL 셀까지 계획한다. 로버는 격자 밖에 있다.
- **격자.** 테이프 모서리 좌표는 고정된 보정 상수다.
- **장애물.** 매 탐색은 같은 JPEG에서 나온 D3-G 영역을 전부 쓴다.
  - AI-G는 사람만 보고하며 장애물을 추가하지 않는다.
  - D3-G 목록이 비어 있으면 탐색을 막는다.
  - 이전 배치(layout)로 대신하지 않는다.
- **바닥 기준.** 빈 바닥 기준은 보정 값이지 배치가 아니다. 장애물을 추가하거나 프레임을 거부할 수는 있지만, 어떤 곳도 비어 있다고 표시하지 않는다.
- **경로 숨김.** 사람, 오래된 입력, 빠졌거나 잘못된 답이 오면 경로를 즉시 숨긴다.
  - 사람 없는 새 쌍이 연속 3번 오면 다시 보인다.
  - 사람과 경로는 한 화면에 함께 나오지 않는다.
- **고정 없음.** 경로가 보이는 동안에는 항상 가장 최근에 끝난 계획을 따른다. Lock이나 Replan은 없고, 뷰어의 명령은 Restart 하나뿐이다. 로버가 START에 들어오면 장애물이 되므로 경로가 사라진다.
- **주행 없음.** 로버 주행을 명령하지 않는다. `path: []`, `motion_clearance: null`. Restart는 worker만 다시 시작한다.
- **신호등.** 신호등 값은 내비게이션 판단에 전혀 영향을 주지 않는다.
- **상태.** 모든 내비게이션 상태는 `NavState`에 있고, 한 번에 이벤트 하나를 처리하는 `step()`으로만 바뀐다. `core/`는 순수하다: I/O도, 시계 읽기도 없다.

정확한 값(예: `clean_pairs_to_resume = 3`)은 [`src/topst_nav/core/budgets.py`](../src/topst_nav/core/budgets.py)에 있다.

## 주요 결정

| 주제 | 결정 |
| --- | --- |
| 런타임 | 상태 전체를 리듀서 하나가 가진다. 락을 쓰는 서비스 여러 개로 나누지 않는다 |
| HTTP | 표준 라이브러리의 스레드 서버를 asyncio 루프에 연결해 쓴다. aiohttp는 쓰지 않는다 |
| 서비스 | systemd 유닛 하나(`topst-nav.service`)가 worker를 실행하고 다시 시작한다 |
| 식별자 | worker 프로세스마다 `SessionId` 하나를 worker의 셸이 만든다. 프레임은 `FrameKey = (session, seq)`. Restart나 크래시는 세션을 끝내고, 아무것도 세션을 이어 붙이지 않는다 |
| 바닥 감지 | 프레임만 보는 감지기에, 장애물을 추가만 할 수 있는 빈 바닥 기준을 더한다 |
| 영상 | Pi160이 오버레이와 프레임의 `seq`를 각 프레임에 그려 넣고, H.264를 MoQ로 Mac의 relay에 보낸다. MoQ 트랙은 영상 하나뿐이고, 브라우저는 그 위에 아무것도 그리지 않는다 |
| 페이지 호스트 | Mac이 뷰어 페이지를 제공하고 `/view`와 `/command`를 Pi160으로 프록시한다. 브라우저는 자기 origin만 부른다 |
| 레코더 전송 형식 | 이 저장소의 `.proto` 하나에서 나온 Protobuf. `.proto`는 DB 테이블에서 유도한다. nanopb는 쓰지 않는다 |
| 신호등 쪽 | 스키마, subject, stream만 공유하는 별도 시스템이다. Mac이 signal-node의 메시지에 맞춘다. 이 저장소는 신호등 장비에서 도는 코드를 쓰지 않는다 |
| 오류 처리 | 멈춘 worker는 systemd watchdog이 잡는다 |
| 도구 | Python은 uv, TypeScript는 bun으로 실행한다. NATS 클라이언트는 둘 다 nats.c 기반 C다 |

## 바꿀 수 있는 기본값

1. **Beszel**은 Pi160만 감시한다. 허브는 Mac에 있고, 알림은 대시보드에만 뜬다. 앞으로 할 일이다.

## 주제별 위치

| 주제 | 문서 | 코드 |
| --- | --- | --- |
| 모든 흐름, 누가 무엇을 가지는가 | [architecture.md](architecture.md) | |
| core 타입, `step()`, 리듀서 규칙, 예산 | [pi160-core.md](pi160-core.md) | [`src/topst_nav/core/`](../src/topst_nav/core/README.md) |
| `io/` 모듈, HTTP, 그리기, 영상 인코더 | [pi160-worker.md](pi160-worker.md) | [`src/topst_nav/io/`](../src/topst_nav/io/README.md) |
| systemd 유닛, watchdog, 재시작, Beszel | [pi160-service.md](pi160-service.md) | [`deploy/topst-nav.service`](../deploy/topst-nav.service) |
| 보드 전송 형식, reject 코드, 보드 실행, 바닥 알고리즘 | [boards.md](boards.md) | [`protocol/topst_protocol.h`](../protocol/topst_protocol.h), [`src/topst_nav/io/launch.py`](../src/topst_nav/io/launch.py), [`boards/`](../boards/README.md) |
| 뷰어 페이지, HTTP 경로, `ViewState`, 명령 | [viewer.md](viewer.md) | [`ui/`](../ui/README.md), `src/topst_nav/io/http.py` |
| 테스트, 빌드 순서, 도구, 저장소 구조 | [verification.md](verification.md) | [`Makefile`](../Makefile), `tests/` |
| Mac이 실행하는 것, DB 테이블, 세션 API, consumer, NATS, proto | [mac-mini.md](mac-mini.md) | [`recorder/`](../recorder/README.md), [`nats/`](../nats/README.md), [`proto/crosswalk.proto`](../proto/crosswalk.proto) |
| signal-node | [traffic.md](traffic.md) | |
