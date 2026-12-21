---
name: prove-nav-gate
description: Exhaustively check the topst-rebuild navigation reducer's gate promises (the route is drawn only after three clean pairs with no person or stale input, a drawn route is always the newest plan of this session, every frame that leaves inflight is drawn, a new frame waits until both boards are free, Restart is always Ok and starts a fresh process, an event no rule names for the capture state changes no state (its step() emits only PublishView), and only a LIVE step() that draws pings the watchdog) over every order of events up to a bound. Use when a change touches docs/pi160-core.md's gate, route_visible, Plan and draw in step(), Every frame drawn, Commands, Restart, Session, Capture transitions, Watchdog, Stale results, Board timeout or Budgets rules, or later src/topst_nav/core/state.py, gate.py or budgets.py, and before saying such a change is safe.
---

# Prove the navigation gate

This check explores **every order of events** the reducer can see, up to a bound: frames, board replies (on time and late), board timeouts, Ticks, CaptureStarted, CaptureEnded, Restart, events a capture state does not name, and systemd's watchdog expiring. It checks seven promises after every single step. It finds races that the reducer tables in `make verify` only reach when someone thinks to write that exact sequence.

**What it checks today:** two cores. [model/design_core.py](model/design_core.py) is the reducer as [docs/pi160-core.md](../../../docs/pi160-core.md) states it (Option C: `step()` plans and draws in the call that ends a frame; Restart is the only command), and it carries the mutants. [model/impl_core.py](model/impl_core.py) drives the real `topst_nav.core.state.step` (landed 2026-12-20). Run both; a change to `src/topst_nav/core/` is safe only when `--impl impl_core --mutants` passes.

## The promises

| Property | In plain words | Harm if broken |
| --- | --- | --- |
| `visible-only-when-trusted` | A frame is drawn with the route only when capture is LIVE, its pair was clean, it is fresh and three clean pairs in a row have arrived since the last hold. A route is never on screen while AI-G has reported a person for the inflight frame. | A route is drawn over a person, a stale frame or an unchecked floor. |
| `drawn-is-newest-plan` | A frame drawn with a route carries the route of the newest plan of this session. | NAV-02 returns: an older route stays drawn through an obstacle that a newer plan already found. |
| `every-ended-frame-drawn` | Whenever a frame leaves `inflight` (pair, timeout, `Reject`, `EMPTY`, person), that same `step()` draws it. | The screen freezes on an older frame and the watchdog loses its signal. |
| `boards-free-before-send` | `step()` emits `SendToBoards` only when neither board still owes a reply, late ones included. The capture task feeds every frame, busy boards or not, so the check offers a frame in every LIVE state and judges what `step()` emits, never which events it offers. | Frames queue on a board, or a late reply is matched to the wrong frame. |
| `restart-always-ok` | Every `Restart` gets `Ok` in every capture state, and it and a watchdog expiry both yield a new process: next `SessionId`, STARTING, nothing inflight or drawn, both boards free, gate closed. | A press is refused or leaves state from the old session behind. |
| `unlisted-event-changes-nothing` | An event no rule names for the current capture state (a frame in STARTING, a second `CaptureStarted` in LIVE) leaves the state exactly as it was and emits nothing. | A frame from a capture still opening reaches the boards, or a stray event resets LIVE. |
| `watchdog-only-on-draw` | A step pings the watchdog exactly when capture is LIVE and that step draws a frame; nothing pings in STARTING. | A capture stuck opening keeps the unit alive forever, or a hung loop still looks healthy. |

The properties are written in [model/check.py](model/check.py) against a spec that it tracks on its own (the `Ghost`: its own gate count, clean seqs, newest plan and per-board pending seqs), not against the model's internal state. So a bug in the model's gate code can't hide itself.

## Run it

From the repo root, using the stock Python 3.9 on this Server with the standard library only. One run takes about 25 seconds.

```bash
python3 -I .claude/skills/prove-nav-gate/model/check.py --mutants
```

`--mutants` first runs eight deliberately broken variants and requires each one to fail its property. Then it runs the model itself. Exit codes: `0` everything held, `1` a property failed, `2` a mutant was not caught, which means the check has gone blind.

Other runs:

| Command | Checks |
| --- | --- |
| `check.py` | The model alone, with the default budgets |
| `check.py --mutant keep-old-route` | One broken variant. Names: `keep-old-route`, `no-early-person`, `gap-no-reset`, `hold-not-drawn`, `send-while-busy`, `restart-rejected-in-starting`, `frame-in-starting`, `starting-pings` |

## Reading the result

