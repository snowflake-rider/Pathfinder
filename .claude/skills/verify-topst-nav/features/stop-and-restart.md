# Stop and restart

Stop ends the stream and nothing else: the rover never moves. Each command is decided at once and answers `Ok` or `Rejected`. Start and Stop are safe to press again because the outcome follows `capture`. Capture goes through STOPPING to STANDBY when capture closes, and the session is cleared. Start is accepted only in STANDBY. The worker's shell mints a new `SessionId` at each Start, and `seq` keeps rising across Stop and Start, so a late board reply from the old session never matches the new inflight frame. A worker that crashes in LIVE ends its session: systemd relaunches it into STANDBY with no session and the gate closed, and only a new Start opens a new session. A tab compares the view's `session` with its own. When they differ it retires its controls, shows `replaced` (another session is LIVE) or `stopped` (STANDBY), and sends Stop to the recorder's session API for the recording it started. The tab computes that, so `/view` proves it through `session` and `capture`.

## Sub-features

- `stop-ends-stream`: StopStream returns `Ok`, `capture` goes STOPPING then STANDBY, `session` is cleared, and `seq` stops advancing.
- `stop-no-motion`: `path` stays `[]` and `motion_clearance` stays null throughout.
- `start-only-in-standby`: StartStream while LIVE or STOPPING returns `Rejected` at once and changes nothing: `capture` and `session` stay as they were.
- `start-after-stop`: StartStream after Stop goes STARTING then LIVE with a new `session` (STREAM-01), and its `seq` is higher than the last `seq` before Stop.
- `tab-session-change`: the view gives a tab what it needs to retire its controls: no `session` in STANDBY (the tab shows `stopped`), and a different `session` while LIVE (`replaced`). The tab's Stop to the session API is not driven here.
- `restart-in-standby`: every worker start, a relaunch included, comes up in STANDBY with no session.
- `restart-ends-session`: a worker killed in LIVE is relaunched by systemd into STANDBY with no session, the boards are relaunched, and the old session gets no more rows. It replaces the retired `restart-keeps-capture`.

## How to get to it (user POV)

- Press `Stop` in the viewer, then `Start` again.
- `POST /command` with kinds `StopStream` and `StartStream`.
- A worker crash in LIVE: only through `make verify`'s worker kill test, on Linux with systemd.

## Driving it with verify.sh

Preconditions: a baseline launch, LIVE.

- **Fresh start.** Read the launch's `001-standby.view.json`: `capture` is STANDBY and `session` is null or absent. Launch fails and names `restart-in-standby` when the boot view carries a session.
- **Stop.** Run `verify.sh snap before-stop` and `verify.sh command StopStream`, then `verify.sh await capture STANDBY 3`, `verify.sh await session none 1` and `verify.sh doctor`. The outcome is `Ok`. Doctor warns that seq is not advancing, which is correct in STANDBY, and reports that the motion fields are unchanged.
- **Start again.** Run `verify.sh cleanup` and `verify.sh launch`, then `verify.sh command StartStream` while LIVE and `verify.sh snap after-repeat-start`. The outcome is `Rejected`, and `after-repeat-start` has the same `capture` and `session` as the newest `StartStream.before` view.
- **Start after stop.** From STANDBY, run `verify.sh command StartStream`, then `verify.sh await capture LIVE 5` and `verify.sh snap restarted`. `session` differs from `before-stop`'s, and `seq` is higher than in the `StopStream.before` view.
- **Tab session change.** Use the Stop and Start evidence. The STANDBY view after Stop has no session, so a tab holding the old one shows `stopped`. `restarted` is LIVE with a new session, so that tab shows `replaced`. Report the tab's Stop to the session API as unverified until the recorder (build order step 7) and the page host (step 11) exist.
- **Worker crash in LIVE.** Not driven here. Replay runs the worker directly, and nothing relaunches it. Report `restart-ends-session` as unverified, and name `make verify`'s worker kill test as its proof.

## Gotchas

- StartStream answers `Ok` before capture starts. `capture` then goes STARTING and LIVE on its own, so wait for it with `verify.sh await capture LIVE`, not on the reply.
- STANDBY views may carry no `seq`, because no frames flow. Compare `seq` across Stop and Start with the last LIVE view, never a STANDBY one.
- Do not kill the worker to fake a crash. Nothing relaunches it here, and the next `launch` is a new run, not a relaunch.
- The worker never exits after Stop, and its children stay up with it. After `verify.sh cleanup`, nothing from the process group may remain: Ctrl-C ends the worker and its children. A leftover child is a worker bug, not a cleanup problem.
- `restart-keeps-capture` is retired: a worker restart ends the session, and nothing continues a recording across it.
