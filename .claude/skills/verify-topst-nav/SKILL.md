---
name: verify-topst-nav
description: Drive the topst-rebuild navigation worker the way the viewer does (replay mode with a fake BEV camera and fake boards, over GET /view and POST /command on loopback) and capture evidence that route showing and hiding, Stop and Start behave as designed. Use before saying a navigation, viewer or reducer change works, or when asked to prove topst-rebuild behavior end to end. Not for unit tests alone; `make verify` covers those.
---

# Verify topst-rebuild navigation

**Status: draft, not yet runnable.** topst-rebuild has no code yet. This skill follows the [topst-rebuild navigation design](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih) Claude Doc, read with the Claude Docs connector and never web-fetched: Viewer rev 83, Pi160 › Worker rev 48, Pi160 › Core rev 194, Pi160 › Service rev 66, Verification rev 165, Boards › Floor detection rev 74, and the user's 2026-12-20 decisions: a command carries only its kind and is decided at once (Core rev 210), and the Wi-Fi link is assumed never to drop. It also follows topst-mini's replay launcher. An earlier helper ran against a stand-in stub; the current STANDBY-then-Start launch is only syntax-checked. The first agent that finishes build order step 5 (the `topst-nav.service` systemd unit with `READY=1` and `WATCHDOG=1`, and replay end to end) must run this skill once for real, fix whatever differs, and delete this paragraph. Until then `verify.sh preflight` exits 3 with the missing pieces, and you report that rather than improvising another launch.

## Rules that never relax here

- **Replay only.** Launch only through `make replay`, which runs the worker directly, as development does (Pi160 › Worker), with the fake camera and fake boards (`src/topst_nav/replay/`). Never install or start `deploy/topst-nav.service`, never pass a video device, never start, stream or use the rover's front camera, never SSH to Pi160, AI-G or D3-G.
- **No motion.** `doctor` fails if `/view` carries a non-empty `path` or a non-null `motion_clearance`. Nothing here sends motion.
- **Drive only what you started.** `launch` refuses when its port already has a listener, and `cleanup` kills only the process group it recorded.
- **Verify through the worker's own endpoints.** Use `POST /command` and `GET /view`, the two endpoints the page calls. Do not call `step()` or poke `NavState` to make a journey pass: that is what `make verify` tests do, and it proves something else.

## Surface

The primary surface is the worker's two HTTP endpoints, served on loopback by the replay worker:
- `POST /command`. The page calls it on its own origin and the Mac's Bun server proxies it to Pi160. The worker answers only the Mac's Tailscale IP and loopback, so `verify.sh` reaches it on `127.0.0.1`.
- `GET /view`. The page polls it every `view_poll_ms` (default 250 ms), one request at a time, and each reply is one `ViewState` snapshot of the newest state. It reaches Pi160 through the same proxy; `verify.sh` reads it over loopback.

The browser plays the MoQ video track from the Mac relay and polls `GET /view` for status. Pi160 draws everything into the frame, including the frame's `seq` in a corner. So the `/view` JSON this skill saves is what the page reads, and the page holds no decision logic, only `render(view)`. Treat `/view` JSON as the proof. A browser-level proof of the picture needs the encoder, moq-relay and the Bun page host on `127.0.0.1:8765` (build order steps 9 to 11). The `seq` drawn in each frame ties a screenshot to a `/view` snapshot, allowing one poll (`view_poll_ms`) of lag between the two.

Other surfaces have their own proof and are not driven here: `make verify` (reducer tables, property tests, software faults including the worker kill test, which needs Linux with systemd, and parity), the `prove-nav-gate` exhaustive check, the recorder (Mac mini), the MoQ path, and the Pi173 traffic side. Every link, Wi-Fi included, is assumed to work 100%, so nothing here degrades a link.

## Helper

Everything goes through one script, run from the repo root:

```bash
.claude/skills/verify-topst-nav/verify.sh <subcommand>
```

