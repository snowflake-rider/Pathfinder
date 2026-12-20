# 보드 (AI-G, D3-G)

Pi160은 같은 JPEG를 AI-G와 D3-G에 보내고, AI-G는 사람만, D3-G는 모든 장애물(바닥 영역)을 JSON 한 줄로 돌려준다.

## 역할

| 보드 | 실행                                     | 보고하는 것                                       |
| ---- | ---------------------------------------- | ------------------------------------------------- |
| AI-G | C, YOLOv8s (`boards/aig/`)               | 사람 박스만. 장애물은 절대 더하지 않는다.         |
| D3-G | Python, OpenCV 바닥 검출 (`boards/d3g/`) | 모든 장애물: `frame_regions`, `reference_regions` |

- 보드마다 한 번에 요청 하나만 처리 중이다.
- 장애물은 D3-G에서만 온다.

코드:

- `boards/aig/`: C 워커 ([README](../boards/aig/README.md))
- `boards/d3g/`: Python 워커
- `src/topst_nav/io/boards.py`: 보드 연결
- `src/topst_nav/io/launch.py`: SSH 실행
- `src/topst_nav/core/floor.py`: 두 검출기, R, 캘리브레이션
- 와이어 상수: `protocol/topst_protocol.h`(C), `src/topst_nav/core/protocol.py`(Python) ([protocol README](../protocol/README.md))

## 주고받기

```mermaid
sequenceDiagram
    participant P as Pi160
    participant A as AI-G
    participant D as D3-G
    P->>A: header(seq, length) + 원본 JPEG
    P->>D: header(seq, length) + 원본 JPEG
    A-->>P: JSON 한 줄 (seq, crc, 타이밍, boxes)
    D-->>P: JSON 한 줄 (seq, crc, reject, frame_regions, reference_regions)
    Note over P: seq, crc, 스키마 확인 후<br/>parse_aig / parse_d3 → AigReply / D3Reply / Reject
```

- 두 보드가 Pi160의 보드 포트 `37482`(`BOARD_PORT`)로 접속한다.
- Pi160은 같은 요청을 두 보드에 보낸다. 요청은 짧은 헤더와 카메라 원본 JPEG(변경 없음)이다.
- Pi160은 답을 쓰기 전에 세 가지를 확인한다.
  - `seq`가 처리 중인 프레임과 같다.
  - `crc`가 그 JPEG의 CRC-32와 같다.
  - 답이 스키마에 맞다.
- `parse_aig`, `parse_d3`(`src/topst_nav/core/replies.py`)가 답을 `AigReply`, `D3Reply` 또는 `Reject`로 바꾼다.
- 답 기한은 두 보드 공통 150 ms이고, 캡처 시각(`captured_ns`)부터 센다 (`board_reply_ms`, `src/topst_nav/core/budgets.py`).

### 요청 헤더

| 필드     | 형식              | 뜻                                             |
| -------- | ----------------- | ---------------------------------------------- |
| `seq`    | big-endian uint32 | 워커 프로세스 수명 동안 0부터 세는 프레임 번호 |
| `length` | big-endian uint32 | JPEG 크기, `0 < length <= MAX_JPEG`(1 MiB)     |

헤더는 8바이트(`HEADER_SIZE`)이고, 바로 뒤에 `length` 바이트의 JPEG가 온다.

### AI-G 답

```json
{
  "seq": 12,
  "crc": 3735928559,
  "prep": 1.2,
  "npu": 9.8,
  "post": 0.7,
  "work": 11.7,
  "boxes": [[1, 0.87, 120.0, 40.0, 210.0, 300.0]]
}
```

- 필드: `seq`, `crc`, 타이밍 네 개(ms: `prep`, `npu`, `post`, `work`), `boxes`.
- 박스 하나는 `[class, score, x1, y1, x2, y2]`이고 좌표는 프레임 픽셀이다. 최대 100개(`MAX_AIG_BOXES`).
- 모든 class는 `PERSON_CLASS`(1)여야 한다. 다른 class가 있으면 `Reject(WRONG_CLASS)`.
- 640×480으로 디코드되지 않는 JPEG에는 박스 없이 `"error": "BAD_JPEG"`로 답한다.
  - Pi160은 그 프레임을 `Reject(SCHEMA)`로 처리한다.
  - 워커는 계속 서비스한다.
- 스트림이 깨지면(잘못된 헤더, 짧은 JPEG) 워커가 종료한다. 이것이 crash 경로다.

### D3-G 답

```json
{ "seq": 12, "crc": 3735928559, "reject": null, "frame_regions": [[300, 200, 360, 280]], "reference_regions": [] }
```