- **`PASS ... reached 11/11 witnesses`.** All seven properties held in every reachable state. The witnesses show the interesting cases were reached: a route drawn, a newer plan that changes the route, a newer plan that hides it, a person that hides it at once, a timeout that draws the held frame, a late reply that only frees its board, a frame waiting for a busy board, a Restart while STARTING, a frame ignored in STARTING, the watchdog restarting a capture stuck in STARTING, and a route drawn in a later session.
- **`VACUOUS`.** Some case was never reached, so a pass would mean nothing. Widen `BOUNDS` in the model. Don't delete the witness.
- **`FAIL <property> after N steps`.** The output is the shortest event sequence that breaks the property, in Core's words, with the state after each step. To decide which side is wrong:
  1. Replay the steps against the Core tab's rules. If every step is something the design allows and the last state breaks a promise the design makes, it's a **real finding**. Report it with the trace. Don't weaken the property or the model until it passes.
  2. If a step does something the design forbids (for example, a frame going inflight while a board is still pending), it's a **modeling error**. Fix the model, citing the rule, and rerun `--mutants`.
  3. If the trace hinges on an over-approximation listed under Scope (such as a timeout firing early), check whether the real timing could produce it before calling it a finding.

## Findings

None open. Last run 2026-12-20: PASS, 1,106,161 states, 11/11 witnesses, all eight mutants caught.

## Scope

**Bounds.** 3 sessions (worker processes), 8 frames per session, 4 time windows, and routes R1, R2 and NoRoute. Three sessions are needed so that a Restart while STARTING is reachable (the model starts in LIVE). `WATCHDOG_TICKS = 2`: two Ticks with no ping and systemd restarts the unit. About 1.1 million states.

**Assumptions:**
- Each event is one atomic `step()` (Pi160 › Worker › Session: one asyncio loop owns NavState).
- Time is counted in `frame_fresh_ms` windows: `FRESH = 1`.
- Board timeouts may happen at any moment while a reply is missing. That covers more orders than the real Tick timing allows, so a pass is safe but a failure needs the check in step 3 above.
- The planner is abstract: the reply that completes a clean pair carries the route `plan()` returns, so only the route's identity matters.
- A person in AI-G's reply holds the frame at once (Rules › Early person stop); D3-G's later reply then only frees its board.
- Restart and CaptureEnded both end the process; the next one starts in STARTING with a new `SessionId`, `seq` from 0, the gate closed and both boards relaunched, so no reply crosses sessions (Core › Restart, Session). The clock keeps running across them.
- The model starts just after the first process's `CaptureStarted`.

**Not covered:**
- Effects other than drawing, the `Restart` reply and the `Watchdog` ping, and systemd's real timing (`WatchdogSec`, `RestartSec`).
- `Reject(WRONG_SEQ)` for a seq higher than any sent.
- The pixels `draw()` makes, the MoQ video track and the tab's `/view` poll.
- Floor-reference rejects, beyond counting them as invalid D3-G replies.
- The planner's correctness.

A pass covers this model within these bounds, not the running system.

## Coverage record

The check drives two reducers through the same properties. `model/design_core.py` is docs/pi160-core.md as written. `model/impl_core.py` drives the real `topst_nav.core.state.step()` and `gate.py` from private copies compiled from `src/`, with `decode_strict`, `parse_aig`, `parse_d3`, `plan` and `to_points` faked so each board reply kind and route is one ASCII token. Run it from the repo root with `uv run python -I .claude/skills/prove-nav-gate/model/check.py --impl impl_core --mutants` (about 95 seconds, 1.57 million states). Its eight mutants are text edits to the copied source, named as in `design_core`; an edit whose text is gone stops the run.

