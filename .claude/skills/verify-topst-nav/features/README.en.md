<div align="center">

# `.claude/skills/verify-topst-nav/features`

**topst-rebuild navigation verification map: the maintained source for verifying the navigation behavior a viewer user sees.**

![Markdown](https://img.shields.io/badge/Markdown-000000?style=flat-square&logo=markdown&logoColor=white)

**[Root README](../../../../README.en.md) · [Design doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih)**

**English** · [한국어](README.md)

</div>

---

Read this index before you drive, then follow the matching feature file as the recipe.

## Features

| Feature | What it proves |
| --- | --- |
| [Route visibility](route-visibility.md) | The route hides on a person, stale input, or a missing, invalid or empty reply, and returns only after three fresh, person-free pairs. |
| [Restart](restart.md) | Restart answers Ok in every state, the worker exits 0, and the relaunched worker is a new session with `seq` from 0. |
| [Floor detection](floor-detection.md) | With no empty-floor reference every frame is held with `recalibrate`, an empty D3-G list blocks the route, and a wall across the crossing gives `no_path`. |

## Baseline preconditions

- `verify.sh preflight` passes.
- The replay worker was started by `verify.sh launch` in this run, on `http://127.0.0.1:8766`, with the fake camera and fake boards. Never a real camera, never the front camera. It began in STARTING with a fresh session and went LIVE with a rising `seq`.
- `verify.sh doctor` passes.

## Driving conventions

- A scenario is chosen at launch, from `src/topst_nav/replay/scenarios.py`: `clear`, `wall`, `person`, `crc_bad`, `no_reference`, `empty`, `board_timeout`, `capture_end` or `stall`. Start every recipe from a fresh `launch SCENARIO=<name>` unless it says otherwise.
- Wait with `verify.sh await`, never a fixed sleep. Budgets are short (`frame_fresh_ms` 200, `board_reply_ms` 150), so a sleep both slows the run and hides races.
- Treat names literally: the one command kind is `restart`, it answers `{"result":"ok"}`, and every other body answers 400 `BAD_COMMAND`.

## Proof and skip reporting

- Each claim names the feature ID, the sub-feature ID, the run id, the session, and the evidence files.
- A command proof has its before view, request, response, and the view after it.
- When the replay has no scenario a recipe needs, report that journey as unverified and name the missing scenario. Never swap in an easier scenario that passes.
- Do not report a sub-feature as verified through a different entry point than the one listed.

## Feature entry contract

Each feature file starts with an H1 and one paragraph on the user-visible behavior, then exactly four H2s in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify.sh`, and `Gotchas`.

<p align="right"><a href="../../../../README.en.md">↩ Back to top-level README</a></p>
