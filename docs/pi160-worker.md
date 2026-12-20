# Pi160 Worker

Pi160에서 도는 Python 프로세스 하나로, 캡처·보드 교환·계획·렌더링·인코더·HTTP를 모두 맡습니다.

- 리듀서 규칙(`step()`, `NavState`)은 Pi160 Core 문서에 있습니다.
- systemd 설정은 [pi160-service.md](pi160-service.md)에 있습니다.
- 실제 코드는 [`src/topst_nav/io/`](../src/topst_nav/io/)입니다.

## 구조

- systemd가 Pi160의 Python 3.13 venv에서 워커를 실행합니다.
- 워커는 NATS 퍼블리셔([`nats/publisher/`](../nats/publisher/), C 자식 프로세스)도 소유합니다.

### 단일 소유 리듀서

- asyncio 루프 하나로 돕니다.
  - 모든 입력은 `Event`가 됩니다.
  - `step()`이 새 상태와 `Effect` 목록을 돌려주고, 얇은 셸이 그 효과를 실행합니다.
- 상태마다 쓰는 쪽은 하나뿐입니다.
  - 경로 표시 여부는 `route_visible()` 하나로만 판단합니다.
  - HTTP 핸들러는 명령을 제출만 합니다.
- 경쟁 조건은 스레드나 sleep 없이 이벤트 순서로 다룹니다.
- 계획과 그리기는 `step()` 안에서 실행합니다.
- 바닥 검출, 횡단보도, 탐색, 렌더링은 순수 함수입니다.

## I/O 셸 모듈

| 모듈 | 하는 일 |
| --- | --- |
| `io/capture` | BEV-CAM의 FFmpeg MJPEG 출력을 읽어 캡처 시각과 함께 `FrameCaptured`를 넣고, 캡처가 닫히면 `CaptureEnded`를 넣습니다. |
| `io/boards` | AI-G와 D3-G의 TCP 응답을 읽어 `BoardReplied`를 넣습니다. 타임아웃은 직접 판단하지 않고, 리듀서가 `Tick`에서 판단합니다. |
| `io/launch` | 시작할 때 보드마다 SSH 세션을 하나씩 엽니다. 세션이 스스로 끝나면 워커는 상태 70으로 멈춥니다. |
| `io/http` | Mac 프록시를 거친 브라우저 요청을 `CommandReceived`로 바꾸고, `/view`에서 `ViewState`를 제공합니다. |
| `io/video` | `PublishFrame`을 MoQ 비디오 트랙용 인코더에 넘깁니다. 프레임 타임스탬프는 캡처 시각(마이크로초)입니다. |
| `io/nats` | 1초마다 최신 `ViewState`를 Pi160 벽시계 시각을 찍은 `GridState` protobuf로 만들어 C 퍼블리셔의 stdin에 씁니다. 퍼블리셔는 Mac의 NATS 스트림 `CROSSWALK`로 보냅니다. |
| `io/notify` | 시작 시 한 번 `READY=1`, `Watchdog` 효과마다 `WATCHDOG=1`을 `NOTIFY_SOCKET`에 씁니다. |
| `io/runtime` | 이벤트 큐를 돌리며 `step()`을 부르고 각 효과를 실행합니다. |

## 세션

워커 프로세스 하나가 세션 하나입니다.

1. 시작하면 셸이 새 `SessionId`를 만들고 `init(session)`을 한 번 부른 뒤 캡처와 두 보드 연결을 엽니다.
2. FFmpeg가 첫 JPEG를 보내고 두 보드가 모두 연결된 뒤에야 `CaptureStarted`를 넣습니다. 그래서 캡처는 STARTING → LIVE로 갑니다. 보드가 연결되기 전에는 아무것도 보내지 않습니다.
3. `step()`은 `Restart` 응답 뒤와 `CaptureEnded`에서 `Exit`를 냅니다. `Exit` 뒤 셸은:
   - 더 이상 이벤트를 넣지 않습니다.
   - HTTP 응답을 보냅니다.
   - 퍼블리셔의 stdin을 닫고 퍼블리셔가 끝나기를 기다립니다.
   - 종료합니다. Restart 뒤에는 상태 0, `CaptureEnded` 뒤에는 상태 1입니다.
