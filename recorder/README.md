# recorder

The Mac side: one Bun process (`main.ts`, `http.ts`, `session.ts`) that serves the page and spawns `nats/consumer`; `schema.sql` and `bind.sql` for TimescaleDB; `compose.yml` for local NATS and TimescaleDB.

| File | Owner |
| --- | --- |
| `schema.sql`, `contracts.ts` | P0 |
| `bind.sql`, `compose.yml` | P5 |
| `main.ts`, `http.ts`, `session.ts` | P6 |

- **Owner:** P0, P5, P6 (per file) (BUILD_PLAN.md)
- **Spec:** design doc › Mac mini, Mac mini › Recorder, Viewer › Routes. The doc owns the design and the rules; the code owns the exact values.
- **Check:** `make services-up && bun test tests/recorder tests/server`
