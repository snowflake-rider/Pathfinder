# topst-rebuild

A from-scratch rebuild of topst-mini navigation: Python on Pi160, C on AI-G, Python on D3-G, and the Mac side in Bun and C.

- **Spec:** the design doc ("Pathfinder navigation design", a Claude Doc). The doc owns the design and the rules; the code owns the exact values. Overview › Lookup says which tab answers which question and where its values live in the code.
- **Build plan:** [BUILD_PLAN.md](BUILD_PLAN.md): packages P0 to P7, who owns which files, and the priority order.
- **Rules for agents:** [CLAUDE.md](CLAUDE.md).
- **Toolchain:** Python through uv (3.13), TypeScript through bun, NATS clients in C on nats.c. `make verify` runs everything.

Every folder has a README.md naming what it holds, the package that owns it, the doc tab that specifies it, and the command that checks it.

| Folder | Holds |
| --- | --- |
| `src/topst_nav/` | Pi160 worker: `core/` (pure reducer), `io/` (shell), `replay/` (fakes) |
| `boards/` | AI-G C worker and D3-G floor worker |
| `protocol/`, `proto/` | Board wire constants; protobuf messages and event_id |
| `nats/` | C NATS publisher (Pi160) and consumer (Mac) |
| `recorder/` | Bun server, session API, SQL |
| `ui/` | Viewer page |
| `deploy/` | systemd unit |
| `tests/` | Every non-C test |
| `.claude/skills/` | `prove-nav-gate`, `verify-topst-nav` |
| `diagrams/` | Diagram sources |
