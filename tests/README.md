# tests

Every test outside the C folders. `conftest.py` and `test_contracts.py` are P0's.

| Folder | Owner | Runs with |
| --- | --- | --- |
| `core/` | P1, P2, P3 (per file) | `uv run pytest` |
| `io/` | P4 | `uv run pytest` |
| `parity/` | P2, P3 (per file) | `uv run pytest` |
| `boards/` | P3 | `uv run pytest` |
| `e2e/`, `traffic/` | P7 | `uv run pytest` |
| `recorder/` | P5 | `bun test` |
| `server/`, `ui/` | P6 | `bun test` |
| `fixtures/` | P0 | — |

- **Owner:** P0 (shared files), then per folder (BUILD_PLAN.md)
- **Spec:** design doc › Verification. The doc is the source of truth; this file only points to it.
- **Check:** `make verify`