| Check part | Real code it drives | Covers |
| --- | --- | --- |
| `design_core._complete_pair` | `state._planned`, `route_visible`; `gate.gate_after`, `gate_open` | Core › `route_visible`, `gate_after`, Rules › Plan and draw in step(), Empty list |
| `design_core._hold`, `_draw` | `state._outcome`, `_hold`, `_publish` | Core › Rules › Every frame drawn (a held frame is drawn without the route in the step that holds it) |
| `design_core._next` (`aig` person) | `state._outcome` (person check before D3-G's slot) | Core › Rules › Early person stop |
| `design_core._next` (`frame` busy guard), `State.pend` | `state._on_frame` (both pendings `None`), `_on_reply` (`owed`) | Core › Types `aig_pending`, `d3_pending`; Rules › Every frame drawn (inflight only when both boards are free) |
| `design_core._next` (reply not matching inflight) | `state._on_reply` (stale branch), `_on_tick` | Core › Rules › Stale results, Board timeout (a late reply only frees its board) |
| `design_core.step` (`cmd`), `_next` (`ended`), `_fresh_process` | `state._restart`, `_capture_ended`, `init`; `impl_core.step` maps `Exit` to `init()` with the next session | Core › Rules › Commands, Restart, Session, Capture transitions |
| `design_core._next` (`frame` outside LIVE, `started` in LIVE) | `state._RULES` and the ignore path in `step` | Core › Rules › Capture transitions (events no rule names for the state are ignored) |
| `design_core.step` (`Watchdog`, `quiet`, `watchdog_expired`) | `state.step` (Watchdog only after a LIVE `PublishFrame`) | Core › Rules › Watchdog (in LIVE only a drawing step pings; in STARTING nothing does, so systemd restarts a stuck capture) |
| `design_core.FRESH`, `CLEAN_PAIRS_TO_RESUME` | `Budgets()` defaults; one window = `frame_fresh_ns` | Core › `Budgets` (`frame_fresh_ms`, `clean_pairs_to_resume`) |

`impl_core` time mapping: a frame in window `w` has `captured_ns = w * frame_fresh_ns`. The model's `tick` steps a real `Tick` that must not hold anything (1 ns before the inflight frame's board deadline, or the next window's start), so a pair can still complete windows after its capture; `timeout` steps a `Tick` past the deadline. The state key leaves out `rejects` and the drawn frame's view facts; a step that changes only those reports an extra `UnkeyedChange` effect, so an ignored event that changes them still fails unlisted-event-changes-nothing.

**Last confirmed in sync:** 2026-12-20, against the Claude Doc's Core tab (node `b694729e-86f1`) at rev 435, which docs/pi160-core.md was written from on 2026-12-21: the seven Gate promises, Types (`aig_pending`, `d3_pending`, `drawn`, `draw()`, the events and effects), Rules › Budgets, Early person stop, Plan and draw in step(), Empty list, Every frame drawn, Commands, Restart, Session, Capture transitions, Watchdog, Stale results and Board timeout. Rev 433 restores one sentence in Rules › Restart that the model's `_fresh_process` rests on (a new process starts with a new session, capture STARTING, nothing inflight or drawn, both boards free and the gate count at 0). An ignored event's `step()` emits only `PublishView`, which the model does not track (Not covered). Verification tab (`2ed7fbc7-34c0`) at rev 363, now docs/verification.md. Real core: `src/topst_nav/core/state.py` and `gate.py` as committed at 526c03e on branch `build/2026-12-20`, with no uncommitted changes under `src/topst_nav/core/`; `impl_core` PASS, 1,571,677 states, 11/11 witnesses, all eight mutants caught (rerun 2026-12-21 after frames are offered while a board is busy and boards-free-before-send judges `SendToBoards`; `design_core` PASS, 1,106,161 states). Record the commit here when you move this line. Move this line forward only after you have reread [docs/pi160-core.md](../../../docs/pi160-core.md) and [docs/verification.md](../../../docs/verification.md) and confirmed that the model still says what they say.

## Keeping it in step

- **The Core tab changes.** Read its rev. If it is newer than the rev above, compare the rules in the coverage table. Update the model, run `--mutants`, then move the sync line.
- **An intended behavior change.** Change the model first, then decide whether a property changes too. A property only changes when the Core tab's promise changes, never to make a run pass.
- **The real core (landed 2026-12-20).** `model/impl_core.py` is in place. To redo it: `model/impl_core.py` next to the model. It must expose the same names (`BOUNDS`, `FRESH`, `CLEAN_PAIRS_TO_RESUME`, `init`, `events`, `step`, `obs`) by calling `topst_nav.core.state.step` with an injected `now_ns` and the `Budgets` defaults, and map `Exit(...)` to a fresh `init()` with the next session. Its `obs` must report `capture`, `session`, `now`, `inflight`, `pend` and `drawn` in the model's shapes. Run it with `check.py --impl impl_core --mutants`. The mutants live in `design_core`, so prove that the real core can fail by breaking one rule in a scratch copy of the core and watching the check catch it. Then point the coverage record at the real files.
- **Why not TLA+.** This Server has no Java runtime, and TLA+ would need a JDK and a download. The rebuild's core is pure Python, so this explorer can later drive the real `step()`, which a TLA+ model never could. If the team adopts TLA+, the same seven properties carry over as invariants. Read its results with `/pstack:statechart`.
- After changes that skipped this check, run `/pstack:maintain-formal-verification-skill`.
