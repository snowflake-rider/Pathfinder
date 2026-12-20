# Floor detection

Every obstacle comes from D3-G. Space is free only if both D3-G detectors (the frame-only detector and the empty-floor reference) report it free on this JPEG. The reference can only add obstacles. With no reference loaded, D3-G rejects every frame with `NO_REFERENCE`, and the viewer hides the route with the reason `recalibrate`. An empty frame-region list is held as `Reject(EMPTY)`, and no earlier layout stands in.

## Sub-features

- `floor-no-reference`: in `no_reference`, the route never shows, `reason` is `recalibrate`, `obstacle_count` is null, and `rejects.NO_REFERENCE` rises.
- `floor-empty`: in `empty`, the route never shows, `reason` is `rejected`, and `rejects.EMPTY` rises.
- `floor-wall`: in `wall`, a wall across the crossing gives `route_status` NO_PATH with `reason` `no_path` and a non-zero `obstacle_count`; the route never shows.
- `floor-aig-adds-nothing`: AI-G reports people only and never adds obstacles; a non-person box is `Reject(WRONG_CLASS)`. No replay scenario drives it; `tests/core` and `tests/boards` prove it.

## How to get to it (user POV)

- Watch the viewer: the route is hidden and the reason reads "recalibrate" or "no path".
- Read `GET /view`: `reason`, `route_status`, `obstacle_count` and `rejects`.

## Driving it with verify.sh

- **No reference.** `verify.sh launch SCENARIO=no_reference`, `verify.sh await reason recalibrate 10`, `verify.sh snap no-reference`, then `verify.sh await rejects.NO_REFERENCE '>5' 5` to show the counter rising.
- **Empty list.** `verify.sh launch SCENARIO=empty`, `verify.sh await rejects.EMPTY '>0' 10`, `verify.sh await reason rejected 5`, `verify.sh snap empty`.
- **Wall.** `verify.sh launch SCENARIO=wall`, `verify.sh await reason no_path 10`, `verify.sh await status NO_PATH 1`, `verify.sh snap wall`.
- **All at once.** `verify.sh flow no_reference empty wall`.

## Gotchas

- `topst calibrate` writes real references from a camera. Never run it here: replay generates its own reference.
- D3-G misses regions under 42 px wide, 34 rows high or 1450 px in area. A scenario that fails only on such a region is a known limit to report, not a pass and not a new bug.
- NAV-07 and NAV-08's thin tilted walls have no replay scenario; `tests/parity` proves them. Report them as unverified here.
