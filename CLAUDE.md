# Pathfinder

## How to work

### Poteto mode is always on

Work in pstack's poteto mode in every session and on every request, whether or not the user typed `/pstack:poteto-mode`. The `Skill` tool refuses most pstack skills, so read the files instead. `<pstack>` is the newest version folder under `~/.claude/plugins/cache/cursor-plugins/pstack/`.

1. At the start of the session, read `<pstack>/docs/harness/claude-code.md`, then `<pstack>/skills/poteto-mode/SKILL.md` and `<pstack>/skills/poteto-mode/worker.md`. Follow them.
2. For each request, pick the matching playbook in `<pstack>/skills/poteto-mode/playbooks/` and read the leaf `SKILL.md` of every principle you apply.
3. Take the model and effort for each role from `~/.claude/rules/pstack-models.md`.

When a request also fits another pstack skill, read its `SKILL.md` and follow it:

| Request | Command |
| --- | --- |
| Design, types, module boundaries | `/pstack:architect` |
| Wide reads, coverage, parallel checks | `/pstack:swarm` |
| Bug | `/pstack:principle-fix-root-causes`, then `/pstack:tdd` if a cheap test exists |
| "How does X work" / "why is X like this" | `/pstack:how` / `/pstack:why` |
| Before saying done | `/pstack:principle-prove-it-works` |

### Split every request into parallel subtasks

This is required for every request. Do it before any other work.

1. **Split.** Break the request into subtasks that can run at the same time. List them in the task list before you spawn anything.
2. **Make them exclusive.** Each subtask owns its own files or question. No two subtasks write the same file. No subtask needs another's result. If two pieces touch the same file, or one needs the other's output, merge them into one subtask (`pstack:principle-separate-before-serializing-shared-state`).
3. **Fan out in one message.** Send one subagent per subtask, all in a single message so they run in parallel. Use `pstack:poteto-agent` with the model and effort from `~/.claude/rules/pstack-models.md`. Use `Explore` for read-only work.
4. **Write standalone briefs.** The first line of every brief is `Read <pstack>/skills/poteto-mode/worker.md before anything else.` Then give the goal, the exact files or tab it owns, what it must not touch, how to verify, and what to report.
5. **Keep the main thread for judgment.** Subagents read and write. The main thread merges their summaries, not raw file dumps, and reviews each result itself (`pstack:principle-guard-the-context-window`).
6. **Verify last.** One final check over the combined result runs after every subtask finishes, never in parallel with them.

Skip the split only when the whole request takes a handful of tool calls. Then do it inline, and say in one line why.

## Project

Pathfinder is BEV-CAM navigation across four machines: Python on Pi160, C on AI-G (YOLOv8s), Python on D3-G (OpenCV), and Bun and C on the Mac mini recorder. `make verify` passes and the replay runs end to end on this Mac. It never runs on the real machines: every machine, camera, Ethernet link and the Wi-Fi link between Pi160 and the Mac is taken to work 100%, and by the user's decision (2026-12-20) nothing is designed or tested for a Wi-Fi drop. Software faults are still handled. Keep this framing out of READMEs and `docs/`.

### What to read

1. **Design (single source of truth): [`docs/`](docs/README.md)**, Korean Markdown, one file per topic:
   - `overview.md`: goal, machines, key decisions, defaults you can change
   - `architecture.md`: every flow step by step, who owns what
   - `pi160-core.md`, `pi160-worker.md`, `pi160-service.md` (systemd and Beszel monitoring)
   - `boards.md`: AI-G, D3-G, floor detection, launch
   - `viewer.md`, `mac-mini.md` (recorder, NATS path, protobuf), `traffic.md`
   - `verification.md`: what each check proves and how to run it
2. **History (read only):** the older [Claude Doc](https://claude.ai/artifact/XkvQbdonpSkA6C1KJfMeih), read with the Claude Docs connector, never web-fetched. It keeps the decision history, the Review proofs and the 2026-12-20 build record. Use it only when a task needs that history; `docs/` wins where they differ. Never link it from READMEs or `docs/`.
3. **The original system (read only):** `/Users/snowflake/Workspace/topst-mini`. Start with its `AGENTS.md`, then `docs/architecture.md` and `issues/`. Never edit it from here.

Read only the docs file the task needs.

### Rules that never relax

- Use BEV-CAM only. Never start, stream or use the rover's front camera.
- Keep `path: []` and `motion_clearance: null`. Nothing commands rover motion.
- Each search uses every D3-G region from the same JPEG. AI-G reports people only and never adds obstacles. An empty D3-G list blocks the search. Never substitute an earlier layout. The empty-floor reference is calibration, not a layout: it may add obstacles or reject a frame, never mark space as free.
- No traffic light reading ever affects a navigation decision.
- A person, a stale input, or a missing or invalid reply hides the route. It returns after three fresh, person-free pairs in a row.
- All navigation state lives in `NavState` and changes only through `step()`. `core/` is pure: no I/O, no clock reads.

### Design changes

When the design changes, edit the `docs/` file that owns the topic, in Korean, core content only (no history, debates or open questions). It is the only place the design lives. Folder READMEs link to `docs/`; keep those links current when a file moves.