- 필드: `seq`, `crc`, `reject`, `frame_regions`, `reference_regions`.
- `frame_regions`는 프레임 검출기, `reference_regions`는 빈 바닥 기준 R과의 차이에서 나온다.
- 영역 하나는 `[x1, y1, x2, y2]`(포함 경계 정수)이고, 목록마다 최대 220개(`MAX_D3_REGIONS`).
  - 220개를 넘으면 목록 전체를 덮는 사각형 하나로 바꾼다. 장애물 공간만 늘어난다.
- `reject`는 `null`이거나 `NO_REFERENCE` 같은 코드다. 코드가 있으면 두 목록은 비어 있다.
- D3-G는 `EMPTY`를 보내지 않는다. `step()`이 `frame_regions`만 보고 `EMPTY`를 정한다.
  - 그래서 `reference_regions`로는 빈 목록 차단이 풀리지 않는다.
- D3-G는 디코드할 수 없는 JPEG를 받으면 종료한다. 이것이 crash 경로다.

### Reject 코드

`RejectReason`(`src/topst_nav/core/rejects.py`)의 값이다.

| 코드                                    | 뜻                                                                                                                  |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `TRUNCATED`, `JOINED`                   | Pi160의 strict 디코드가 JPEG를 거부했다: 잘렸거나, 평범한 640×480 baseline JPEG가 아니거나, 시작 마커가 두 번 있다. |
| `CRC_MISMATCH`, `SCHEMA`, `WRONG_CLASS` | 답이 검사를 통과하지 못했다.                                                                                        |
| `WRONG_SEQ`                             | 보낸 적 없는 프레임에 대한 답이다.                                                                                  |
| `EMPTY`                                 | D3-G가 frame region을 하나도 찾지 못했다.                                                                           |
| `NO_REFERENCE`                          | D3-G에 R이 로드되어 있지 않다.                                                                                      |

### 와이어 규칙

- **식별은 `seq`와 CRC뿐.** 워커 프로세스 하나가 세션 하나이고, 보드 연결을 새로 연다. 그래서 이전 프로세스에 보낸 답이 새 프로세스에 닿지 않는다.
- **늦은 답.** `seq`로 버린다. 슬롯은 비고 연결은 유지된다.
- **접속 허용.** 워커는 각 보드를 정해진 주소에서만 받는다.
- **사람만.** AI-G 워커는 `PERSON_CLASS`만 남긴다. 장애물은 D3-G에서만 온다.

## 프로토콜 모듈

- **공유 상수.** `protocol/topst_protocol.h`와 `src/topst_nav/core/protocol.py`가 와이어 상수를 갖는다: 헤더 레이아웃, `MAX_JPEG`, `PERSON_CLASS`, 박스·영역 한도, JPEG 디코드 플래그. 두 파일이 같은지 테스트(`tests/test_contracts.py`)가 확인한다. 다른 곳에서는 이 값을 정의하지 않는다.
- **디코드.** Pi160은 프레임마다 한 번 `decode_strict`(`src/topst_nav/core/frame.py`)로 디코드한다.
  1. 마커를 먼저 확인한다.
  2. simplejpeg의 strict 디코드를 돌린다. 스캔이 잘렸으면 `Reject(TRUNCATED)`가 되고 cv2에는 가지 않는다. stderr에는 아무것도 찍지 않는다.
  3. 통과한 프레임은 공유 플래그로 `cv2.imdecode`를 한 번 한다.
- 보드는 각자 자기 사본을 디코드한다. CRC는 바이트가 같음을 보장할 뿐 픽셀은 보장하지 않는다. Pi160과 D3-G는 같은 cv2 플래그를 써서 결과가 맞는다.
- **답 형식.** 답은 JSON 한 줄이다.

## D3-G 바닥 검출

D3-G는 JPEG마다 `core.floor.observe_floor`로 검출기 두 개를 돌린다.

- **프레임 검출기**: 프레임만 본다.
- **기준 검출기**: 프레임을 R(빈 바닥의 저장된 회색 이미지)과 비교한다.
- 어느 쪽에서 나온 영역이든 장애물이다.

### 규칙

- 두 검출기가 모두 이 JPEG에서 비어 있다고 할 때만 그 공간은 비어 있다.
- 탐색마다 같은 JPEG에서 나온 D3-G 영역을 두 목록 모두 전부 쓰고, AI-G에서는 아무것도 쓰지 않는다. 이전 레이아웃으로 대신하지 않는다.
- R은 레이아웃이 아니라 캘리브레이션이다. 장애물을 더하거나 프레임을 거부할 수 있고(`NO_REFERENCE`), 장애물을 지우거나 공간을 비었다고 표시하지는 않는다.
- D3-G 목록이 비면 탐색을 막는다. 그 판단은 `frame_regions`만으로 한다.

