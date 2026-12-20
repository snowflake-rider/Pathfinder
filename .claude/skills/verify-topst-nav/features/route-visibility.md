# Route visibility

The viewer shows the planned route from START to GOAL only while the inputs are trustworthy. A person in an AI-G reply, stale input, or a missing, invalid or empty D3-G reply hides it at once, with a reason in `/view`. It comes back only after three fresh, person-free pairs in a row. Pi160 draws the route into the frame only while `route_visible()` is true, and `route_points` in `/view` are empty unless that frame's route was drawn.

## Sub-features

- `vis-shown`: in `clear`, the route becomes visible at `seq` 2 at the earliest, with `route_status` READY, a non-null `obstacle_count` and `route_points` from `[0,0]` to `[8,10]`, and stays visible.
- `vis-person`: in `person`, a frame with a person is held: `reason` is `person`, `person` is SEEN, and the route is hidden.
- `vis-bad-reply`: in `crc_bad`, a reply whose crc differs is rejected: `reason` is `rejected` and `rejects.CRC_MISMATCH` rises.
- `vis-missing-reply`: in `board_timeout`, a board that misses `board_reply_ms` holds the frame with `reason` `missing_reply`.
- `vis-stall`: in `stall`, a board that never answers leaves no board free: `seq` stops rising, the route stays hidden with `missing_reply` or `stale`, and the worker keeps answering `/view`.
- `vis-resume`: after any hold at `seq` h, the route shows again at `seq` h + 3 at the earliest (three clean pairs, not two).

## How to get to it (user POV)

- Open the viewer and watch the live overhead view: the route appears, disappears and comes back.
- Read `GET /view`: `route_visible`, `reason`, `person` and `rejects`.

## Driving it with verify.sh

Preconditions: a baseline launch with the scenario each bullet names.

- **Shown.** `verify.sh launch SCENARIO=clear`, `verify.sh await route_visible true 10`, `verify.sh snap shown`. The snap has `seq` >= 2 and non-empty `route_points`. `verify.sh doctor` then shows frames advancing.
- **Person.** `verify.sh launch SCENARIO=person`, `verify.sh await reason person 10`, `verify.sh snap person`. The snap has `person` SEEN, `route_visible` false and `route_points` `[]`.
- **Bad reply.** `verify.sh launch SCENARIO=crc_bad`, `verify.sh await rejects.CRC_MISMATCH '>0' 10`, `verify.sh snap crc`. Use `await reason rejected` to catch the held frame itself.
- **Missing reply.** `verify.sh launch SCENARIO=board_timeout`, `verify.sh await reason missing_reply 10`, `verify.sh snap timeout`.
- **Stall.** `verify.sh launch SCENARIO=stall`, `verify.sh await reason 'missing_reply|stale' 10`, `verify.sh snap stall-1`, then `verify.sh doctor`: it warns that `seq` did not advance, which is the proof here, while the process group stays alive.
- **Resume.** After any hold, snap the hold, then `verify.sh await route_visible true 10` and snap again. The second snap's `seq` is at least the hold's `seq` + 3. `tests/e2e` checks this over every polled view; one pair of snaps is the evidence a person reads.
- **All at once.** `verify.sh flow clear person crc_bad board_timeout stall` runs each of these with a Restart in the middle.

## Gotchas

- Replay paces frames itself. Wait on `seq` or `route_visible` with `await`, never a sleep: the gate counts pairs, not seconds.
- `seq` counts every JPEG from 0, dropped ones included, so a gap in `seq` between two snaps is normal; only the gate rule above relates them.
- A person hides the route even though `obstacle_count` may still be set: AI-G reports people only and never adds obstacles. Prove the hiding from `route_visible`.
- There is no replay scenario for a stale capture gap alone or for the newest-plan rule (NAV-02). The reducer tables and `prove-nav-gate` prove those; report them as unverified here.
