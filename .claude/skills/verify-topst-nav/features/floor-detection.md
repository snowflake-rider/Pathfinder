# Floor detection

Every obstacle comes from D3-G. Space is free only if both D3-G detectors (the frame-only detector and the empty-floor reference) report it free on this JPEG. The reference can only add obstacles. It never removes one or marks a pixel as floor. With no reference loaded, D3-G rejects every observation, and the viewer hides the route with the reason `recalibrate`. An empty region list is also a reject. There is no mount ID, lighting-drift or camera-moved check.

## Sub-features

- `floor-no-reference`: with no reference loaded, every reply is `Reject(NO_REFERENCE)`, the route stays hidden with `recalibrate`, and the reject counter goes up.
- `floor-empty`: an empty D3-G region list is a reject. It blocks the search, and no earlier layout stands in.
- `floor-thin-tilted-wall`: with the reference, no route is ever drawn across NAV-08's thin tilted wall at START row 419, or across the NAV-07 thin tilted walls.
- `floor-adds-only`: with the reference, the obstacles include every region the frame detector alone finds.
- `floor-aig-adds-nothing`: AI-G reports people only. A non-person AI-G box is `Reject(WRONG_CLASS)`, and the obstacle set equals the D3-G regions whatever AI-G reports.

## How to get to it (user POV)

- Watch the viewer: the route is hidden and the reason reads "recalibrate".
- Read `GET /view`: `route.reason` and `rejects`.

## Driving it with verify.sh

Preconditions: a baseline launch. Each scenario controls the reference and the layout that the fake D3-G uses.

- **No reference.** Run `verify.sh launch SCENARIO=ref-missing`, then `verify.sh await reason recalibrate 3` and `verify.sh snap ref-missing`. The route is hidden, and `rejects` counts `NO_REFERENCE`.
- **Empty list.** Run `verify.sh launch SCENARIO=d3-empty`, then `verify.sh await visible false 2` and `verify.sh snap d3-empty`. The route is hidden, and no outlines from an earlier frame appear.
- **Thin tilted wall.** Run `verify.sh launch SCENARIO=nav08-tilted-wall`, wait a few frames (`verify.sh await seq <ready seq + 5>`), and snap each frame you check. In every snap either `route.visible` is false or the route avoids the wall. The route never shows across START row 419. Repeat with `SCENARIO=nav07-tilted-walls`.
- **AI-G adds nothing.** Run `verify.sh launch SCENARIO=aig-non-person-box` and snap. `rejects` counts `WRONG_CLASS`, and the obstacle outlines match a run without that box.

## Gotchas

- `await reason recalibrate` assumes the reason is the plain string `recalibrate`. If the view sends a structured reason, change `view_path reason` in `verify.sh`.
- `topst calibrate` writes real references from a camera. Never run it here: replay scenarios ship their own fixture references.
- D3-G misses regions under 42 px wide, 34 rows high or 1450 px in area. A scenario that fails only on such a region is a known limit to report, not a pass and not a new bug.
