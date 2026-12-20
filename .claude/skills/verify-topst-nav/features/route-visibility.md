# Route visibility

The viewer shows the planned route from START to GOAL only while the inputs are trustworthy. A person in an AI-G reply, stale input, or a missing, invalid or empty D3-G reply hides it at once, with a reason in `/view`. It comes back only after three fresh, person-free pairs in a row. Pi160 draws the route into the frame only while `route_visible()` is true, so a frame and the `/view` snapshot with the same `seq` never disagree. The tab's text from `/view` may trail the picture by one poll.

## Sub-features

- `vis-shown`: with a clean layout, the route is visible and `/view` carries the route and obstacle outlines.
- `vis-person-early`: a person in AI-G hides the route before that frame's D3-G reply arrives.
- `vis-stale`: a gap between pairs longer than `frame_fresh_ms` hides the route and resets the gate.
- `vis-bad-reply`: a missing, late, truncated, joined or corrupt board reply hides the route, and the reject counter for its reason goes up.
- `vis-empty-d3`: an empty D3-G region list blocks the search. No earlier layout is substituted.
- `vis-resume`: after a hold, the route returns only after three clean pairs in a row, and not after two.
- `vis-follows-newest-plan`: the drawn route is always the newest finished plan. When a newer plan changes the route, the new one is drawn. When a newer plan finds no route, the route hides (NAV-02).

## How to get to it (user POV)

- Open the viewer and watch the live overhead view: the route appears, disappears and comes back.
- Read `GET /view`: `route.visible` and `route.reason`.

## Driving it with verify.sh

Preconditions: a baseline launch, plus the scenario each bullet names. The scenarios are fake-board scripts in `src/topst_nav/replay/`. Their names here are the ones this map expects: create them with these names, or rename them here.

- **Shown.** Launch the default layout. Run `verify.sh await visible true` then `verify.sh snap shown`. `route.visible` is true and the view carries a non-empty route.
- **Person, early.** Run `verify.sh launch SCENARIO=person-before-d3`, which delays D3-G and puts a person in AI-G for one frame. Run `verify.sh await visible false 2` then `verify.sh snap person`. The route is hidden with a person reason, and the snapshot's `seq` is the person frame's key, whose D3-G reply has not arrived yet.
- **Stale.** Run `verify.sh launch SCENARIO=capture-gap`, which pauses fake frames for more than 200 ms. Run `verify.sh await visible false 2` then `verify.sh snap stale`. The route is hidden with a stale reason, and the gate count is 0.
- **Bad reply.** For each of `drop`, `delay`, `truncate`, `join` and `corrupt`, run `verify.sh launch SCENARIO=reply-<fault>`, `verify.sh await visible false 2` and `verify.sh snap reply-<fault>`, then `verify.sh cleanup`. Each run hides the route, raises the matching counter in `rejects`, and then returns to visible, which proves the board connection stayed open.
- **Empty D3-G.** Run `verify.sh launch SCENARIO=d3-empty`, then `verify.sh await visible false 2` and `verify.sh snap d3-empty`. The route is hidden, and no outlines from an earlier frame appear.
- **Resume.** After any hold, snap each frame as it clears: `verify.sh await seq <n>` then `verify.sh snap clean-<k>` for k = 1, 2, 3. The route is hidden after clean pairs 1 and 2, and visible after 3.
- **Follows the newest plan.** Run `verify.sh launch SCENARIO=route-change`, snap before the change, then `await` past it and snap again. The second snap draws the new route, not the old one. Then run `verify.sh launch SCENARIO=nav02-blocked-while-planning`, and `verify.sh await visible false 3` once the blocked map's plan lands. No older route stays drawn.

## Gotchas

- Replay paces frames itself. Wait on `seq` or `visible` with `await`, never a sleep: the gate counts pairs, not seconds.
- A person hides the route even though the outlines in `/view` may still be non-empty. Prove the hiding from `route.visible`, not from missing outlines.
- AI-G reports people only and never adds obstacles. If a person scenario changes the obstacle outlines, that is a failure, not noise.
- If the replay has no scenario for a bullet, report that bullet as failed and name the missing scenario.
