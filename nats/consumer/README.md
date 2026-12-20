# consumer

The Mac recorder consumer: a child of Bun. Reads CROSSWALK and `hb.>` as `recorder`, stamps `received_at`, writes rows through libpq, acks after save, terminates SQLSTATE class 23, and prints a `ConsumerLine` JSON per SignalState and Heartbeat.

- **Owner:** P5 (BUILD_PLAN.md)
- **Spec:** design doc › Mac mini › Recorder › Consumer. The doc is the source of truth; this file only points to it.
- **Check:** `make -C nats test`