| Subcommand | Does |
| --- | --- |
| `preflight` | Checks that the `replay` Makefile target, `src/topst_nav/io/`, `src/topst_nav/replay/` and the tools exist. Exit 3 with a list when not. |
| `launch [MAKEVAR=value ...]` | Runs `make replay PORT=8766 ...` in its own process group. Waits until `/view` says STANDBY with no session, sends `StartStream`, then waits until `/view` says LIVE with a session and the frame seq advances. Prints the run id (this skill's launch, which names its evidence folder; not a design ID), the session and the evidence folder. Extra arguments go to make, such as `SCENARIO=person`. |
| `doctor` | Read-only. Checks the process group is alive, it owns the port, `/view` parses, frames advance, and `path`/`motion_clearance` are untouched. |
| `snap <label>` | Saves `/view` as the next numbered evidence file. |
| `await <field> <value> [timeout_s]` | Polls `/view` every 100 ms until the field equals the value (for `seq`, reaches at least the value, since replay drops frames). The value `none` matches a null or absent field, such as `session` in STANDBY. Use this instead of sleeps. Fields: `capture`, `session`, `seq`, `visible`, `reason`, `controls`, `rejects`. |
| `command <kind>` | POSTs one `Command`, which carries only its kind (`StartStream` or `StopStream`), and saves the view from just before it. The reply carries the outcome at once, `Ok` or `Rejected(reason)`. Prints the outcome. |
| `cleanup` | Sends INT (Ctrl-C, which ends the worker and its children), then KILL, to the recorded process group. It removes `.verify/run/<id>`, keeps `.verify/evidence/<id>`, and fails if the evidence went missing. |

Settings: `TOPST_VERIFY_PORT` (default 8766, topst-mini's replay port, kept off 8765, which the Mac page host owns) and `TOPST_VERIFY_READY_S` (default 30).

**Assumptions to check on the first real run.** The design fixes what `ViewState` and `Outcome` carry, not their JSON names, and it names `make replay` without its variables. `verify.sh` keeps every such guess in one place at its top: `view_path`, `OUTCOME_PATH`, `absent` (how the view leaves out a value) and the `PORT` make variable. The worker's HTTP port is not in the design either. Fix them there, not in the feature files.

## Launch

1. `verify.sh preflight`. On exit 3, stop and report the list.
2. `verify.sh launch`, plus `SCENARIO=<name>` when the feature file asks for one. Every worker start is STANDBY with no session (Pi160 › Service), so launch sends the first `StartStream` itself and fails unless it answers `Ok`. Ready means `capture` is LIVE with a session and frames advance, not only that the port answers.
3. On a launch failure, read the `worker.log` it names, then run `verify.sh cleanup` before you try again.

## Doctor

Run `verify.sh doctor` first whenever anything looks off: a stale seq, an unexpected `Rejected`, a refused launch. Do not drive an instance whose doctor fails.

## Drive

Read [features/README.md](features/README.md), then the feature file for the behavior you are proving. Each file names its preconditions, the exact `verify.sh` calls, and the observable end state. Cover every entry point the file lists. If one cannot be reached, report it as unverified, with the command you tried and the precondition that was missing.

## Evidence

- Every `snap` and `command` writes numbered files to `.verify/evidence/<run id>/`: `NNN-<label>.view.json`, `NNN-<kind>.before.view.json`, `NNN-<kind>.request.json` and `NNN-<kind>.response.json`. `worker.log` holds the worker's output. Launch writes `001-standby.view.json` (the boot view), `002-StartStream.*` and `003-ready.view.json` (the first LIVE view).
- A proof shows the state before, the action, and the state after. For a command that is the before view, the request, the response, and a `snap` or `await` afterwards. A final screen alone is not proof.
- Check side effects as well as the view. For Stop, check that capture really ended: `capture` goes through STOPPING to STANDBY, `session` is cleared and `seq` stops advancing.
- Report the run id, the session, the feature and sub-feature IDs, and the evidence paths with each claim.

## Cleanup

`verify.sh cleanup` after every run, failed ones included. It never kills by name, and it leaves evidence in `.verify/evidence/`. If cleanup warns that the port still has a listener, that listener is not ours: report it and leave it running.

## Keeping this honest

When the app changes, run `/pstack:maintain-verification-skill` to bring the feature map back in line.
