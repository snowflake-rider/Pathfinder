# publisher

The Pi160 GridState publisher: a child of the worker. Reads length-prefixed GridState from stdin, keeps a 3600-message queue, publishes to JetStream with `Nats-Msg-Id` = event_id, flushes and exits on stdin EOF.

- **Owner:** P5 (BUILD_PLAN.md)
- **Spec:** design doc › Mac mini › NATS path › Publisher and transport. The doc is the source of truth; this file only points to it.
- **Check:** `make -C nats test`