4. 드레인 중에는 `WATCHDOG=1`을 보내지 않으므로 `WatchdogSec=10`이 드레인 시간의 상한입니다. 보내지 못한 것은 버려지고, systemd가 새 세션으로 워커를 다시 띄웁니다.

## 캡처

- 가장 최근의 완전한 JPEG 하나만 보관합니다.
- inflight가 되는 프레임만 디코딩합니다.
- 보드가 바쁠 때 온 프레임은 버립니다. 게이트가 캡처 시각의 간격으로 이를 알아챕니다.

## 인코더

- 워커 안의 스레드이며 자체 asyncio 루프를 씁니다. 자식 프로세스가 아닙니다.
  - MoQ `write()`가 Pi 5에서 프레임당 호출자를 약 7.5 ms 막기 때문입니다.
  - 별도 스레드로 두면 메인 루프의 p99 지연이 0.1 ms에 머뭅니다(pi0805에서 측정).
- 한 프레임짜리 슬롯을 둡니다. 새 프레임이 덮어쓰고, 한 번에 한 프레임만 쓰므로 프레임이 쌓이지 않습니다.
- H.264를 QUIC으로만 내보냅니다.
  - 소프트웨어 인코더 OpenH264를 씁니다(Pi 5에는 하드웨어 H.264 인코더가 없습니다).
  - 약 1.5 Mbit/s입니다.
  - 새로 붙은 뷰어는 첫 화면까지 최대 키프레임 간격 하나를 기다립니다.
- 모든 워커 프로세스가 같은 broadcast 이름(기본 `bev-01`)으로 내보내므로 뷰어가 Restart를 스스로 따라갑니다.
- MoQ 호출의 세부는 [`src/topst_nav/io/video.py`](../src/topst_nav/io/video.py)에 있습니다.

## 시작 순서

systemd가 워커를 `topst-nav.service`로 실행합니다. 시작할 때 셸은:

1. 인코더 스레드를 띄우고, 스레드가 릴레이에 연결합니다.
2. 보드 리스너(포트 `37482`)를 연 뒤 두 보드 SSH 세션을 시작합니다. 각 보드는 고정 주소로만 받아들입니다.
3. C 퍼블리셔 [`nats/publisher/`](../nats/publisher/)를 자식으로 띄우고 그 stdin을 쥡니다.

## HTTP

새 의존성 없이 표준 라이브러리로 만듭니다.

| 항목 | 값 |
| --- | --- |
| 서버 | `ThreadingHTTPServer`, 별도 스레드 |
| 포트 | `8765` (Mac의 replay는 `8766`) |
| 바인드 | `0.0.0.0` |
| `GET /view` | 최신 `ViewState`를 읽기 전용으로 돌려줍니다. |
| `POST /command` | 명령 하나, `Restart`만 받습니다. 루프에 넘기고 `step()`이 결정하는 즉시 답합니다. |

- 핸들러는 `NavState`를 건드리지 않습니다.
- 접근 제어
  - `0.0.0.0`에 바인드하므로 Tailscale과의 부팅 순서 규칙이 필요 없습니다.
  - Mac의 Tailscale IP(`--allow`)와 loopback에만 답하고, 그 밖의 출처는 거부합니다. 그래서 로컬 테스트와 Pi160 위의 `curl`도 동작합니다.
- 브라우저 경로
  - Mac의 Bun 서버가 `GET /view`와 `POST /command`를 Pi160으로 프록시합니다.
  - 탭은 `view_poll_ms`마다 `/view`를 폴링합니다.

## 렌더링

- Pi160이 인코딩 전에 각 프레임에 모두 그립니다.
  - 격자
  - START와 GOAL 표시
  - 사람 박스
  - 장애물 윤곽
  - 경로(보일 때만)
  - 구석의 프레임 `seq`
- `seq` 표시로 스크린샷이나 녹화를 프레임 키 `(session, seq)`의 기록과 맞출 수 있습니다.
- `step()`은 자신이 만든 상태로 각 프레임을 그립니다.
  - 그래서 화면과 `/view`가 일치합니다.
  - 경로의 기준은 화면입니다. 탭의 `/view` 배지는 폴링 한 번만큼 늦을 수 있습니다.
- 브라우저는 비디오 위에 아무것도 그리지 않습니다.

---

[문서 목차로](README.md)