### 상수

전체 목록: `src/topst_nav/core/floor.py`.

| 이름                 | 값             | 뜻                                                                                    |
| -------------------- | -------------- | ------------------------------------------------------------------------------------- |
| `MIN_HEIGHT`         | 34 rows        | 남기는 frame region의 최소 높이                                                       |
| `MIN_WIDTH`          | 42 px          | 남기는 frame region의 최소 폭                                                         |
| `MIN_AREA`           | 1450 px²       | 남기는 frame region의 최소 넓이                                                       |
| `ROW_CONTRAST`       | 24 gray levels | 바닥 추정값과 이만큼 넘게 다르면 장애물 픽셀                                          |
| `VERTICAL_SPAN`      | 33 rows        | 두 마스크에 쓰는 세로 opening. 얇은 그림자를 지운다.                                  |
| `REF_MIN_AREA`       | 200 px²        | 남기는 reference region의 최소 넓이                                                   |
| `T`                  | 24 gray levels | 기준 차이 임계값이자, 캘리브레이션 중 픽셀이 변해도 되는 최대치. 바꿀 수 있는 기본값. |
| `CALIBRATION_FRAMES` | 30             | R은 이 프레임들의 픽셀별 중앙값                                                       |

### 프레임 검출기

- 프레임의 행·열 중앙값으로 픽셀마다 바닥 밝기를 추정한다.
- 추정값과 `ROW_CONTRAST`보다 크게 다른 픽셀은 장애물 픽셀이다. 밝거나 포화된 픽셀도 포함한다.
- 영역은 `MIN_HEIGHT`, `MIN_WIDTH`, `MIN_AREA`를 모두 넘어야 남는다. 더 얇은 그림자는 빠진다.
- 한계: 프레임만 보는 추정은 벽을 놓친 적이 있다. 기준 검출기가 이 빈틈을 메운다.

### 빈 바닥 기준 R

R은 Pi160의 파일 `/var/lib/topst-nav/floor-reference.bin`(`FLOOR_REFERENCE_PATH`)이다. 워커가 시작할 때마다 D3-G zipapp에 넣어 보낸다. 파일 레이아웃은 `src/topst_nav/core/floor.py`의 `FloorReference`.

- **차이.** `|frame − R| > T`인 픽셀을 표시한다.
- **reference region.** 표시한 마스크를 `VERTICAL_SPAN`으로 opening해 얇은 그림자를 지우고, closing한 뒤, 넓이가 `REF_MIN_AREA` 이상이면 남긴다. 폭 제한은 없다.
- **frame region.** 테이프 제거를 포함한 프레임 검출기 단계는 프레임 마스크에만 적용한다. 테이프 제거는 reference region을 지우지 않는다.
- **결과.** D3-G는 두 목록을 함께 보낸다. 플래너는 두 목록의 영역을 전부 쓰고, `step()`은 frame 목록만으로 `EMPTY`를 판단한다.
- **R 없음.** R이 없으면 D3-G는 영역 없이 `NO_REFERENCE`로 답한다.
- **한계.** `VERTICAL_SPAN`보다 낮고, `REF_MIN_AREA`보다 작거나, 대비가 `T`보다 낮은 물체는 두 검출기 모두 놓친다. 다른 어떤 것도 이를 잡지 않는다.

### 캘리브레이션

`python -m topst_nav calibrate`가 R을 만든다.

- Pi160에서 손으로 한 번 실행한다. 그리드가 비어 있고 워커가 멈춘 상태, 즉 `systemctl stop topst-nav`와 `systemctl start topst-nav` 사이에서 돌린다. 다시 시작할 때 새 R이 실린다.
- `io/capture`(워커의 유일한 카메라 경로)로 BEV-CAM 프레임 30장을 읽는다. BEV-CAM만 쓰는 규칙이 그대로 지켜진다.
- R은 그 프레임들의 회색 픽셀별 중앙값이다.
- AI-G 확인은 없다. 그리드가 비었는지는 운영자가 눈으로 확인한다.
- 성공하면 R을 쓰고 `wrote <path>`를 출력한 뒤 0으로 종료한다.
- 방, 조명, 카메라는 고정이라는 전제다. 바닥 위 무언가를 옮기기 전까지 캘리브레이션 한 번이 유효하다.

