import { describe, expect, test } from "bun:test";
import type { HeartbeatLine, SignalLine } from "../../recorder/contracts.ts";
import { SignalBook } from "../../recorder/http.ts";

const sig = (node_id: string, signal: SignalLine["signal"], remaining: number | null = 5): SignalLine => ({
  kind: "signal",
  node_id,
  signal,
  remaining_seconds: remaining,
  confidence: signal === "UNKNOWN" ? null : 0.8,
  frame_seq: 1,
  captured_at_ms: 99_999_999,
  received_at_ms: 1,
});
const hb = (node_id: string, online: boolean): HeartbeatLine => ({
  kind: "heartbeat",
  node_id,
  online,
  fps: 10,
  ts_ms: 99_999_999,
  received_at_ms: 1,
});

describe("GET /signal online rule", () => {
  test("null before the first SignalState, even with heartbeats", () => {
    const book = new SignalBook();
    expect(book.view(0)).toBeNull();
    book.apply(hb("hh-01", true), 0);
    expect(book.view(0)).toBeNull();
  });

  test("offline after 2 s with no new line from that node, on the Server clock", () => {
    const book = new SignalBook();
    book.apply(sig("hh-01", "GREEN"), 10_000);
    expect(book.view(11_999)?.online).toBe(true);
    expect(book.view(12_000)?.online).toBe(false);
  });

  test("a heartbeat counts as a new line and keeps the light online", () => {
    const book = new SignalBook();
    book.apply(sig("hh-01", "RED"), 0);
    book.apply(hb("hh-01", true), 1_500);
    expect(book.view(3_000)).toMatchObject({ signal: "RED", online: true });
    expect(book.view(3_500)?.online).toBe(false);
  });

  test("a heartbeat with online=false greys the light at once", () => {
    const book = new SignalBook();
    book.apply(sig("hh-01", "RED"), 0);
    book.apply(hb("hh-01", false), 100);
    expect(book.view(200)?.online).toBe(false);
    book.apply(hb("hh-01", true), 300);
    expect(book.view(400)?.online).toBe(true);
  });

  test("the Pi 5 clock in the line is never compared with the Server clock", () => {
    const book = new SignalBook();
    book.apply(sig("hh-01", "GREEN"), 50);
    expect(book.view(60)?.online).toBe(true);
  });

  test("reports the newest SignalState across nodes, with that node's online state", () => {
    const book = new SignalBook();
    book.apply(sig("hh-01", "RED"), 0);
    book.apply(sig("hh-02", "GREEN", null), 1_000);
    expect(book.view(1_100)).toEqual({
      node_id: "hh-02",
      signal: "GREEN",
      remaining_seconds: null,
      confidence: 0.8,
      received_at_ms: 1,
      online: true,
    });
  });
});
