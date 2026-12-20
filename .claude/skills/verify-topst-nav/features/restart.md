# Restart

Restart is the only command. The worker accepts it at once in every capture state, answers `{"result":"ok"}`, and exits 0. systemd relaunches it, and the new process mints a new session, starts in STARTING with the gate closed, and numbers frames from `seq` 0 again. Between the exit and the relaunch `/view` gets no reply. Any other command body is rejected with `BAD_COMMAND` before it reaches the reducer, and the worker carries on.

## Sub-features

- `restart-ok`: `POST /command {"kind":"restart"}` answers 200 `{"result":"ok"}` and the worker exits 0.
- `restart-ends-session`: the relaunched worker's `session_id` differs from the old one, its `seq` starts from 0, and the route returns only after three clean pairs in the new session. No view of the old session appears after the relaunch.
- `restart-bad-command`: any other body (`{"kind":"stop"}`, not JSON, an empty body) answers 400 `{"result":"rejected","reason":"BAD_COMMAND"}`, and `session_id` and the rising `seq` are unchanged.
- `restart-no-motion`: `path` stays `[]` and `motion_clearance` null before and after.

## How to get to it (user POV)

- Press Restart in the viewer. The tab shows RESTARTING while polls get no reply, then the new session.
- `POST /command` with `{"kind":"restart"}`.

## Driving it with verify.sh

Preconditions: a baseline launch, LIVE.

- **Restart.** `verify.sh snap before-restart`, `verify.sh command restart`, `verify.sh await session new 15`, then `verify.sh await route_visible true 10` and `verify.sh snap after-restart`. `command` fails unless the reply is 200 `ok`; `await session new` fails unless the new session starts at `seq` null or below 10. `worker.log` has `== verify.sh: worker exit 0` for the old process.
- **Bad command.** `verify.sh command stop`. The reply is 400 `BAD_COMMAND`. Then `verify.sh doctor`: same session, frames advance.
- **Every scenario.** `verify.sh flow <scenario>` restarts once in the middle of each scenario run.

## Gotchas

- In replay nothing but `verify.sh launch`'s loop relaunches the worker. It relaunches only after exit 0; a non-zero exit (1 for `capture_end`, or a crash) ends the run so the fault stays visible. Under systemd every exit relaunches.
- The relaunch gap here is `TOPST_VERIFY_RELAUNCH_S` (0.5 s), not `RestartSec=3`; the systemd timings and the worker kill tests need Linux with systemd and are out of scope (BUILD_PLAN.md › Merge and verify).
- Do not kill the worker to fake a crash: `cleanup` ends the whole run, and the next `launch` is a new run, not a relaunch.
