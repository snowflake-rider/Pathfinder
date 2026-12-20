# recorder tests

Sessions, `experiment.bind`, Restart, and rows end to end through `nats/consumer`.

- **Owner:** P5 (BUILD_PLAN.md)
- **Spec:** design doc › Verification › Recorder. The doc is the source of truth; this file only points to it.
- **Check:** `make services-up && bun test tests/recorder`
