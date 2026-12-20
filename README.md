<div align="center">

# Pathfinder

topst-mini 내비게이션을 같은 동작과 같은 스택으로 처음부터 다시 만든 프로젝트입니다.

**[설계 문서](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [빠른 시작](#빠른-시작) · [데이터 흐름](#데이터-흐름) · [저장소 구성](#저장소-구성) · [규칙](#절대-완화하지-않는-규칙) · [BUILD_PLAN](BUILD_PLAN.md)**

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
[![status: hypothetical rebuild](https://img.shields.io/badge/status-hypothetical_rebuild-8250DF?style=flat-square)](#상태)
[![branch build/2026-12-20](https://img.shields.io/badge/branch-build%2F2026--12--20-555555?style=flat-square&logo=git&logoColor=white)](BUILD_PLAN.md)
[![Design doc](https://img.shields.io/badge/design-Claude_Doc-D97757?style=flat-square&logo=claude&logoColor=white)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih)

[English](README.en.md) · **한국어**

</div>

## 개요

Pathfinder(저장소 이름 `topst-rebuild`)는 topst-mini 내비게이션을 처음부터 다시 만듭니다. Pi160은 Python, AI-G는 C(YOLOv8s), D3-G는 Python(OpenCV), Mac 쪽은 Bun과 C로 작성합니다.

설계는 한곳에만 있습니다. [Pathfinder navigation design](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) Claude Doc입니다. 설계와 규칙은 문서가 정하고, 정확한 값은 코드가 정합니다. 문서의 Overview › Lookup에서 어떤 질문을 어느 탭이 답하는지, 그 값이 코드 어디에 있는지 찾을 수 있습니다. 원래 시스템인 topst-mini는 별도의 로컬 체크아웃(`../topst-mini`)입니다. 읽기만 하고, 여기서 수정하지 않습니다.

### 상태

- 2026-12-20에 `build/2026-12-20` 브랜치에서 빌드했습니다.
- `make verify`가 통과하고, replay가 Mac에서 처음부터 끝까지 실행됩니다.
- 이 재구축은 가정에 기반합니다. 실제 장비에서는 실행하지 않습니다. 모든 장비, 카메라, 링크가 100% 동작한다고 가정하므로, 끊기거나 느려지는 일은 없습니다. 소프트웨어 오류는 여전히 처리합니다.

## 장비

| 장비 | 역할 | 언어 | 폴더 |
| --- | --- | --- | --- |
| Pi160 | 내비게이션 worker. BEV-CAM 프레임을 읽고, 각 JPEG를 두 보드에 보내고, 순수 core를 실행하고, `GET /view`와 `POST /command`를 제공하고, GridState를 발행합니다. | Python 3.13 | [`src/topst_nav/`](src/topst_nav/README.md), [`deploy/`](deploy/README.md), [`nats/publisher/`](nats/publisher/README.md) |
| AI-G | YOLOv8s로 사람을 감지합니다. 사람(class 1)만 보고합니다. | C | [`boards/aig/`](boards/aig/README.md) |
| D3-G | 바닥 worker. 각 JPEG의 바닥 영역을 답합니다. | Python (OpenCV) | [`boards/d3g/`](boards/d3g/README.md) |
| Mac mini | 레코더. Bun 프로세스 하나가 뷰어를 제공하고 NATS consumer를 띄우며, consumer는 TimescaleDB에 행을 씁니다. | TypeScript (Bun), C | [`recorder/`](recorder/README.md), [`ui/`](ui/README.md), [`nats/consumer/`](nats/consumer/README.md) |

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

  pub --> stream[("NATS JetStream<br/>stream CROSSWALK")]

  subgraph mac["Mac mini"]
    consumer["nats/consumer (C)"] --> db[("TimescaleDB")]
    consumer -->|"JSON 줄"| recorder["recorder/ (Bun)"]
    recorder -->|"127.0.0.1:8765에서 제공"| viewer["ui/ 뷰어"]
  end

  stream --> consumer
  recorder -->|"/view와 /command 프록시"| http
```

- **[`src/topst_nav/core`](src/topst_nav/core/README.md)**: 순수 reducer. `NavState`는 `step()`으로만 바뀝니다.
- **[`src/topst_nav/io`](src/topst_nav/io/README.md)**: 카메라, 보드, HTTP, NATS를 잇는 셸.
- **[`boards/aig`](boards/aig/README.md)**, **[`boards/d3g`](boards/d3g/README.md)**: 사람 감지(AI-G)와 바닥 영역(D3-G).
- **[`nats/`](nats/README.md)**: Pi160 publisher와 Mac consumer.
- **[`recorder/`](recorder/README.md)**, **[`ui/`](ui/README.md)**: Mac의 Bun 서버와 뷰어.

## 빠른 시작

```bash
make verify
```

<details>
<summary><b>도구</b></summary>

- Python 3.13은 [uv](https://docs.astral.sh/uv/)로 씁니다. 모든 개발 및 테스트 명령은 `uv run`으로 실행합니다.
- TypeScript는 [bun](https://bun.sh)으로 씁니다. Makefile은 bun이 `~/.bun/bin/bun`에 있다고 봅니다(`BUN=`으로 바꿀 수 있습니다).
- NATS 클라이언트는 nats.c 기반 C이며, protobuf-c, `protoc`, `protoc-c`가 필요합니다.
- Docker가 필요합니다. `make services-up`이 `recorder/compose.yml`로 로컬 NATS JetStream과 TimescaleDB를 띄웁니다.

</details>

<details>
<summary><b>설치</b></summary>

```bash
uv venv --python 3.13 .venv
uv pip install -r requirements-dev.txt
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
| `make replay` | 가짜 카메라와 가짜 보드로 이 Mac에서 Pi160 worker를 실행합니다. 기본값은 `PORT=8766`, `SCENARIO=clear`입니다. |
| `make services-up` | Docker에서 NATS JetStream과 TimescaleDB를 띄웁니다. |
| `make services-down` | 그 서비스를 내립니다. |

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

모든 폴더에 한국어 README(`README.md`, 기본)와 영어 README(`README.en.md`)가 있습니다. 각 README는 폴더에 담긴 것, 그 폴더를 맡은 패키지, 그 폴더를 정의하는 문서 탭, 그 폴더를 검사하는 명령을 적습니다.

| 폴더 | 내용 |
| --- | --- |
| [`src/topst_nav/`](src/topst_nav/README.md) | Pi160 worker: `core/`(순수 reducer), `io/`(셸), `replay/`(가짜 구현) |
| [`boards/`](boards/README.md) | AI-G C worker와 D3-G 바닥 worker |
| [`protocol/`](protocol/README.md), [`proto/`](proto/README.md) | 보드 wire 상수, protobuf 메시지와 `event_id` |
| [`nats/`](nats/README.md) | C NATS publisher(Pi160)와 consumer(Mac) |
| [`recorder/`](recorder/README.md) | Bun 서버, 세션 API, SQL |
| [`ui/`](ui/README.md) | 뷰어 페이지 |
| [`deploy/`](deploy/README.md) | systemd unit |
| [`tests/`](tests/README.md) | C 외의 모든 테스트 |
| [`.claude/skills/`](.claude/skills/) | [`prove-nav-gate`](.claude/skills/prove-nav-gate/SKILL.md), [`verify-topst-nav`](.claude/skills/verify-topst-nav/SKILL.md) |
| [`diagrams/`](diagrams/) | 다이어그램 소스 |

## 절대 완화하지 않는 규칙

- BEV-CAM만 씁니다. 로버의 전면 카메라는 절대 켜거나, 스트리밍하거나, 쓰지 않습니다.
- `path: []`와 `motion_clearance: null`을 유지합니다. 어떤 것도 로버 움직임을 명령하지 않습니다.
- 각 탐색은 같은 JPEG에서 나온 D3-G 영역을 모두 씁니다. AI-G는 사람만 보고하고 장애물을 추가하지 않습니다. D3-G 목록이 비면 탐색을 막습니다. 이전 레이아웃으로 대신하지 않습니다.
- 빈 바닥 기준(empty-floor reference)은 보정 자료이지 레이아웃이 아닙니다. 장애물을 더하거나 프레임을 거부할 수는 있지만, 공간을 비어 있다고 표시하지는 않습니다.
- 신호등 판독은 어떤 내비게이션 결정에도 영향을 주지 않습니다.
- 사람, 오래된 입력, 빠지거나 잘못된 응답이 있으면 경로를 숨깁니다. 경로는 사람이 없는 새 쌍이 세 번 연속으로 들어온 뒤 다시 보입니다.
- 모든 내비게이션 상태는 `NavState`에 있고 `step()`으로만 바뀝니다. `core/`는 순수합니다. I/O도, 시계 읽기도 없습니다.

## 문서

- [Pathfinder navigation design](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih): 명세이며 Claude Doc입니다. 설계와 규칙을 정합니다.
- [BUILD_PLAN.md](BUILD_PLAN.md): 패키지 P0부터 P7까지, 누가 어떤 파일을 맡는지, 우선순위.
- [CLAUDE.md](CLAUDE.md): 에이전트용 규칙.
