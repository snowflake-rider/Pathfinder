# io

The I/O shell around the core: `capture`, `boards`, `http`, `runtime`, `video`, `nats`, `notify`. It feeds events to `step()` and carries out its effects.

- **Owner:** P4 (BUILD_PLAN.md)
- **Spec:** design doc › Pi160 › Worker, Pi160 › Service. The doc is the source of truth; this file only points to it.
- **Check:** `uv run pytest tests/io`