거부하면 stderr에 `calibrate refused: <REASON>: <detail>` 한 줄을 찍고 1로 종료하며, 기존 R은 그대로 둔다.

| REASON                | 뜻                                        |
| --------------------- | ----------------------------------------- |
| `SPREAD`              | 어떤 픽셀이 `T`보다 크게 변했다.          |
| `FRAME_REGION`        | 어떤 프레임에 이미 frame region이 있었다. |
| `FRAME_COUNT`         | 프레임이 30장보다 적다.                   |
| `TIMEOUT`             | 제때 프레임이 오지 않았다.                |
| `CAPTURE`             | 카메라 경로가 실패했다.                   |
| `TRUNCATED`, `JOINED` | strict 디코드가 프레임을 거부했다.        |

한계: 비었음을 확인한 바닥에서만 캘리브레이션한다. 프레임 검출기 크기 한도보다 작은 물체가 30장 모두에 있으면, 잘못된 캘리브레이션 한 번이 다음 캘리브레이션까지 그 물체를 가린다.

### 입력

D3-G는 카메라 원본 MJPEG 바이트를 받는다. Pi160은 바꾸지 않고 넘기므로 영상 경로가 임계값에 영향을 주지 않는다.

## 실행 (Launch)

워커는 시작할 때마다 보드 포트를 열고, 두 보드 워커를 SSH로 자기 자식 프로세스로 띄운다.

### 시작 순서

1. `io/boards`가 포트 37482에 보드 리스너를 연다.
2. `io/launch`가 AI-G 세션, 그다음 D3-G 세션을 시작한다.
3. 워커가 `nats/publisher/`, 비디오 인코더, HTTP를 띄우고 `READY=1`을 보낸다.
4. 두 보드가 8 s(`BOARD_CONNECT_DEADLINE_S`) 안에 다시 접속해 허용되어야 한다.

`python -m topst_nav replay`는 `ssh`를 띄우지 않는다. 가짜 보드로 돌고 launcher가 없다.

### SSH 명령

보드마다 SSH 세션 하나. batch mode와 strict host-key checking을 쓴다.

| 보드 | 대상               | 실행                                                       |
| ---- | ------------------ | ---------------------------------------------------------- |
| AI-G | `topst@topst-ai-g` | 설치된 C 워커 `./aig_worker`                               |
| D3-G | `topst@topst-d3-g` | `python3`와 짧은 boot 스크립트. stdin으로 zipapp을 읽는다. |

두 보드는 Pi160 `192.168.0.50`으로 접속한다. 전체 SSH 옵션과 `python -m topst_nav run` 플래그는 `src/topst_nav/io/launch.py`와 `src/topst_nav/cli.py`에 있다.

### D3-G zipapp

- 워커는 시작할 때마다 `core/`, `boards/d3g/`, R로 zipapp 하나를 만든다(`boards/d3g/build_zipapp.py`). 그래서 Pi160과 D3-G가 같은 그리드·바닥 코드를 돌린다.
- D3-G에는 Python, OpenCV, NumPy만 있으면 된다. simplejpeg는 Pi160의 strict 디코드(`decode_strict`) 안에서만 import하므로 D3-G에는 필요 없다. `tests/boards/test_d3g_worker.py`가 simplejpeg를 막은 채 빌드한 zipapp을 돌려 이를 확인한다.
- 워커가 zipapp을 D3-G 세션의 stdin에 쓴다.
- boot 스크립트가 이를 비공개 임시 `.pyz`로 저장해 실행하고, 워커가 끝나면 지운다.
- R이 없거나 로드에 실패하면(에러로 기록) R 없이 보낸다. 그러면 D3-G의 모든 답이 `NO_REFERENCE`다.

### Crash 경로

다음 경우 워커는 상태 70(`EXIT_CRASH`)으로 멈추고, systemd가 유닛을 다시 시작한다.

- 보드 SSH 세션이 스스로 끝남
- `ssh`를 시작할 수 없음
- 보드 연결이 끊김
- 8 s 안에 보드가 접속하지 않음

각 세션 출력은 한 줄씩 `<board>: <line>`으로 기록한다.

### 종료 순서

1. 워커가 끝날 때 보드 연결을 먼저 닫는다. 각 보드는 EOF를 보고, 보드 워커가 끝나고, SSH 세션이 끝난다.
2. 2 s 뒤에도 남은 세션에는 SIGTERM, 1 s 뒤 SIGKILL을 보낸다.
3. 남은 프로세스는 systemd의 control-group kill이 정리한다.

---

[문서 목차로 돌아가기](README.md)
