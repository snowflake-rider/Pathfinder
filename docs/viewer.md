# 뷰어

뷰어는 Mac에서 열리는 웹 페이지 하나로, 경로가 그려진 BEV-CAM 영상과 경로 상태를 보여 줄 뿐 로버 이동을 명령하지 않는다.

- 위에서 내려다본 BEV-CAM 영상에 경로를 그려 보여 준다.
- 경로가 보이는지, 안 보이면 왜인지 알려 준다.
- Restart 버튼이 하나 있다.
- 처음 열면 세션 이름을 정하는 채팅이 나온다.
- 한국어와 영어로 볼 수 있다.

코드 안내는 [`ui/README.md`](../ui/README.md)에 있다.

## 스택

- React 19, Astryx 컴포넌트(`@astryxdesign/core`, `@astryxdesign/theme-neutral` 0.7.28, StyleX 0.19.2), 다크 모드.
- `ui/viewer.tsx`: 화면을 그리고 polling을 돌린다.
- `ui/app.ts`: 모든 로직을 담고 순수하게 유지한다. `render(view)`도 여기 있다.
- `ui/chat.ts`: 시작 채팅의 순수 step.
- `ui/i18n.ts`: 모든 문자열의 한국어·영어.

## 화면

위에서 아래 순서:

| 영역      | 내용                                                                  |
| --------- | --------------------------------------------------------------------- |
| 헤더      | 로고, 열린 기록의 이름과 타이머, 이름(선택)을 넣는 Restart, 언어 토글 |
| 카메라 바 | "BEV-CAM · PI160", 상태 점, 캡처 배지. 점은 LIVE일 때만 online        |
| 영상      | Pi160이 그린 프레임                                                   |
| 신호등 줄 | 영상 아래. 영상 위에는 절대 올리지 않는다                             |
| 범례      | Start, Goal, 장애물(개수 포함), Person, 경로 배지                     |
| 정보 줄   | 프레임, 세션, reject 수                                               |

### 영상

- Pi160이 인코딩 전에 프레임마다 그리드, START, GOAL, 장애물, 사람 박스, 그리고 보일 때는 경로를 그린다. 구석에 프레임 `seq`도 찍는다.
- 브라우저는 영상 위에 아무것도 그리지 않는다. 그래서 경로는 화면 그대로가 진실이다.
- Pi160은 그린 프레임을 MoQ broadcast의 유일한 H.264 트랙으로 발행한다. broadcast 이름 기본값은 `bev-01`이다.
- 페이지는 `<moq-watch>`로 재생하고, WebCodecs로 디코드한다.
- 현재 `package.json`은 `@moq/watch`를 번들하지 않으므로 페이지는 아직 영상을 재생하지 않는다.

### LIVE 여부

- 최신 `/view` 응답이 LIVE일 때만 영상을 보여 준다.
- `<moq-watch>`는 마운트된 채로 숨기기만 하므로 Restart를 거쳐도 broadcast를 따라간다.
- 마지막 프레임과 그 경로는 Restart 중에도, polling에 응답이 없을 때도 화면에 남지 않는다.
- 첫 응답 전에는 CONNECTING을 보여 준다.

### 범례와 경로 배지

- 범례 색은 Pi160이 그리는 색과 같다: Start 초록, Goal 청록, 장애물 분홍, Person은 사람이 보이면 빨강.

| 배지 | 상태                                                                                          |
| ---- | --------------------------------------------------------------------------------------------- |
| 초록 | 경로가 보인다                                                                                 |
| 주황 | 사람이나 fault가 경로를 숨긴다: `person`, `stale`, `missing_reply`, `rejected`, `recalibrate` |
| 기본 | gate가 기다리는 중: `gate_closed`, `no_path`                                                  |

### 경로가 숨는 이유

- 이유는 `person`, `stale`, `missing_reply`, `rejected`, `gate_closed`, `no_path`, `recalibrate` 중 하나다.
- `recalibrate`는 D3-G에 빈 바닥 기준 이미지가 없다는 뜻이다. 운영자가 `python -m topst_nav calibrate`를 실행한다.

### RESTARTING

