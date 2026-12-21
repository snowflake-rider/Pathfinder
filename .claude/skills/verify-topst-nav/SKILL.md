---
name: verify-topst-nav
description: Drive the topst-rebuild navigation worker the way the viewer does (replay mode with a fake BEV camera and fake boards, over GET /view and POST /command on loopback) and capture evidence that the route shows only after three clean pairs, hides with the right reason on a person, a stale input, or a missing or rejected reply, and that Restart starts a new session from seq 0. Use before saying a navigation, viewer or reducer change works, or when asked to prove topst-rebuild behavior end to end. Not for unit tests alone; `make verify` covers those.
---

# Verify topst-rebuild navigation

This skill follows the design in `docs/`: [viewer.md](../../../docs/viewer.md), [pi160-core.md](../../../docs/pi160-core.md) (Restart is the only command, every process start is a new session in STARTING), [pi160-worker.md](../../../docs/pi160-worker.md), [verification.md](../../../docs/verification.md) and [boards.md](../../../docs/boards.md) (floor detection). The JSON names are BUILD_PLAN.md › P0's. Until P1 to P4 land, `verify.sh preflight` exits 3 and lists what is missing; report that list rather than improvising another launch. `tests/e2e/` drives the same scenarios from pytest; this skill keeps the evidence a person can read.

## Rules that never relax here

- **Replay only.** The worker runs from the Makefile's `replay` recipe (`python -I -m topst_nav replay --port PORT --scenario NAME`) with the fake camera and fake boards (`src/topst_nav/replay/`). Never install or start `deploy/topst-nav.service`, never pass a video device, never start, stream or use the rover's front camera, never SSH to Pi160, AI-G or D3-G.
- **No motion.** `doctor` and every `flow` fail if `/view` carries a non-empty `path` or a non-null `motion_clearance`. Nothing here sends motion.
- **Drive only what you started.** `launch` refuses when its port already has a listener, and `cleanup` kills only the process group it recorded.
- **Verify through the worker's own endpoints.** Use `POST /command` and `GET /view`, the two endpoints the page calls. Do not call `step()` or poke `NavState`; that is what `make verify` does, and it proves something else.

## Surface

The worker serves two HTTP endpoints on loopback:

- `GET /view`: one `ViewState` JSON, the newest snapshot. Keys, in order: `session_id`, `capture` (STARTING or LIVE), `seq`, `route_visible`, `route_status`, `reason` (null exactly when the route shows; else `person`, `stale`, `missing_reply`, `rejected`, `gate_closed`, `no_path` or `recalibrate`), `person`, `obstacle_count`, `route_points`, `rejects`, `path` (always `[]`) and `motion_clearance` (always null).
- `POST /command`: `{"kind":"restart"}` answers 200 `{"result":"ok"}` in every capture state, then the worker exits 0. Any other body answers 400 `{"result":"rejected","reason":"BAD_COMMAND"}` and never reaches `step()`.

The page draws nothing itself: Pi160 draws the route into the video, and the tab's badges come from `/view`. So the `/view` JSON this skill saves is what the page reads. A browser-level proof of the picture needs the encoder, moq-relay and the Bun page host (build order steps 9 to 11). Every link is assumed to work 100%, so nothing here degrades one.

## Helper

Everything goes through one script, run from the repo root:

```bash
.claude/skills/verify-topst-nav/verify.sh <subcommand>
```

