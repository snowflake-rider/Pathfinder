# proto

`crosswalk.proto` (GridState; SignalState and Heartbeat copied from signal-node) and `event_id.py` (uuid5).

- **Owner:** P0 (BUILD_PLAN.md)
- **Spec:** design doc › Mac mini › Protobuf plan, Mac mini › NATS path. The doc is the source of truth; this file only points to it.
- **Check:** `make proto && uv run pytest tests/test_contracts.py`
