<div align="center">

# Pathfinder

**[문서](docs/README.md) · [빠른 시작](#빠른-시작) · [데이터 흐름](#데이터-흐름) · [저장소 구성](#저장소-구성) · [BUILD_PLAN](BUILD_PLAN.md)**

한 줄로 전부 검사: `make verify`

[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![uv 0.14](https://img.shields.io/badge/uv-0.14-DE5FE9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![Bun 1.4.4](https://img.shields.io/badge/Bun-1.4.4-000000?style=flat-square&logo=bun&logoColor=white)](https://bun.sh)
[![TypeScript 5](https://img.shields.io/badge/TypeScript-5-3178C6?style=flat-square&logo=typescript&logoColor=white)](tsconfig.json)
[![C nats.c 3.15](https://img.shields.io/badge/C-nats.c_3.15-A8B9CC?style=flat-square&logo=c&logoColor=white)](nats/README.md)
[![Protocol Buffers](https://img.shields.io/badge/Protocol_Buffers-protobuf--c_1.5.2-4285F4?style=flat-square)](proto/README.md)
[![OpenCV 5.1](https://img.shields.io/badge/OpenCV-5.1-5C3EE8?style=flat-square&logo=opencv&logoColor=white)](boards/d3g/README.md)
[![YOLOv8s](https://img.shields.io/badge/YOLOv8s-AI--G-00A86B?style=flat-square)](boards/aig/README.md)
[![NATS JetStream](https://img.shields.io/badge/NATS-JetStream-27AAE1?style=flat-square&logo=natsdotio&logoColor=white)](nats/README.md)
[![TimescaleDB](https://img.shields.io/badge/TimescaleDB-recorder-FDB515?style=flat-square&logo=timescale&logoColor=white)](recorder/README.md)

[![make verify: passing](https://img.shields.io/badge/make_verify-passing-2EA043?style=flat-square)](Makefile)

[English](README.en.md) · **한국어**

</div>

## 개요

Pathfinder(저장소 이름 `topst-rebuild`)는 BEV-CAM 프레임으로 경로를 찾는 내비게이션입니다. 여섯 장비가 나눠 맡습니다. Pi160이 내비게이션을 실행하고, AI-G가 사람을 감지하고, D3-G가 바닥 영역을 답합니다. 신호등 쪽에서는 Pi173이 보행 신호의 색과 남은 초를 읽고, 자체 AI-G가 신호를 검출합니다. 서버가 결과를 기록하고 뷰어를 제공합니다. Pi160은 Python, AI-G는 C(YOLOv8s), D3-G는 Python(OpenCV), Pi173은 C, 그 AI-G는 C++, 서버는 Bun(TypeScript)과 C로 작성합니다. 내비게이션은 신호등 판독을 읽지 않습니다.

설계는 [`docs/`](docs/README.md)에 있습니다.

## 장비

| 장비 | 역할 | 언어 | 폴더 |
| --- | --- | --- | --- |
| Pi160 | 내비게이션 worker. `topst` systemd unit으로 실행되며, `/dev/bev-cam`에서 BEV-CAM 프레임을 읽고, 각 JPEG를 두 보드에 보내고, 순수 core를 실행하고, `GET /view`와 `POST /command`를 제공하고, GridState를 발행합니다. | Python 3.13 | [`src/topst_nav/`](src/topst_nav/README.md), [`deploy/`](deploy/README.md), [`nats/publisher/`](nats/publisher/README.md) |
| AI-G | YOLOv8s로 사람을 감지합니다. 사람(class 1)만 보고합니다. | C | [`boards/aig/`](boards/aig/README.md) |
| D3-G | 바닥 worker. 각 JPEG의 바닥 영역을 답합니다. | Python (OpenCV) | [`boards/d3g/`](boards/d3g/README.md) |
| Pi173 | 신호등 노드(Raspberry Pi 5). 웹캠 프레임을 자체 AI-G에 보내고, 숫자창의 7-segment 남은 초를 읽어 안정화한 뒤 `SignalState`(프레임마다)와 `Heartbeat`(1초마다)를 서버의 NATS로 발행합니다. | C | [`signal-node/pi/`](signal-node/README.md) |
| AI-G (Pi173) | 신호등 추론 서버. Pi173과 랜선으로 직결되어(TCP :9000) YOLO로 빨강·초록 신호와 숫자창을 찾습니다. 백엔드는 `npu`, `onnx`, `mock`입니다. | C++ | [`signal-node/aig/`](signal-node/README.md) |
| 서버 | 레코더. Bun 프로세스 하나가 뷰어를 제공하고 NATS consumer를 띄우며, consumer는 TimescaleDB에 행을 씁니다. | TypeScript (Bun), C | [`recorder/`](recorder/README.md), [`ui/`](ui/README.md), [`nats/consumer/`](nats/consumer/README.md) |

## 데이터 흐름

```mermaid
flowchart LR
  cam["BEV-CAM<br/>MJPEG"] --> capture

  subgraph pi160["Pi160 · src/topst_nav"]
    capture["io/capture"] -->|"프레임"| core["core step()<br/>NavState"]
    core -->|"두 보드에 JPEG"| boards_io["io/boards"]
    boards_io -->|"응답"| core
    core -->|"ViewState"| http["io/http<br/>GET /view, POST /command"]
    core -->|"GridState"| nats_io["io/nats"]
    nats_io -->|"stdin"| pub["nats/publisher (C)"]
  end

  boards_io <-->|"JPEG, JSON 응답"| aig["AI-G · boards/aig<br/>YOLOv8s, 사람만"]
  boards_io <-->|"JPEG, JSON 응답"| d3g["D3-G · boards/d3g<br/>바닥 영역"]

  webcam["웹캠<br/>보행 신호등"] --> hh

  subgraph pi173["Pi173 · signal-node/pi"]
    hh["hh_node<br/>7-segment 판독, 안정화"]
  end

  hh <-->|"RGB 프레임, 검출 (TCP :9000)"| sig_aig["AI-G · signal-node/aig<br/>YOLO, 신호와 숫자창"]

  pub --> stream[("NATS JetStream<br/>stream CROSSWALK")]
  hh -->|"SignalState"| stream

  subgraph mac["서버"]
    consumer["nats/consumer (C)"] --> db[("TimescaleDB")]
    consumer -->|"JSON 줄"| recorder["recorder/ (Bun)"]
    recorder -->|"127.0.0.1:8765에서 제공"| viewer["ui/ 뷰어"]
  end

  stream --> consumer
  hh -.->|"Heartbeat (core NATS, 저장 안 함)"| consumer
  recorder -->|"/view와 /command 프록시"| http
```

- **[`src/topst_nav/core`](src/topst_nav/core/README.md)**: 순수 reducer. `NavState`는 `step()`으로만 바뀝니다.
- **[`src/topst_nav/io`](src/topst_nav/io/README.md)**: 카메라, 보드, HTTP, NATS를 잇는 셸.
- **[`boards/aig`](boards/aig/README.md)**, **[`boards/d3g`](boards/d3g/README.md)**: 사람 감지(AI-G)와 바닥 영역(D3-G).
- **[`nats/`](nats/README.md)**: Pi160 publisher와 서버 consumer.
- **[`recorder/`](recorder/README.md)**, **[`ui/`](ui/README.md)**: 서버의 Bun 레코더와 뷰어.
- **[`signal-node/`](signal-node/README.md)**: Pi173과 그 AI-G에서 도는 신호등 노드. 서버의 NATS로 `SignalState`와 `Heartbeat`를 발행합니다. 내비게이션은 이것을 읽지 않습니다([`docs/traffic.md`](docs/traffic.md)).

## 빠른 시작

```bash
make verify
```

<details>
<summary><b>도구</b></summary>

- Python 3.13은 [uv](https://docs.astral.sh/uv/)로 씁니다. 모든 개발 및 테스트 명령은 `uv run`으로 실행합니다. `uv.lock`이 모든 패키지를 고정하며, `requirements.txt`와 `requirements-dev.txt`는 그 lock을 `uv export`한 것입니다.
- TypeScript는 [bun](https://bun.sh)으로 씁니다. Makefile은 bun이 `~/.bun/bin/bun`에 있다고 봅니다(`BUN=`으로 바꿀 수 있습니다).
- NATS 클라이언트는 nats.c 기반 C이며, protobuf-c, `protoc`, `protoc-c`가 필요합니다.
- Docker가 필요합니다. `make services-up`이 `recorder/compose.yml`로 로컬 NATS JetStream과 TimescaleDB를 띄웁니다.

</details>

<details>
<summary><b>설치</b></summary>

```bash
uv sync --locked --python 3.13
bun install
```

</details>

### 검사와 실행

| 명령 | 하는 일 |
| --- | --- |
| `make verify` | 전부 실행합니다. `verify-nav` 다음에 `verify-mac`을 실행합니다. |
| `make verify-nav` | Python 테스트, `make -C boards/aig test`, 실제 core에 대한 gate 모델을 실행합니다. |
| `make verify-mac` | 서비스를 띄운 다음 `make -C nats test`와 `bun test tests/recorder tests/server tests/ui`를 실행합니다. |
| `make proto` | `proto/crosswalk.proto`에서 Python과 C 코드를 다시 생성합니다. |
| `make replay` | 가짜 카메라와 가짜 보드로 이 컴퓨터에서 Pi160 worker를 실행합니다. 기본값은 `PORT=8766`, `SCENARIO=clear`입니다. |
| `make services-up` | Docker에서 NATS JetStream과 TimescaleDB를 띄웁니다. |
| `make services-down` | 그 서비스를 내립니다. |
| `cmake -S signal-node/pi -B signal-node/pi/build -DBUILD_NODE=OFF && cmake --build signal-node/pi/build && signal-node/pi/build/hh_tests` | 하드웨어 없이 signal-node의 단위 테스트(7-segment 판독과 안정화)를 실행합니다. `make verify`는 signal-node를 빌드하지 않습니다. |

<details>
<summary><b>replay와 뷰어 실행하기</b></summary>

replay를 실행하고 view를 읽습니다.

```bash
make replay SCENARIO=clear
curl -s 127.0.0.1:8766/view
```

시나리오는 `clear`, `wall`, `person`, `crc_bad`, `no_reference`, `empty`, `board_timeout`, `capture_end`, `stall`입니다([`scenarios.py`](src/topst_nav/replay/scenarios.py)).

replay에 연결해 뷰어를 엽니다.

```bash
make services-up
TOPST_PI_URL=http://127.0.0.1:8766 bun recorder/main.ts
```

그다음 `http://127.0.0.1:8765`를 엽니다.

</details>

## 저장소 구성

모든 폴더에 한국어 README(`README.md`, 기본)와 영어 README(`README.en.md`)가 있습니다. 단, `signal-node/`는 원래의 한국어 README만 그대로 둡니다. 각 README는 폴더에 담긴 것, 그 폴더를 맡은 패키지, 그 폴더를 정의하는 문서, 그 폴더를 검사하는 명령을 적습니다.

| 폴더 | 내용 |
| --- | --- |
| [`docs/`](docs/README.md) | 설계 문서 |
| [`src/topst_nav/`](src/topst_nav/README.md) | Pi160 worker: `core/`(순수 reducer), `io/`(셸), `replay/`(가짜 구현) |
| [`boards/`](boards/README.md) | AI-G C worker와 D3-G 바닥 worker |
| [`protocol/`](protocol/README.md), [`proto/`](proto/README.md) | 보드 wire 상수, protobuf 메시지와 `event_id` |
| [`nats/`](nats/README.md) | C NATS publisher(Pi160)와 consumer(서버) |
| [`recorder/`](recorder/README.md) | Bun 서버, 세션 API, SQL |
| [`ui/`](ui/README.md) | 뷰어 페이지 |
| [`deploy/`](deploy/README.md) | systemd unit과 BEV-CAM udev 규칙(`/dev/bev-cam`) |
| [`tests/`](tests/README.md) | C 외의 모든 테스트 |
| [`.claude/skills/`](.claude/skills/) | [`prove-nav-gate`](.claude/skills/prove-nav-gate/SKILL.md), [`verify-topst-nav`](.claude/skills/verify-topst-nav/SKILL.md) |
| [`signal-node/`](signal-node/README.md) | Team Athena의 Project-Athena-SignalNode에서 옮겨 온 신호등 노드: Pi 5 C 노드(`pi/`), AI-G C++ 추론 서버(`aig/`) |
| [`diagrams/`](diagrams/) | 다이어그램 소스 |
| [`spannercg.json`](spannercg.json) | SpannerCG 저장소 설정 |

## 문서

- [docs/README.md](docs/README.md): 설계 문서 목차.
- [BUILD_PLAN.md](BUILD_PLAN.md): 패키지 P0부터 P7까지, 누가 어떤 파일을 맡는지, 우선순위.
