<div align="center">

# Pathfinder

A from-scratch rebuild of topst-mini navigation, with the same behavior and stack.

**[Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) · [Quick start](#quick-start) · [Data flow](#data-flow) · [Repository map](#repository-map) · [Rules](#rules-that-never-relax) · [BUILD_PLAN](BUILD_PLAN.md)**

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
[![status: hypothetical rebuild](https://img.shields.io/badge/status-hypothetical_rebuild-8250DF?style=flat-square)](#status)
[![branch build/2026-12-20](https://img.shields.io/badge/branch-build%2F2026--12--20-555555?style=flat-square&logo=git&logoColor=white)](BUILD_PLAN.md)
[![Design doc](https://img.shields.io/badge/design-Claude_Doc-D97757?style=flat-square&logo=claude&logoColor=white)](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih)

**English** · [한국어](README.md)

</div>

## Overview

Pathfinder (repository `topst-rebuild`) rebuilds topst-mini navigation from scratch: Python on Pi160, C on AI-G (YOLOv8s), Python on D3-G (OpenCV), and the Mac side in Bun and C.

The design lives in one place, the [Pathfinder navigation design](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) Claude Doc. The doc owns the design and the rules. The code owns the exact values. The doc's Overview › Lookup says which tab answers which question and where its values live in the code. The original system, topst-mini, is a separate local checkout (`../topst-mini`). Read it, never edit it from here.

### Status

- Built on 2026-12-20 on branch `build/2026-12-20`.
- `make verify` passes, and the replay runs end to end on the Mac.
- The rebuild is hypothetical. It never runs on the real machines. Every machine, camera and link is assumed to work 100%, so nothing drops or slows down. Software faults are still handled.

## Machines

| Machine | Role | Language | Folder |
| --- | --- | --- | --- |
| Pi160 | Navigation worker. Reads BEV-CAM frames, sends each JPEG to both boards, runs the pure core, serves `GET /view` and `POST /command`, and publishes GridState. | Python 3.13 | [`src/topst_nav/`](src/topst_nav/README.en.md), [`deploy/`](deploy/README.en.md), [`nats/publisher/`](nats/publisher/README.en.md) |
| AI-G | Person detection with YOLOv8s. Reports people (class 1) only. | C | [`boards/aig/`](boards/aig/README.en.md) |
| D3-G | Floor worker. Replies with the floor regions of each JPEG. | Python (OpenCV) | [`boards/d3g/`](boards/d3g/README.en.md) |
| Mac mini | Recorder. One Bun process serves the viewer and spawns the NATS consumer, which writes rows to TimescaleDB. | TypeScript (Bun), C | [`recorder/`](recorder/README.en.md), [`ui/`](ui/README.en.md), [`nats/consumer/`](nats/consumer/README.en.md) |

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

  pub --> stream[("NATS JetStream<br/>stream CROSSWALK")]

  subgraph mac["Mac mini"]
    consumer["nats/consumer (C)"] --> db[("TimescaleDB")]
    consumer -->|"JSON lines"| recorder["recorder/ (Bun)"]
    recorder -->|"serves 127.0.0.1:8765"| viewer["ui/ viewer"]
  end

  stream --> consumer
  recorder -->|"proxies /view and /command"| http
```

- **[`src/topst_nav/core`](src/topst_nav/core/README.en.md)**: the pure reducer. `NavState` changes only through `step()`.
- **[`src/topst_nav/io`](src/topst_nav/io/README.en.md)**: the shell that wires up the camera, boards, HTTP and NATS.
- **[`boards/aig`](boards/aig/README.en.md)**, **[`boards/d3g`](boards/d3g/README.en.md)**: person detection (AI-G) and floor regions (D3-G).
- **[`nats/`](nats/README.en.md)**: the Pi160 publisher and the Mac consumer.
- **[`recorder/`](recorder/README.en.md)**, **[`ui/`](ui/README.en.md)**: the Bun server and viewer on the Mac.

## Quick start

```bash
make verify
```

<details>
<summary><b>Toolchain</b></summary>

- Python 3.13 through [uv](https://docs.astral.sh/uv/). Every dev and test command runs through `uv run`.
- TypeScript through [bun](https://bun.sh). The Makefile expects it at `~/.bun/bin/bun` (override with `BUN=`).
- NATS clients in C on nats.c, with protobuf-c, `protoc` and `protoc-c`.
- Docker, for the local NATS JetStream and TimescaleDB that `make services-up` starts from `recorder/compose.yml`.

</details>

<details>
<summary><b>Install</b></summary>

```bash
uv venv --python 3.13 .venv
uv pip install -r requirements-dev.txt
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
| `make replay` | Runs the Pi160 worker on this Mac with a fake camera and fake boards. The defaults are `PORT=8766` and `SCENARIO=clear`. |
| `make services-up` | Starts NATS JetStream and TimescaleDB in Docker. |
| `make services-down` | Stops them. |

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

Every folder has its own README in English and Korean (`README.md` in Korean, the default, and `README.en.md` in English). Each one names what the folder holds, the package that owns it, the doc tab that specifies it, and the command that checks it.

| Folder | Holds |
| --- | --- |
| [`src/topst_nav/`](src/topst_nav/README.en.md) | Pi160 worker: `core/` (pure reducer), `io/` (shell), `replay/` (fakes) |
| [`boards/`](boards/README.en.md) | AI-G C worker and D3-G floor worker |
| [`protocol/`](protocol/README.en.md), [`proto/`](proto/README.en.md) | Board wire constants; protobuf messages and `event_id` |
| [`nats/`](nats/README.en.md) | C NATS publisher (Pi160) and consumer (Mac) |
| [`recorder/`](recorder/README.en.md) | Bun server, session API, SQL |
| [`ui/`](ui/README.en.md) | Viewer page |
| [`deploy/`](deploy/README.en.md) | systemd unit |
| [`tests/`](tests/README.en.md) | Every non-C test |
| [`.claude/skills/`](.claude/skills/) | [`prove-nav-gate`](.claude/skills/prove-nav-gate/SKILL.md), [`verify-topst-nav`](.claude/skills/verify-topst-nav/SKILL.md) |
| [`diagrams/`](diagrams/) | Diagram sources |

## Rules that never relax

- Use BEV-CAM only. Never start, stream or use the rover's front camera.
- Keep `path: []` and `motion_clearance: null`. Nothing commands rover motion.
- Each search uses every D3-G region from the same JPEG. AI-G reports people only and never adds obstacles. An empty D3-G list blocks the search. Never substitute an earlier layout.
- The empty-floor reference is calibration, not a layout. It may add obstacles or reject a frame, never mark space as free.
- No traffic light reading ever affects a navigation decision.
- A person, a stale input, or a missing or invalid reply hides the route. It returns after three fresh, person-free pairs in a row.
- All navigation state lives in `NavState` and changes only through `step()`. `core/` is pure: no I/O, no clock reads.

## Docs

- [Pathfinder navigation design](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih): the spec, a Claude Doc. It owns the design and the rules.
- [BUILD_PLAN.md](BUILD_PLAN.md): packages P0 to P7, who owns which files, and the priority order.
- [CLAUDE.md](CLAUDE.md): rules for agents.
