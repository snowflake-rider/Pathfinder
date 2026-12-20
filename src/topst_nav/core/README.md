# core

The pure navigation core. All state is `NavState` and changes only through `step()`. No I/O, no clock reads.

| File | Owner |
| --- | --- |
| `ids.py`, `budgets.py`, `protocol.py` | P0 |
| `state.py`, `gate.py`, `replies.py`, `frame.py` | P1 |
| `plan.py`, `grid.py` | P2 |
| `floor.py` | P3 |

P0 writes every file as typed stubs first; each stub carries `# OWNER: Pn`.

- **Owner:** P0, P1, P2, P3 (per file) (BUILD_PLAN.md)
- **Spec:** design doc › Pi160 › Core, Boards › Floor detection. The doc is the source of truth; this file only points to it.
- **Check:** `uv run pytest tests/core`, then the gate model
