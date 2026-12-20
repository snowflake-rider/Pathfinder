# replay

Fakes for running the worker on this Mac: fake camera, fake boards, null video sink, fake NATS publisher, and the replay runner. `scenarios.py` holds the scenario names.

- **Owner:** P4; `scenarios.py` is P0's (BUILD_PLAN.md)
- **Spec:** design doc › Verification › Build order, Pi160 › Worker. The doc is the source of truth; this file only points to it.
- **Check:** `make replay SCENARIO=clear`, then `curl -s 127.0.0.1:8766/view`
