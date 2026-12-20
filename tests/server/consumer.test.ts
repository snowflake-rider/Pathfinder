import { describe, expect, test } from "bun:test";
import { fileURLToPath } from "node:url";
import type { ConsumerLine } from "../../recorder/contracts.ts";
import { parseConsumerLine, superviseConsumer } from "../../recorder/main.ts";

const fake = fileURLToPath(new URL("./fake_consumer.ts", import.meta.url));

async function until(cond: () => boolean, ms = 3000) {
  const end = Date.now() + ms;
  while (!cond()) {
    if (Date.now() > end) throw new Error("timed out");
    await Bun.sleep(10);
  }
}

describe("consumer child", () => {
  test("its ConsumerLines reach Bun, other lines are dropped, and it is respawned after it exits", async () => {
    const lines: ConsumerLine[] = [];
    const logs: string[] = [];
    const c = superviseConsumer({
      cmd: [process.execPath, fake],
      onLine: (l) => lines.push(l),
      log: (m) => logs.push(m),
      respawnMs: 20,
    });
    await until(() => lines.length >= 4);
    c.stop();
    expect(lines.slice(0, 2)).toEqual([
      { kind: "heartbeat", node_id: "hh-01", online: true, fps: 9.5, ts_ms: 5, received_at_ms: 1000 },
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
    ]);
    expect(logs.filter((m) => m.includes("exited with status 75")).length).toBeGreaterThanOrEqual(1);
    expect(logs.filter((m) => m.includes("dropped")).length).toBeGreaterThanOrEqual(2);
  });

  test("a missing binary is reported once and never throws", async () => {
    const logs: string[] = [];
    const c = superviseConsumer({
      cmd: ["/nonexistent/topst-consumer"],
      onLine: () => {},
      log: (m) => logs.push(m),
      respawnMs: 10,
    });
    await Bun.sleep(60);
    c.stop();
    expect(logs).toEqual([expect.stringContaining("/nonexistent/topst-consumer is missing")]);
  });
});

describe("parseConsumerLine", () => {
  test("keeps NULLs, refuses unknown colours and kinds", () => {
    const ok = '{"kind":"signal","node_id":"a","signal":"UNKNOWN","remaining_seconds":null,"confidence":null,"frame_seq":0,"captured_at_ms":1,"received_at_ms":2}';
    expect(parseConsumerLine(ok)).toMatchObject({ signal: "UNKNOWN", remaining_seconds: null, confidence: null });
    expect(parseConsumerLine(ok.replace("UNKNOWN", "BLUE"))).toBeNull();
    expect(parseConsumerLine('{"kind":"grid","node_id":"a","received_at_ms":1}')).toBeNull();
    expect(parseConsumerLine("null")).toBeNull();
    expect(parseConsumerLine('{"kind":"heartbeat","node_id":"a","online":"yes","fps":1,"ts_ms":1,"received_at_ms":1}')).toBeNull();
  });
});