| Subcommand | Does |
| --- | --- |
| `preflight` | Checks the `replay` target, `.venv`, `src/topst_nav/__main__.py`, `src/topst_nav/replay/run.py`, that no `core/*.py` still raises `NotImplementedError`, and the tools. Exit 3 with a list when not. |
| `launch [SCENARIO=name ...]` | Starts the replay worker in its own process group and waits until `/view` is LIVE with a session and a rising `seq`. A worker that exits 0 (after a Restart) is started again on the same port, as systemd's `Restart=always` would; any other exit ends the run, so a fault stays visible. Prints the run id, the session and the evidence folder. |
| `doctor` | Read-only. The process group is alive and owns the port, `/view` has the 12 keys in order, `path` is `[]`, `motion_clearance` is null, and frames advance. |
| `snap <label>` | Saves `/view` as the next numbered evidence file. |
| `await <field> <value> [timeout_s]` | Polls `/view` every 50 ms until the field matches. Values: a literal (`true`, `person`), `none` (null), `a\|b` (either), `!x` (not x), `>N` (a number above N); for `seq` a number means "reaches at least". Fields are the JSON names, dotted for nesting (`rejects.CRC_MISMATCH`), plus the short names `session`, `visible`, `status`. `await session new` waits for a session other than the one the last `command restart` saw and fails unless the new session starts at `seq` null or below 10. |
| `command <kind>` | POSTs `{"kind": kind}` and saves the view before it, the request and the response. `command restart` fails unless it answers 200 `ok`. |
| `flow <scenario ...>` | For each scenario: `launch`, its telling `await`, `snap`, the motion fields, `command restart`, `await session new`, the telling `await` again in the new session, `snap`, `cleanup`. `flow capture_end` checks the worker exits 1. Exit 0 only if every flow passed. |
| `cleanup` | INT (Ctrl-C), then KILL, to the recorded process group. Removes `.verify/run/<id>`, keeps `.verify/evidence/<id>` (with the worker's exit statuses in `exits`), and fails if the evidence went missing. |

Settings: `TOPST_VERIFY_PORT` (default 8766, kept off 8765, which the Server page host owns), `TOPST_VERIFY_READY_S` (default 30) and `TOPST_VERIFY_RELAUNCH_S` (default 0.5, the stand-in for `RestartSec=3`).

## Launch

1. `verify.sh preflight`. On exit 3, stop and report the list.
2. `verify.sh launch SCENARIO=<name>` (default `clear`). Ready means LIVE with a session and a rising `seq`, not only that the port answers.
3. On a launch failure, read the `worker.log` it names, then run `verify.sh cleanup` before you try again.

The quickest whole proof is `verify.sh flow clear person no_reference crc_bad stall` (BUILD_PLAN.md › Merge and verify step 4), then `flow wall empty board_timeout capture_end`.

## Doctor

Run `verify.sh doctor` first whenever anything looks off: a stale seq, an unexpected 400, a refused launch. Do not drive an instance whose doctor fails. In the `stall` scenario a frozen `seq` is the expected result, not a fault.

## Drive

Read [features/README.md](features/README.md), then the feature file for the behavior you are proving. Each file names its preconditions, the exact `verify.sh` calls, and the observable end state. If an entry point cannot be reached, report it as unverified, with the command you tried and the precondition that was missing.

## Evidence

- Every `snap`, `command` and `await session new` writes numbered files to `.verify/evidence/<run id>/`: `NNN-<label>.view.json`, `NNN-<kind>.before.view.json`, `NNN-<kind>.request.json`, `NNN-<kind>.response.json` and `NNN-new-session.view.json`. Launch writes `001-boot.view.json` (the first view answered) and `002-ready.view.json` (the first LIVE view with a rising seq). `worker.log` holds the worker's output, with a `== verify.sh: worker exit N` line per process.
- A proof shows the state before, the action, and the state after. For a command that is the before view, the request, the response, and a `snap` or `await` afterwards. A final screen alone is not proof.
- Report the run id, the session, the feature and sub-feature IDs, and the evidence paths with each claim.

## Cleanup

`verify.sh cleanup` after every run, failed ones included (`flow` does it itself). It never kills by name. If cleanup warns that the port still has a listener, that listener is not ours: report it and leave it running.

## Keeping this honest

When the app changes, run `/pstack:maintain-verification-skill` to bring the feature map back in line.
