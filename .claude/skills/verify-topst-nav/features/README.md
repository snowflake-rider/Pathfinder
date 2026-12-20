# topst-rebuild navigation verification map

This folder is the maintained source for verifying the navigation behavior a viewer user sees. Read this index before you drive, then follow the matching feature file as the recipe.

## Baseline preconditions

- `verify.sh preflight` passes.
- The replay worker was started by `verify.sh launch` in this run, on `http://127.0.0.1:8766`, with the fake camera and fake boards. Never a real camera, never the front camera. It booted in STANDBY with no session, and launch's `StartStream` took it LIVE.
- `verify.sh doctor` passes.
- Default replay layout: topst-mini's synthetic replay layouts, person-free, with a non-empty D3-G list and a route from START (bottom left) to GOAL (top right).

## Driving conventions

- Start every recipe from a fresh `launch` unless its preconditions say otherwise. A scenario is chosen at launch: `verify.sh launch SCENARIO=<name>`.
- Wait with `verify.sh await`, never a fixed sleep. Budgets are short (`frame_fresh_ms` 200, `board_reply_ms` 150), so a sleep both slows the run and hides races.
- Treat names literally: command kinds `StartStream` and `StopStream`; outcomes `Ok` and `Rejected(reason)`, both returned at once.

## Proof and skip reporting

- Each claim names the feature ID, the sub-feature ID, the run id, the session, and the evidence files.
- A command proof has its before view, request, response, and the view after it.
- When the replay cannot produce a scenario a recipe needs, report that journey as failed and name the missing scenario. Never swap in an easier scenario that passes.
- Do not report a sub-feature as verified through a different entry point than the one listed.

## Feature entry contract

Each feature file starts with an H1 and one paragraph on the user-visible behavior, then exactly four H2s in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.sh`, and `Gotchas`.

## Features

- [Route visibility](./route-visibility.md): the route hides on a person, stale input, or a missing, invalid or empty reply, and returns after three fresh, person-free pairs. The drawn route always follows the newest finished plan.
- [Stop and restart](./stop-and-restart.md): Stop ends the stream only. Each Start mints a new session while `seq` keeps rising, and a worker restart ends the session: the worker comes back in STANDBY with none.
- [Floor detection](./floor-detection.md): with no empty-floor reference every observation is rejected with a `recalibrate` reason, and the reference only adds obstacles, so a route is never drawn across a thin tilted wall.
