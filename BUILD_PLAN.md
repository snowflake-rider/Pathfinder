# topst-rebuild build plan (2026-12-20)

Goal: ship the rebuild today. The bar is `make verify` green plus a replay run end to end on this Mac. Nothing runs on the real machines and nothing commands rover motion. The design doc is the spec. This file only splits the work.

## How the work runs

- P0 runs alone first (about 1.5 h). Then P1 to P7 run at the same time (2.5 to 4 h each). Merge and final verify run last (about 1 h).
- Everything happens in one working tree on branch `build/2026-12-20`. Every file has exactly one owner. Packages never commit. The coordinator reviews each package and commits it as one commit.
- Only P0, and later the coordinator, write `pyproject.toml`, `requirements*.txt`, `package.json`, `bun.lock`, `Makefile`, `.venv/` and `node_modules/`. A package that needs a new dependency reports it and installs nothing.
- Each stub P0 writes carries `# OWNER: Pn`. After P0, that file belongs to Pn alone.
- **No two packages write the same path, and no package waits for another.** Every shared name (types, wire formats, framing, JSON shapes, SQL schema) is fixed by P0 before the fan-out. A package that calls a function another package owns tests against its own fake, inside its own test files (P1 fakes `plan`/`draw`, P4 fakes `step`, P6 fakes the consumer and `SessionApi`), and meets the real one only at merge. A package that finds a contract gap reports it to the coordinator and keeps going on its fake; it never edits another package's file.
- If time runs short, finish navigation first (P1 to P4, P7) and the Mac side second (P5, P6). Verification › Build order says steps 7 to 11 never block steps 1 to 6.
- Agents are `pstack:poteto-agent` on opus at xhigh effort, from the feature line of `~/.claude/rules/pstack-models.md`. The final verify runs on opus at high effort. Each brief starts with the `worker.md` line and names its package table below.

## Toolchain on this Mac (checked 2026-12-20)

**Toolchain rule (user, 2026-12-20):** Python through **uv**, TypeScript through **bun**, NATS clients in **C** (nats.c), both the Pi160 publisher and the Mac consumer.

