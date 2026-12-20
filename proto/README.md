# proto

`crosswalk.proto` (GridState; SignalState and Heartbeat copied from signal-node) and `event_id.py` (uuid5).

- **Owner:** P0 (BUILD_PLAN.md)
- **Spec:** design doc › Mac mini › Protobuf plan, Mac mini › NATS path. The doc owns the design and the rules; the code owns the exact values.
- **Check:** `make proto && uv run pytest tests/test_contracts.py`