- worker가 종료된 뒤 다시 뜰 때까지 `/view`는 응답을 받지 못한다.
- 이때 RESTARTING을 보여 주고, 영상과 Restart 버튼은 숨긴다.
- 이것은 페이지 자체 표시이며 캡처 상태가 아니다.

### 잘못된 응답과 그리기 실패

- 페이지는 `/view` 응답마다 서버와 같은 `isViewState`([`recorder/wire.ts`](../recorder/wire.ts))로 검사한다.
- 검사를 통과하지 못한 응답은 응답 없음으로 읽는다. RESTARTING을 보여 주고 경로를 숨긴다. `render()`는 throw하지 않는다.
- 그래도 그리기가 실패하면 앱 아래의 error boundary가 오류 문구만 보여 준다. 앱과 polling은 계속 돌고, 다음 `/view` poll이 오면 다시 그린다.

### 신호등 줄

- 보여 주기만 한다. 영상 아래에 있고 영상 위에는 없다.
- MOCK 기록이면 단계의 1초마다 하나씩, 10개의 카운트다운 점을 보여 준다.
- 신호등 판독은 어떤 내비게이션 판단에도 영향을 주지 않는다([신호등 쪽](traffic.md)).
- 경로 배지는 신호 색에 반응하지 않는다.

### 시작 채팅

- 페이지를 열 때마다 뷰어 대신 먼저 나온다.
- "Pathfinder에 오신 걸 환영해요!"("Welcome to Pathfinder!")로 인사하고 세션 이름을 묻는다.
- 진행 방법은 세 가지: 이름 입력, Quick start, Skip.
  - Quick start는 형용사, 명사, 100~999 숫자로 이름을 무작위로 만든다.
  - 이름 규칙은 헤더 Restart와 같은 하나다(`recorder/wire.ts`의 `checkName`). 제어 문자가 없어야 하고, 앞뒤 공백을 자른 뒤 1~60 UTF-16 code unit이어야 한다.
  - 입력 칸은 60자에서 더 받지 않는다.
  - 이름을 정하면 헤더와 같은 Restart를 그 이름으로 보낸다(`POST /command`). 새 서버 경로는 없다.
  - 그 뒤 "Starting stream"을 보여 준다. Restart 응답이 온 뒤에 보낸 `/view` 요청의 답이 새 세션의 LIVE를 보고하면 채팅이 끝난다. 이름을 정할 때 마지막 답이 보고한 세션과, 그 뒤 Restart 응답 전에 보낸 요청의 답이 보고한 세션은 새 세션이 아니다.
    - 이전 worker는 끝나기 전까지 자기 LIVE 세션으로 `/view`에 답한다. 응답 전에 보낸 요청의 답이 응답 뒤에 올 수도 있다. 둘 다 채팅을 끝내지 않는다.
  - Restart가 거절되거나 실패하면 이름 입력으로 돌아가 이유를 보여 준다.
  - Skip은 아무것도 보내지 않고 뷰어를 보여 준다.
- 채팅 완료 여부는 이번 페이지 로드 동안만 기억한다. 새로 고침하면 다시 나온다.

### 언어

- 헤더 토글: English / 한국어. 기본은 한국어다.
- 선택은 `localStorage`의 `topst_lang`에 둔다. 값이 `en`이 아니면 한국어다.
- 쿠키가 아니므로 `/view`나 `/command`로 가는 내용은 바뀌지 않는다.
- Pathfinder, BEV-CAM, PI160, 세션 id, `python -m topst_nav calibrate`는 번역하지 않는다.
- 토글은 글자만 바꾼다. 내비게이션 출력은 두 언어에서 같다.
- 문장에 채워 넣는 값(기록 이름, 오류 문구)은 `$&` 같은 글자까지 입력한 그대로 보인다.

### 페이지에 없는 것

- Stop streaming, Replan 같은 명령은 없다. 재계획은 내비게이션이 한다.
- 브라우저가 그리는 오버레이는 없다. 경로는 Pi160이 프레임에 그린다.
- fps와 마지막 프레임 표시는 없다. 둘 다 `ViewState`에 없고, 마지막 프레임은 남으면 안 된다.

## ViewState

`/view` 응답 하나가 `ViewState` 스냅샷 하나다.

담는 값:

