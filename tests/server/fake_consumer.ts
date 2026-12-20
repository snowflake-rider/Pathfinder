// A fake nats/consumer: prints ConsumerLines (and one line that is not one), then exits 75 like a lost database.
const lines = [
  { kind: "heartbeat", node_id: "hh-01", online: true, fps: 9.5, ts_ms: 5, received_at_ms: 1000 },
  "this is not json",
  {
    kind: "signal",
    node_id: "hh-01",
    signal: "RED",
    remaining_seconds: null,
    confidence: 0.75,
    frame_seq: 0,
    captured_at_ms: 6,
    received_at_ms: 1001,
  },
  { kind: "signal", node_id: "hh-01", signal: "PURPLE", remaining_seconds: 1, confidence: 1, frame_seq: 1, captured_at_ms: 7, received_at_ms: 1002 },
];
for (const l of lines) process.stdout.write(`${typeof l === "string" ? l : JSON.stringify(l)}\n`);
process.exit(75);