| Tool | State | Use |
| --- | --- | --- |
| uv | 0.14.0 installed; Python 3.13.18 installed by uv | `uv python install 3.13`, `uv venv --python 3.13 .venv`, `uv pip install -r requirements-dev.txt`; every dev and test command runs through `uv run` (real 3.13, the Pi target); systemd runs the venv python -I directly |
| numpy, opencv, pytest, hypothesis, protobuf | not installed | P0 installs them with uv |
| bun | 1.4.4 at `~/.bun/bin/bun`; cache holds `@moq/*` 0.22 | server, session API, ui; `bun install`, `bun test`, `bun x tsc`, `Bun.sql` for Postgres |
| nats.c (`cnats`), protobuf-c, libpq | 3.15.0, 1.5.2, 19.0 installed (libpq is keg-only: `-I/opt/homebrew/opt/libpq/include -L/opt/homebrew/opt/libpq/lib`) | `nats/` C publisher and consumer; `protoc-c` for the C proto code |
| gcc | Apple clang 21, arm64 | AI-G C worker and its tests |
| libjpeg-turbo | Homebrew | JPEG decode in the AI-G worker |
| Docker | 29.8.2, linux/aarch64; local images `nats:latest`, `timescale/timescaledb` (untagged), `python:3.11-slim` | NATS JetStream and TimescaleDB for P5 and P6 |
| psql, postgres, nats-server | missing | use the containers |
| ffmpeg | missing | io/capture tested on recorded MJPEG bytes; replay never starts it |
| moq-relay | missing; cargo present | not needed for replay |
| protoc, protoc-c | installed with protobuf-c | `make proto` generates the Python and C code; TypeScript decodes no proto (it reads the consumer's JSON lines) |
| systemctl | missing (macOS) | unit file checked as text; kill tests out of scope |
| topst-mini `grid-navigation/.venv` | Python 3.11, numpy 2.4.6, opencv-python 5.1.0.95 | parity fixtures, run read-only with `-B` |

## P0: contracts and skeleton (runs first, alone)

The doc leaves some names open. P0 fixes the values below and the coordinator records them in the Viewer and Boards tabs once the text-fix agents finish.

- **Board request.** An 8-byte header `!II` holds `seq` (u32, big-endian) and the length (u32, big-endian), then the JPEG follows. The length must satisfy 0 < length <= `MAX_JPEG` = 1 << 20. This is the topst-mini format (`live/d3_worker.py:38`, `topst/phase1_worker.c:95`). `crc` is `zlib.crc32` of the JPEG.
- **AI-G reply.** One JSON line, as `phase1_worker.c:110-115` prints it: `{"seq","crc","prep","npu","post","work","boxes":[[cls,score,x1,y1,x2,y2],...]}`. Classes are one-based, `PERSON_CLASS` = 1, at most 100 boxes. The C side keeps class 1 only.
- **D3-G reply.** One JSON line `{"seq","crc","reject":null|"NO_REFERENCE","frame_regions":[[x1,y1,x2,y2]],"reference_regions":[...]}`. Coordinates are inclusive ints in 640×480, at most 220 per list.
- **Ports.** The board port is 37482 (topst-mini `camera/aig_relay.py:16`). Pi160 HTTP uses 8765. Replay HTTP uses 8766, because 8765 is Bun's on the Mac.
- **Pi160 command.** `POST /command {"kind":"restart"}` returns 200 `{"result":"ok"}`. Any other body gets 400 `{"result":"rejected","reason":"BAD_COMMAND"}` from io/http and never reaches `step()`.
- **Floor reference file.** It lives at `/var/lib/topst-nav/floor-reference.bin`, holding the bytes of `FloorReference.to_bytes()`. Replay generates its own.
- **NATS.** Both clients are C on nats.c: `nats/publisher/` (Pi160 child, GridState on stdin as 4-byte BE length + bytes) and `nats/consumer/` (Mac, child of Bun, SignalState and Heartbeat to Bun as JSON lines on stdout). Stream `CROSSWALK` takes subjects `crosswalk.*.*.state`, and `Nats-Msg-Id` = `event_id`.
- **Replay scenarios** (`--scenario`): `clear`, `wall`, `person`, `crc_bad`, `no_reference`, `empty`, `board_timeout`, `capture_end`, `stall`.
- **ViewState JSON**, from `ViewState.to_json()` and served on `GET /view`. `reason` is null when the route shows. Otherwise it is one of `person`, `stale`, `missing_reply`, `rejected`, `gate_closed`, `no_path`, `recalibrate`.

```json
{"session_id":"<32 lowercase hex>","capture":"STARTING|LIVE","seq":null,"route_visible":false,
 "route_status":"UNKNOWN|HIDDEN|NO_PATH|READY","reason":"gate_closed","person":"UNKNOWN|NONE|SEEN",
 "obstacle_count":null,"route_points":[],"rejects":{"CRC_MISMATCH":0},"path":[],"motion_clearance":null}
```

| Contract | Path | Defined by tab |
| --- | --- | --- |
| Core types (`SessionId`, `FrameKey`, `Frame`, `Reject`/`RejectReason`, `Box`, `Rect`, `AigReply`, `D3Reply`, `Pair`, `Gate`, `GridPoint`, `Route`/`NoRoute`, `Observation`, `RenderedFrame`, `FloorReference`/`FloorResult`, `Capture`, `Inflight`, `Planned`, `Drawn`, `NavState`, every Event and Effect, `Restart`, `ViewState`) with stub functions | `src/topst_nav/core/{ids,frame,replies,gate,grid,plan,floor,state}.py` | Pi160 › Core |
| Budgets, complete with `validate()` | `src/topst_nav/core/budgets.py` | Pi160 › Core |
| Wire constants | `protocol/topst_protocol.h`, `src/topst_nav/core/protocol.py` | Boards, Pi160 › Core |
| Wire golden bytes (AI-G request and reply; D3-G ok, `NO_REFERENCE`, bad schema) | `tests/fixtures/wire/` | Boards, Verification › Protocol and schema |
| ViewState examples (STARTING, LIVE ready, person, recalibrate) | `tests/fixtures/view/*.json` | Viewer, Pi160 › Core |
| Proto (GridState; SignalState and Heartbeat copied from signal-node `f6eebca`) and generated code | `proto/crosswalk.proto`, `src/topst_nav/proto/crosswalk_pb2.py`, `nats/gen/crosswalk.pb-c.{c,h}` | Mac mini › Protobuf plan |
| NATS process contracts: publisher stdin framing (4-byte BE length, then GridState bytes), queue size 3600, exit statuses | `nats/include/topst_nats.h` | Mac mini › NATS path |
| `event_id(node_id, id, frame_seq)` = uuid5 | `proto/event_id.py` | Mac mini › NATS path |
| SQL schema (sessions, event_ids, detections, traffic, grants, `experiment.timeline`); no functions | `recorder/schema.sql` | Mac mini › Recorder; topst-mini `database/schema.sql:27-66` |
| TS contracts (ViewState, Command, `SessionOutcome`, `SessionApi`, and `ConsumerLine`: the JSON line `nats/consumer/` writes for each SignalState and Heartbeat, with `received_at`) | `recorder/contracts.ts` | Viewer, Mac mini › Recorder |
| Scenario names | `src/topst_nav/replay/scenarios.py` | this plan |
| Shared test setup and the contract tests | `tests/conftest.py`, `tests/test_contracts.py`, every `__init__.py` | this plan |
| Build skeleton | `pyproject.toml`, `requirements.txt` (Pi160 3.13 pins incl. `moq-rs==0.22.0`), `requirements-dev.txt`, `Makefile`, `package.json`, `tsconfig.json`, `.gitignore` | Verification › Build order step 1 |

| P0 | |
| --- | --- |
| Reads | Pi160 › Core (types), Boards, Viewer, Mac mini › Protobuf plan, NATS path, Recorder, Verification › Protocol and schema; topst-mini `phase1_worker.c`, `d3_worker.py`, `database/schema.sql` |
| Must not touch | any function body owned by P1 to P3 beyond a `raise NotImplementedError` stub |
| Verify | `make proto && uv run pytest -q tests/test_contracts.py && bun x tsc --noEmit -p .` (header vs `protocol.py` incl. `PERSON_CLASS` and D3-G reject codes; `topst_nats.h` framing vs `io/nats` constants; event_id golden; `Budgets.validate()`; each view fixture's keys equal `ViewState` fields with `path: []`, `motion_clearance: null`) |
| Size | about 700 lines plus generated code; 1.5 h |

`Makefile` targets P0 writes, in final form:

- `verify` runs `verify-nav` and then `verify-mac`.
- `verify-nav` runs `pytest tests` (core, io, parity, boards, e2e, traffic, contracts), `make -C boards/aig test`, and the gate model on the real core.
- `verify-mac` runs `services-up` and then `bun test tests/recorder tests/server tests/ui`.
- `replay` runs `$(PY) -I -m topst_nav replay --port $(PORT) --scenario $(SCENARIO)`, with defaults 8766 and `clear`.
- Also `proto`, `services-up` and `services-down`.

## Priority

Navigation first, the Mac side second. When time runs short, cut from the bottom of this list; never start a lower tier by taking time from a higher one.

| Tier | Package | Why it is here | If time runs short |
| --- | --- | --- | --- |
| 0 | P0 contracts | Everything else builds against its names. Runs alone. | Never cut |
| 1 | P1 core reducer and gate proof | Longest package (4 h) and the critical path; the gate model must pass on the real core | Never cut |
| 1 | P4 worker shell and replay | Without it nothing runs end to end on this Mac | Cut `io/video` (MoQ) to a stub; replay never imports `moq` |
| 1 | P2 planner and draw | `step()` plans and draws; no route without it | Keep parity rows for walls and NAV-07/08; drop the rest to named gaps |
| 1 | P3 boards and floor | Closes Review proofs 2 and 3; D3-G is the only obstacle source | Keep `floor.py` and the AI-G filter; the D3-G zipapp build can slip |
| 2 | P7 harness | Proves tiers 0 and 1 together: e2e replay and the verify-topst-nav rewrite | Keep `tests/e2e` for clear, person, no_reference, crc_bad, stall; the skill rewrite can slip |
| 3 | P5 NATS in C and database | Recording only; navigation never waits on it | Keep the publisher and the consumer's message-to-row; `experiment.bind` race tests can slip |
| 4 | P6 Bun server and viewer | The page; replay is checkable with `curl /view` without it | Keep `/view` proxy and `POST /command`; badge and mock light slip first |

All tier 1 to 4 packages still start together after P0. The tiers say what to finish, review and merge first, and what to cut.

## Parallel packages

### P1: core reducer and gate proof

| | |
| --- | --- |
| Owns | `src/topst_nav/core/state.py` (`step`, `init`, `route_visible`, `view`), `core/gate.py`, `core/replies.py` (`parse_aig`, `parse_d3`, `has_person`), `core/frame.py` (`decode_strict`); `tests/core/test_tables.py`, `test_gate_props.py`, `test_commands_props.py`, `test_replies.py`, `test_purity.py`; `.claude/skills/prove-nav-gate/model/impl_core.py` and that skill's `SKILL.md` coverage record |
| Reads | Pi160 › Core (all rules); Verification › Reducer tables, Gate model, Property tests (gate, commands), Software faults › Board replies, Session identity, Liveness, Pure core; topst-mini `issues/` for bug names |
| Must not touch | `core/plan.py`, `grid.py`, `floor.py`, `protocol.py`, `budgets.py`, `ids.py`; `check.py` and `design_core.py` |
| Verify | `uv run pytest -q tests/core/test_tables.py tests/core/test_gate_props.py tests/core/test_commands_props.py tests/core/test_replies.py tests/core/test_purity.py`; `uv run python -I .claude/skills/prove-nav-gate/model/check.py --impl impl_core --mutants` exits 0; one rule broken by hand in a scratch copy is caught |
| Size | about 600 lines of code and 700 of tests; 4 h; critical path |

Tables assert `shown.route == plan(observe(pair))`, not geometry, so P2's planner can land later without breaking them. `test_parse` reads P0's golden bytes.

### P2: planner and render

| | |
| --- | --- |
| Owns | `core/plan.py` (`observe`, `plan`, `draw`), `core/grid.py` (`to_points`); `tests/core/test_plan_props.py`, `tests/core/test_draw.py`; `tests/parity/test_planner_parity.py`, `tests/parity/gen_planner_expected.py`, `tests/parity/fixtures/planner/` |
| Reads | Pi160 › Core (plan, grid, Plan and draw), Worker › Rendering, Verification › Property tests (planner), Parity; topst-mini `planning/crossing.py`, `planning/search.py`, `live/render.py`, `live/replay.py` |
| Must not touch | `state.py`, `gate.py`, `floor.py`, anything outside its files |
| Verify | `uv run pytest -q tests/core/test_plan_props.py tests/core/test_draw.py tests/parity/test_planner_parity.py`. Routes match topst-mini on its synthetic layouts, or each difference is a named row in the test. Expected data comes from `PYTHONDONTWRITEBYTECODE=1 <topst-mini>/grid-navigation/.venv/bin/python -B tests/parity/gen_planner_expected.py` |
| Size | about 500 lines of code and 300 of tests; 3 h |

### P3: boards (floor detection, D3-G worker, AI-G C worker)

| | |
| --- | --- |
| Owns | `core/floor.py` (`observe_floor`, `calibrate`, `FloorReference.to_bytes`/`from_bytes`); `boards/d3g/` (worker, `__main__.py`, `build_zipapp.py`); `boards/aig/` (`aig_worker.c`, `detector.h`, `detector_stub.c`, `detector_npu.c`, `Makefile`, `tests/test_filter.c`, `tests/test_golden.c`); `tests/core/test_floor_ref.py`, `tests/core/test_floor_props.py`, `tests/parity/test_floor_parity.py`, `tests/parity/gen_floor_expected.py`, `tests/parity/fixtures/floor/`, `tests/boards/` |
| Reads | Boards, Boards › Floor detection, Verification › Floor detection, Protocol and schema; topst-mini `live/floor.py`, `live/d3_worker.py`, `topst/phase1_worker.c`, `issues/nav-07-tilt.md`, `live/replay.py` `scene()` |
| Must not touch | `protocol.py` and `topst_protocol.h` (report a needed change instead), `state.py`, `src/topst_nav/io/` |
| Verify | `uv run pytest -q tests/core/test_floor_ref.py tests/core/test_floor_props.py tests/parity/test_floor_parity.py tests/boards` (NAV-01/04/05 walls kept; NAV-07 and NAV-08's 12 layouts get no route; frame 3's 36×44 box kept; calibration refusals; `NO_REFERENCE`). Then `make -C boards/aig test`: a mixed-class result gives exactly the class-1 boxes, and the output equals `tests/fixtures/wire/aig_reply_golden.jsonl` with zeroed timings. `detector_npu.c` compiles only on the board |
| Size | about 600 lines of Python, 300 of C, plus tests; 4 h. Closes Review proofs 2 and 3. If it runs long, hand `boards/aig/` to a second agent |

### P4: worker shell, replay and service unit

| | |
| --- | --- |
| Owns | `src/topst_nav/io/{capture,boards,http,runtime,video,nats,notify}.py`, `src/topst_nav/replay/{camera,boards,video,nats,run}.py` (fake camera, fake boards, null video sink, fake NATS publisher that records the stdin frames, and the replay runner; `scenarios.py` is P0's), `src/topst_nav/cli.py`, `src/topst_nav/__main__.py`, `deploy/topst-nav.service`, `tests/io/` |
| Reads | Pi160, Pi160 › Worker, Pi160 › Service, Verification › Software faults, Liveness, NATS publisher, BEV-CAM only, View poll (access rule); Mac mini › NATS path (publisher side), Protobuf plan (GridState mapping) |
| Must not touch | `core/` (it only calls it), `boards/`, `nats/`, `replay/scenarios.py`, `tests/e2e/`, `recorder/` |
| Verify | `uv run pytest -q tests/io`: MJPEG split, board framing over loopback, the HTTP source filter (loopback allowed, others refused), `NOTIFY_SOCKET` writes, io/nats writing length-prefixed GridState to the publisher's stdin, LIVE only and only for a new seq, closing stdin on Exit, Exit status 0 and 1, the one-frame video slot, unit settings as text, BEV-CAM only. Then `make replay &` and `curl -s 127.0.0.1:8766/view` show LIVE, a rising `seq` and the route after 3 pairs |
| Size | about 900 lines of code and 500 of tests; 4 h |

`io/video` imports `moq` only with `--video URL`. The `io/nats` publisher starts only with `--nats URL`. Replay fakes answer through the same io interfaces, with no TCP. `topst calibrate` calls `core.floor.calibrate` on 30 frames from io/capture.

### P5: NATS in C (publisher and consumer) and database

- `nats/publisher/` (C, nats.c + protobuf-c): a child process of the Pi160 worker. `io/nats` writes length-prefixed GridState bytes to its stdin. The C side holds the `deque(maxlen=3600)`, publishes to JetStream with `Nats-Msg-Id` = `event_id`, and on stdin EOF flushes with acks and exits. `WatchdogSec` still bounds the drain.
- `nats/consumer/` (C, nats.c + protobuf-c + libpq): the Mac recorder consumer. It reads `CROSSWALK` and core `hb.>` as user `recorder`, writes rows, acks after save, and terminates on SQLSTATE class 23.
- `bind(session_id)` moves into SQL as `experiment.bind(session text)`, so the C consumer and the Bun session API call one function.

| | |
| --- | --- |
| Owns | `nats/publisher/`, `nats/consumer/`, `nats/Makefile`, `nats/tests/`, `recorder/bind.sql` (`experiment.bind`, applied after `schema.sql`), `recorder/compose.yml` (the local `nats -js` and `timescale/timescaledb` images), `tests/recorder/` |
| Reads | Mac mini, Mac mini › Recorder, NATS path, Protobuf plan, Traffic side, Verification › Recorder, NATS publisher; topst-mini `database/schema.sql`, `database/events.ts:39-42`, `database/session.ts`, `messaging/nats/` |
| Must not touch | `recorder/schema.sql`, `recorder/contracts.ts`, `nats/gen/`, `nats/include/` (all P0's; report changes), `recorder/session.ts`, `recorder/http.ts`, `recorder/main.ts`, `ui/`, `src/` |
| Verify | `make services-up && bun test tests/recorder`: the eight Recorder cases (crash, backlog, named Restart, boot with no tab, Restart in the gap, unknowns to NULL, no old checks, route points). Also message-to-row for each proto message, `remaining_s` -1 becoming NULL `remaining_seconds`, UNKNOWN becoming NULL `confidence`, `frame_seq` back at 0 stored, each `event_id` once, and the timeline join on `received_at` in `[started_at, ended_at)` |
| Size | about 700 lines of C, 150 of SQL and 500 of tests; 3.5 h |

### P6: Bun server and viewer page

| | |
| --- | --- |
| Owns | `recorder/session.ts` (session API, calls `experiment.bind`), `recorder/main.ts` (one Bun process that starts the server and spawns `nats/consumer`), `recorder/http.ts` (serves `ui/` on 127.0.0.1:8765, proxies `GET /view` and `POST /command` to `TOPST_PI_URL`, origin check, session API route, latest SignalState and Heartbeat, mock light), `ui/index.html`, `ui/app.ts` (`render(view)`), `ui/style.css`, `tests/server/`, `tests/ui/` |
| Reads | Viewer, Mac mini, Pi160 › Worker (HTTP, Browser path), Verification › View poll, Commands, Traffic side (badge, mock light) |
| Must not touch | `nats/`, `recorder/schema.sql`, `recorder/bind.sql`, `recorder/compose.yml`, `recorder/contracts.ts` (imports only); tests use a fake `SessionApi` and a fake consumer that prints `ConsumerLine`s |
| Verify | `bun test tests/server tests/ui`: Restart offered in every capture state and on reload; video hidden outside LIVE; RESTARTING with no reply; badge grey after 2 s; `BAD_ORIGIN` refused. Then `TOPST_PI_URL=http://127.0.0.1:8766 bun recorder/main.ts` against `make replay` |
| Size | about 500 lines and 300 of tests; 3 h |

### P7: verification harness

| | |
| --- | --- |
| Owns | `tests/e2e/` (drives `python -m topst_nav replay` as a subprocess over HTTP), `tests/traffic/test_isolation.py`, `.claude/skills/verify-topst-nav/{SKILL.md,verify.sh,features/}` |
| Reads | Verification (all), Viewer (ViewState), CLAUDE.md tab |
| Must not touch | `src/`, `boards/`, `nats/`, `recorder/`, `ui/`, every other `tests/` folder |
| Verify | `bash -n verify.sh` and `uv run pytest -q tests/traffic` now; e2e and `verify.sh launch` once P4 lands (`preflight` exits 3 until then) |
| Size | about 400 lines and the skill rewrite; 2.5 h |

The verify-topst-nav rewrite drops `StartStream`, `StopStream`, STANDBY, STOPPING, Stop and Start, "seq keeps rising" and restart-in-standby. It deletes `features/stop-and-restart.md` except `restart-ends-session`. In the new version, `launch` waits for LIVE with a session and a rising `seq`. Restart gives a new `session_id` and `seq` from 0.

## Merge and verify (coordinator, after every package)

1. Review each package's diff and commit it on `build/2026-12-20`, one commit per package.
2. Run `make proto && make verify`. That covers verify-nav, plus verify-mac with the Docker services up.
3. (No separate 3.13 syntax step: the venv is 3.13.)
4. Run the replay end to end with `.claude/skills/verify-topst-nav/verify.sh`. Start with `preflight`, then `launch SCENARIO=clear`, then `await route_visible true 10`, then `command restart`, then await a new `session_id`. Repeat for `person`, `no_reference`, `crc_bad` and `stall`. The evidence goes in `.verify/evidence/`.
5. Run the gate model: `uv run python -I .claude/skills/prove-nav-gate/model/check.py --impl impl_core --mutants`, then the default `design_core` run.
6. Test the Mac side end to end. Run `make services-up` and `bun recorder/main.ts`, then `make replay` with `--nats nats://127.0.0.1:4222`. `experiment.detections` must have rows with `session` and `frame_seq`, and each session gets one recording.
7. Record in the doc: the Gate model result in Verification, Review proofs 2 and 3 closed, and P0's fixed values in Viewer and Boards. Only the coordinator writes the doc.

**Out of scope today** (needs hardware, Linux with systemd, or a VM):

- the venv smoke test (Review proof 4: an arm64 VM with a Python 3.13 venv, where `moq-rs==0.22.0` publishes for 10 s)
- the worker kill tests: the `RestartSec=3` relaunch, `StartLimitIntervalSec=0`, the `WatchdogSec=10` restart, and `systemctl stop` within `TimeoutStopSec=15`
- build order step 9 on Pi160 (the encoder over QUIC)
- build order step 10 (moq-relay on the Mac, with the `tailscale cert` certificate and the monthly cron)
- `topst calibrate` on the real BEV-CAM
- the SSH launch of the boards and the fixed-address admission
- the AI-G NPU backend
- the Tailscale source-IP filter (the loopback path is tested)
- the signal-node restart and silence tests on the Pi 5
- Beszel monitoring, which is future work

## Risks and missing tools

| Risk | Simplest workaround |
| --- | --- |
| Python version drift | Resolved: uv installed Python 3.13.18, the Pi target, so every test runs on 3.13. `make py313-syntax` is no longer needed |
| numpy or opencv has no 3.15 wheel | Pull `python:3.13-slim` (arm64) and run pytest in it (needs your approval) |
| No Postgres or NATS binaries | `recorder/compose.yml` on the local Docker images. Missing services fail the tests; they never skip |
| Generated proto code drifts | `make proto` regenerates `crosswalk_pb2.py` and `crosswalk.pb-c.{c,h}`; the generated files are committed and `tests/test_contracts.py` checks them |
| moq-rs on macOS | The MoQ spike (removed; `git show ab5eeec:spikes/moq-status-track/RESULT.md`) used `moq-rs` 0.22.0 on Python 3.15 here. Replay never imports `moq` |
| No ffmpeg | `io/capture` tests feed recorded MJPEG bytes. Replay uses the fake camera |
| No systemd | The unit is checked as text, and the kill tests move to a Linux VM later |
| No NPU SDK for AI-G | `detector_stub.c` behind `detector.h` serves the C tests. `detector_npu.c` is ported from `phase1_worker.c` and built only on the board |
| Parity needs topst-mini code | Run its `.venv` with `-B` and `PYTHONDONTWRITEBYTECODE=1`, from this repo's scripts only. Never write inside topst-mini |
| Seven agents in one tree | Owners never overlap. Only P0 and the coordinator write the shared env files. P4 and P7 meet only through ViewState JSON and scenario names |
| `CLAUDE.md` has an uncommitted edit | Leave it out of the package commits. Its author commits it |

## Decisions the user must make

1. **Downloads (approved by the toolchain rule).**
   - Homebrew: `uv`, `cnats`, `protobuf-c`, `libpq`.
   - uv: Python 3.13; numpy, opencv-python-headless, pytest, hypothesis, protobuf and moq-rs 0.22.0 (protoc comes from Homebrew). No nats-py.
   - bun: `typescript`. `@moq/watch` 0.22.0 is in Bun's cache.
2. **Ship with Review proof 4 (the venv smoke test) still open, or not.** Recommended: ship, and mark it open in Review. The stand-in would pull a Docker arm64 Python 3.13 image and build moq-relay 0.22.0 with cargo, which adds about 45 min.
3. **None of design.** Full picture › Decisions says every design decision is made. P0's fixed values above are picks you can undo. Say so if you want different names before P0 records them in the doc.