- 세션
- 캡처 상태(STARTING 또는 LIVE)
- 최신으로 그려진 프레임의 `seq`
- 경로가 보이는지, 안 보이면 이유
- 경로 상태
- 사람 상태
- 장애물 수
- reject 카운터
- `route_points`

규칙:

- 항상 `path: []`와 `motion_clearance: null`을 싣는다. property test가 이를 확인한다.
- 페이지는 `route_points`를 무시한다. 레코더를 위한 기록이다.
- 브라우저는 내비게이션 상태도, 캡처 플래그도 갖지 않는다.
- 정확한 필드는 `src/topst_nav/core/state.py`의 `ViewState`, 예시는 `tests/fixtures/view/`에 있다.

## HTTP 경로

- 페이지는 모든 요청을 자기 origin, 즉 레코더의 Bun 서버(`recorder/http.ts`, `127.0.0.1:8765`)로 보낸다.
- 페이지는 뷰어 포트의 `127.0.0.1`, `localhost`, `[::1]` 어느 주소로도 열 수 있고, 어느 주소에서든 Restart가 된다.
- 페이지의 어떤 요청도 Pi160으로 직접 가지 않는다.

| 경로             | 하는 일                                                                                       | 답하는 쪽                                                                                       |
| ---------------- | --------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `GET /view`      | 최신 `ViewState`. 250 ms마다, 한 번에 한 요청씩 polling                                       | Pi160 worker. Bun이 Tailscale로 프록시                                                          |
| `POST /command`  | 이름(선택)을 담은 Restart. ok 또는 rejected로 답한다                                          | Bun 세션 API. Pi160에는 이름 없이 Restart를 보낸다([Mac mini › 세션 API](mac-mini.md#세션-api)) |
| `GET /signal`    | 노드별 최신 신호등 판독. 500 ms마다 polling. 2초 동안 아무것도 오지 않으면 배지가 회색이 된다 | Bun                                                                                             |
| `GET /recording` | 열린 기록의 이름과 시작 시각. 1초마다 polling. mock 신호등을 움직인다                         | Bun                                                                                             |

- Pi160은 최신 스냅샷을 내주며 읽는 쪽을 기다리지 않는다.
- Pi160은 Mac의 Tailscale IP와 loopback의 요청만 받는다.
- 글자 배지는 화면보다 polling 한 번만큼 늦을 수 있다.

### 페이지 파일

- `GET /`는 `ui/index.html`을 준다. 페이지 호스트가 `#root`의 `data-relay-url`과 `data-broadcast`에 relay URL과 broadcast 이름을 채운다.
- [`recorder/bundle.ts`](../recorder/bundle.ts)가 요청마다 `ui/`에서 `GET /app.js`와 `GET /style.css`를 빌드한다.
- 빌드 결과는 디스크에 쓰거나 커밋하지 않으므로 페이지는 항상 소스와 `bun.lock`에 맞는다.
- 스크립트 끝에는 번들된 패키지마다 라이선스 고지가 붙는다.
- 빌드에 실패하면 500 `page_build_failed`로 답한다.

## Restart

- `/view` 응답이 있는 동안에는 어떤 탭에서든, 어떤 캡처 상태에서든 Restart를 누를 수 있다.
- 헤더의 이름 칸이 비어 있거나 공백뿐이면 이름 없이 Restart한다.
- 그 밖의 글자는 시작 채팅과 같은 이름 규칙으로 검사한다. 어기면 보내지 않고 칸 아래에 이유를 보여 준다.
- 이름 칸은 60자에서 더 받지 않는다.
- 이름은 다음 기록을 위해 Mac에 남는다.
- Pi160은 `step()`에서 바로 결정한다: Ok로 답하고 worker가 종료된다.
- systemd가 3초 뒤 worker를 다시 띄우고, 새 프로세스가 새 세션을 시작한다.
- worker crash도 같은 길을 가며 세션을 끝낸다.
- 세션이 바뀌어도 탭은 특별히 하는 일이 없다.
  - `<moq-watch>`는 페이지를 새로 고치지 않고 재시작된 프로세스의 broadcast를 따라간다.
  - 레코더가 각 세션을 기록에 알아서 바인딩한다.
- 명령 규칙은 [Pi160 core](pi160-core.md)에 있다.

---

[← 문서 목록](README.md)
