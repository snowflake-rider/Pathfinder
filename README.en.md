<div align="center">

# Pathfinder

**[Docs](docs/README.md) · [Quick start](#quick-start) · [Data flow](#data-flow) · [Repository map](#repository-map) · [BUILD_PLAN](BUILD_PLAN.md)**

Check everything in one line: `make verify`

[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![uv 0.14](https://img.shields.io/badge/uv-0.14-DE5FE9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![Bun 1.4.4](https://img.shields.io/badge/Bun-1.4.4-000000?style=flat-square&logo=bun&logoColor=white)](https://bun.sh)
[![TypeScript 5](https://img.shields.io/badge/TypeScript-5-3178C6?style=flat-square&logo=typescript&logoColor=white)](tsconfig.json)
[![C nats.c 3.15](https://img.shields.io/badge/C-nats.c_3.15-A8B9CC?style=flat-square&logo=c&logoColor=white)](nats/README.en.md)
[![Protocol Buffers](https://img.shields.io/badge/Protocol_Buffers-protobuf--c_1.5.2-4285F4?style=flat-square)](proto/README.en.md)
[![OpenCV 5.1](https://img.shields.io/badge/OpenCV-5.1-5C3EE8?style=flat-square&logo=opencv&logoColor=white)](boards/d3g/README.en.md)
[![YOLOv8s](https://img.shields.io/badge/YOLOv8s-AI--G-00A86B?style=flat-square)](boards/aig/README.en.md)
[![NATS JetStream](https://img.shields.io/badge/NATS-JetStream-27AAE1?style=flat-square&logo=natsdotio&logoColor=white)](nats/README.en.md)
[![TimescaleDB](https://img.shields.io/badge/TimescaleDB-recorder-FDB515?style=flat-square&logo=timescale&logoColor=white)](recorder/README.en.md)

[![make verify: passing](https://img.shields.io/badge/make_verify-passing-2EA043?style=flat-square)](Makefile)

**English** · [한국어](README.md)

</div>

## Overview

Pathfinder (repository `topst-rebuild`) is navigation that finds a route from BEV-CAM frames. Six machines share the work. Pi160 runs the navigation, AI-G detects people, and D3-G replies with floor regions. On the traffic-light side, Pi173 reads the pedestrian signal's color and remaining seconds, and its own AI-G detects the signal. The Server records the results and serves the viewer. Pi160 runs Python, AI-G runs C (YOLOv8s), D3-G runs Python (OpenCV), Pi173 runs C, its AI-G runs C++, and the Server runs Bun (TypeScript) and C. Navigation never reads the traffic-light readings.

The design lives in [`docs/`](docs/README.md).

## Machines

| Machine | Role | Language | Folder |
| --- | --- | --- | --- |
| Pi160 | Navigation worker. Runs as the `topst` systemd unit, reads BEV-CAM frames from `/dev/bev-cam`, sends each JPEG to both boards, runs the pure core, serves `GET /view` and `POST /command`, and publishes GridState. | Python 3.13 | [`src/topst_nav/`](src/topst_nav/README.en.md), [`deploy/`](deploy/README.en.md), [`nats/publisher/`](nats/publisher/README.en.md) |
| AI-G | Person detection with YOLOv8s. Reports people (class 1) only. | C | [`boards/aig/`](boards/aig/README.en.md) |
| D3-G | Floor worker. Replies with the floor regions of each JPEG. | Python (OpenCV) | [`boards/d3g/`](boards/d3g/README.en.md) |
| Pi173 | Traffic-light node (Raspberry Pi 5). Sends webcam frames to its own AI-G, reads the 7-segment remaining seconds, stabilizes them, and publishes `SignalState` (every frame) and `Heartbeat` (every second) to the Server's NATS. | C | [`signal-node/pi/`](signal-node/README.md) |
| AI-G (Pi173) | Traffic-light inference server. Wired directly to Pi173 (TCP :9000), it finds red and green signals and the digit window with YOLO. Backends: `npu`, `onnx`, `mock`. | C++ | [`signal-node/aig/`](signal-node/README.md) |
| Server | Recorder. One Bun process serves the viewer and spawns the NATS consumer, which writes rows to TimescaleDB. | TypeScript (Bun), C | [`recorder/`](recorder/README.en.md), [`ui/`](ui/README.en.md), [`nats/consumer/`](nats/consumer/README.en.md) |

## Data flow

```mermaid
flowchart LR
  cam["BEV-CAM<br/>MJPEG"] --> capture

  subgraph pi160["Pi160 · src/topst_nav"]
    capture["io/capture"] -->|"frame"| core["core step()<br/>NavState"]
    core -->|"JPEG to both boards"| boards_io["io/boards"]
    boards_io -->|"replies"| core
    core -->|"ViewState"| http["io/http<br/>GET /view, POST /command"]
    core -->|"GridState"| nats_io["io/nats"]
    nats_io -->|"stdin"| pub["nats/publisher (C)"]
  end

  boards_io <-->|"JPEG, JSON reply"| aig["AI-G · boards/aig<br/>YOLOv8s, people only"]
  boards_io <-->|"JPEG, JSON reply"| d3g["D3-G · boards/d3g<br/>floor regions"]

  webcam["Webcam<br/>pedestrian signal"] --> hh

  subgraph pi173["Pi173 · signal-node/pi"]
    hh["hh_node<br/>7-segment reading, stabilizer"]
  end

  hh <-->|"RGB frames, detections (TCP :9000)"| sig_aig["AI-G · signal-node/aig<br/>YOLO, signal and digits"]

  pub --> stream[("NATS JetStream<br/>stream CROSSWALK")]
  hh -->|"SignalState"| stream

  subgraph mac["Server"]
    consumer["nats/consumer (C)"] --> db[("TimescaleDB")]
    consumer -->|"JSON lines"| recorder["recorder/ (Bun)"]
    recorder -->|"serves 127.0.0.1:8765"| viewer["ui/ viewer"]
  end

  stream --> consumer
  hh -.->|"Heartbeat (core NATS, not stored)"| consumer
  recorder -->|"proxies /view and /command"| http
```

- **[`src/topst_nav/core`](src/topst_nav/core/README.en.md)**: the pure reducer. `NavState` changes only through `step()`.
- **[`src/topst_nav/io`](src/topst_nav/io/README.en.md)**: the shell that wires up the camera, boards, HTTP and NATS.
- **[`boards/aig`](boards/aig/README.en.md)**, **[`boards/d3g`](boards/d3g/README.en.md)**: person detection (AI-G) and floor regions (D3-G).
- **[`nats/`](nats/README.en.md)**: the Pi160 publisher and the Server consumer.
- **[`recorder/`](recorder/README.en.md)**, **[`ui/`](ui/README.en.md)**: the Bun recorder and viewer on the Server.
- **[`signal-node/`](signal-node/README.md)**: the traffic-light node on Pi173 and its AI-G. It publishes `SignalState` and `Heartbeat` to the Server's NATS. Navigation never reads it ([`docs/traffic.md`](docs/traffic.md)).

## Quick start

```bash
make verify
```

<details>
<summary><b>Toolchain</b></summary>

- Python 3.13 through [uv](https://docs.astral.sh/uv/). Every dev and test command runs through `uv run`. `uv.lock` pins every package; `requirements.txt` and `requirements-dev.txt` are `uv export`s of it.
- TypeScript through [bun](https://bun.sh). The Makefile expects it at `~/.bun/bin/bun` (override with `BUN=`).
- NATS clients in C on nats.c, with protobuf-c, `protoc` and `protoc-c`.
- Docker, for the local NATS JetStream and TimescaleDB that `make services-up` starts from `recorder/compose.yml`.

</details>

<details>
<summary><b>Install</b></summary>

```bash
uv sync --locked --python 3.13
bun install
```

</details>

### Check and run

| Command | What it does |
| --- | --- |
| `make verify` | Runs everything: `verify-nav`, then `verify-mac`. |
| `make verify-nav` | Runs the Python tests, `make -C boards/aig test`, and the gate model on the real core. |
| `make verify-mac` | Starts the services, then runs `make -C nats test` and `bun test tests/recorder tests/server tests/ui`. |
| `make proto` | Regenerates the Python and C code from `proto/crosswalk.proto`. |
| `make replay` | Runs the Pi160 worker on this computer with a fake camera and fake boards. The defaults are `PORT=8766` and `SCENARIO=clear`. |
| `make services-up` | Starts NATS JetStream and TimescaleDB in Docker. |
| `make services-down` | Stops them. |
| `cmake -S signal-node/pi -B signal-node/pi/build -DBUILD_NODE=OFF && cmake --build signal-node/pi/build && signal-node/pi/build/hh_tests` | Runs signal-node's hardware-free unit tests (7-segment reading and the stabilizer). `make verify` does not build signal-node. |

<details>
<summary><b>Run the replay and the viewer</b></summary>

Run a replay and read its view:

```bash
make replay SCENARIO=clear
curl -s 127.0.0.1:8766/view
```

The scenarios are `clear`, `wall`, `person`, `crc_bad`, `no_reference`, `empty`, `board_timeout`, `capture_end` and `stall` ([`scenarios.py`](src/topst_nav/replay/scenarios.py)).

Open the viewer against the replay:

```bash
make services-up
TOPST_PI_URL=http://127.0.0.1:8766 bun recorder/main.ts
```

Then open `http://127.0.0.1:8765`.

</details>

## Repository map

Every folder has its own README in English and Korean (`README.md` in Korean, the default, and `README.en.md` in English), except `signal-node/`, which keeps its original Korean README. Each one names what the folder holds, the package that owns it, the doc that specifies it, and the command that checks it.

| Folder | Holds |
| --- | --- |
| [`docs/`](docs/README.md) | Design docs |
| [`src/topst_nav/`](src/topst_nav/README.en.md) | Pi160 worker: `core/` (pure reducer), `io/` (shell), `replay/` (fakes) |
| [`boards/`](boards/README.en.md) | AI-G C worker and D3-G floor worker |
| [`protocol/`](protocol/README.en.md), [`proto/`](proto/README.en.md) | Board wire constants; protobuf messages and `event_id` |
| [`nats/`](nats/README.en.md) | C NATS publisher (Pi160) and consumer (Server) |
| [`recorder/`](recorder/README.en.md) | Bun server, session API, SQL |
| [`ui/`](ui/README.en.md) | Viewer page |
| [`deploy/`](deploy/README.en.md) | systemd unit and the BEV-CAM udev rule (`/dev/bev-cam`) |
| [`tests/`](tests/README.en.md) | Every non-C test |
| [`.claude/skills/`](.claude/skills/) | [`prove-nav-gate`](.claude/skills/prove-nav-gate/SKILL.md), [`verify-topst-nav`](.claude/skills/verify-topst-nav/SKILL.md) |
| [`signal-node/`](signal-node/README.md) | Traffic-light node from Team Athena's Project-Athena-SignalNode: Pi 5 C node (`pi/`), AI-G C++ inference server (`aig/`) |
| [`diagrams/`](diagrams/) | Diagram sources |
| [`spannercg.json`](spannercg.json) | SpannerCG repo config |

## Docs

- [docs/README.md](docs/README.md): index of the design docs.
- [BUILD_PLAN.md](BUILD_PLAN.md): packages P0 to P7, who owns which files, and the priority order.
