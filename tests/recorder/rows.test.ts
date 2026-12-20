// Message to row, NULL rules, rejects, redelivery and duplicates (design doc › Verification › Recorder,
// NATS publisher; Mac mini › Protobuf plan › Field to column mapping; Recorder › Consumer).
import { afterEach, beforeAll, beforeEach, describe, expect, setDefaultTimeout, test } from "bun:test";
import type { HeartbeatLine, SignalLine } from "../../recorder/contracts.ts";
import {
  admin,
  Consumer,
  detections,
  durable,
  GRID_SUBJECT,
  gridBytes,
  heartbeatBytes,
  newSession,
  PERSON,
  piNow,
  publishCore,
  publishJs,
  ready,
  reset,
  ROUTE,
  sendGrid,
  sendSignal,
  sessions,
  settled,
  SIGNAL,
  SIGNAL_SUBJECT,
  signalBytes,
  traffic,
  waitFor,
} from "./harness.ts";

let consumer: Consumer;

setDefaultTimeout(20_000);
beforeAll(ready);
beforeEach(async () => {
  await reset();
  consumer = await new Consumer().started();
});
afterEach(async () => {
  expect(await consumer.stop()).toBe(0); // SIGTERM is TOPST_CON_EXIT_OK
});

const signalLines = () => consumer.lines.filter((l): l is SignalLine => l.kind === "signal");

describe("GridState to experiment.detections", () => {
  test("every field lands in its column, with event_id from Nats-Msg-Id", async () => {
    const session = newSession();
    const before = Date.now();
    const event_id = crypto.randomUUID();
    const captured = piNow();
    publishJs(
      GRID_SUBJECT,
      gridBytes({
        event_id: crypto.randomUUID(), // the body's copy is ignored: the header names the event
        session_id: session,
        frame_seq: 41,
        captured_at_ms: captured,
        person: PERSON.SEEN,
        obstacle_count: 7,
        route: ROUTE.HIDDEN,
      }),
      event_id,
    );
    const [row] = await waitFor("the row", detections);
    const [rec] = await sessions();
    expect(row).toMatchObject({
      event_id,
      session,
      session_id: rec!.id,
      frame_seq: 41,
      captured_ms: captured,
      obstacle_count: 7,
      person_detected: true,
      route_status: "HIDDEN",
      route_points: [],
    });
    expect(row!.received_ms).toBeGreaterThanOrEqual(before);
    expect(row!.received_ms).toBeLessThanOrEqual(Date.now());
    const [cam] = await admin`SELECT cam_id FROM experiment.detections`;
    expect(cam.cam_id).toBe("grid-cam");
    expect((await admin`SELECT count(*)::int AS n FROM experiment.event_ids WHERE event_id = ${event_id}::uuid`)[0].n).toBe(1);
  });

  test("unknowns to NULL: PERSON_UNKNOWN and no obstacle_count store NULL, never 0; ROUTE_UNKNOWN stores 'UNKNOWN'", async () => {
    sendGrid(newSession(), 0, { person: PERSON.UNKNOWN, obstacle_count: undefined, route: ROUTE.UNKNOWN });
    const [row] = await waitFor("the row", detections);
    expect(row!.person_detected).toBeNull();
    expect(row!.obstacle_count).toBeNull();
    expect(row!.route_status).toBe("UNKNOWN");
  });

  test("a known zero stays 0, PERSON_NONE stays false", async () => {
    sendGrid(newSession(), 0, { person: PERSON.NONE, obstacle_count: 0 });
    const [row] = await waitFor("the row", detections);
    expect(row!.obstacle_count).toBe(0);
    expect(row!.person_detected).toBe(false);
  });

  test("route points: READY keeps the list in order, HIDDEN stores [], READY with no points is terminated", async () => {
    const points: [number, number][] = [[0, 0], [1, 1], [2, 3.5], [5, 6], [8, 10]];
    const s = newSession();
    sendGrid(s, 0, { route: ROUTE.READY, route_points: points });
    sendGrid(s, 1, { route: ROUTE.HIDDEN });
    sendGrid(s, 2, { route: ROUTE.READY, route_points: [] });
    await settled();
    const rows = await detections();
    expect(rows.map((r) => [r.frame_seq, r.route_status, r.route_points])).toEqual([
      [0, "READY", points],
      [1, "HIDDEN", []],
    ]);
    expect(consumer.rejects).toBe(1);
    expect(consumer.stderr).toContain("SQLSTATE 23514");
    expect(durable()).toMatchObject({ pending: 0, ack_pending: 0, redelivered: 0 });
  });

  test("frame_seq back at 0 in a new session is stored", async () => {
    const a = newSession(), b = newSession();
    sendGrid(a, 0);
    sendGrid(a, 1);
    sendGrid(b, 0);
    await waitFor("three rows", async () => (await detections()).length === 3);
    expect((await detections()).map((r) => [r.session, r.frame_seq])).toEqual([[a, 0], [a, 1], [b, 0]]);
  });
});

describe("SignalState to experiment.traffic and its ConsumerLine", () => {
  test("every stored field lands in its column, and the line carries the row's received_at", async () => {
    const sent = sendSignal({ signal: SIGNAL.GREEN, remaining_s: 4, signal_conf: 0.5, frame_seq: 9 });
    const [row] = await waitFor("the row", traffic);
    expect(row).toMatchObject({
      node_id: "hh-01",
      frame_seq: 9,
      captured_ms: sent.ts_ms,
      signal: "GREEN",
      remaining_seconds: 4,
      confidence: 0.5,
    });
    const [line] = await waitFor("the line", signalLines);
    expect(line).toEqual({
      kind: "signal",
      node_id: "hh-01",
      signal: "GREEN",
      remaining_seconds: 4,
      confidence: 0.5,
      frame_seq: 9,
      captured_at_ms: sent.ts_ms,
      received_at_ms: row!.received_ms,
    });
    const [cam] = await admin`SELECT cam_id FROM experiment.traffic`;
    expect(cam.cam_id).toBe("traffic-cam");
    expect(await sessions()).toEqual([]); // a light row binds no recording
  });

  test("remaining_s -1 stores a NULL remaining_seconds", async () => {
    sendSignal({ signal: SIGNAL.RED, remaining_s: -1, signal_conf: 0.8 });
    const [row] = await waitFor("the row", traffic);
    expect(row!.remaining_seconds).toBeNull();
    expect(row!.confidence).toBeCloseTo(0.8, 6);
    expect((await waitFor("the line", signalLines))[0]!.remaining_seconds).toBeNull();
  });

  test("unknowns to NULL: SIGNAL_UNKNOWN stores 'UNKNOWN' with NULL remaining_seconds and confidence", async () => {
    sendSignal({ signal: SIGNAL.UNKNOWN, remaining_s: -1, signal_conf: 0.7 });
    sendSignal({ signal: SIGNAL.UNKNOWN, remaining_s: 5, signal_conf: 0.7 }); // whatever signal-node sent
    await waitFor("two rows", async () => (await traffic()).length === 2);
    for (const row of await traffic()) {
      expect(row).toMatchObject({ signal: "UNKNOWN", remaining_seconds: null, confidence: null });
    }
    const lines = await waitFor("two lines", () => signalLines().length === 2 && signalLines());
    for (const l of lines) expect(l).toMatchObject({ signal: "UNKNOWN", remaining_seconds: null, confidence: null });
  });

  test("no old checks: a timer over 10 s is stored", async () => {
    sendSignal({ signal: SIGNAL.RED, remaining_s: 25 });
    sendSignal({ signal: SIGNAL.GREEN, remaining_s: 99 });
    await waitFor("two rows", async () => (await traffic()).length === 2);
    expect((await traffic()).map((r) => r.remaining_seconds)).toEqual([25, 99]);
  });

  test("a remaining_s past smallint (SQLSTATE 22003) is terminated, never redelivered", async () => {
    sendSignal({ remaining_s: 40000 });
    sendSignal({ remaining_s: 3 });
    await settled();
    expect((await traffic()).map((r) => r.remaining_seconds)).toEqual([3]);
    expect(consumer.stderr).toContain("SQLSTATE 22003");
    expect(durable()).toMatchObject({ redelivered: 0 });
    expect(signalLines().map((l) => l.remaining_seconds)).toEqual([3]); // no line for a reject
  });

  test("frame_seq back at 0 after a signal-node restart is stored", async () => {
    sendSignal({ frame_seq: 0 });
    sendSignal({ frame_seq: 1 });
    sendSignal({ frame_seq: 0 }); // restarted node: new ts_ms, frame_seq again 0
    await waitFor("three rows", async () => (await traffic()).length === 3);
    expect((await traffic()).map((r) => r.frame_seq)).toEqual([0, 1, 0]);
  });

  test("a redelivered reading is dropped by its row key, and prints no second line", async () => {
    const s = { node_id: "hh-01", ts_ms: piNow(), signal: SIGNAL.RED, remaining_s: 6, signal_conf: 0.9, frame_seq: 3 };
    publishJs(SIGNAL_SUBJECT, signalBytes(s));
    publishJs(SIGNAL_SUBJECT, signalBytes(s)); // no Nats-Msg-Id, so JetStream keeps both
    await settled();
    expect(await traffic()).toHaveLength(1);
    expect(signalLines()).toHaveLength(1);
  });
});

describe("Heartbeat", () => {
  test("each one becomes a line with the consumer's stamp, and nothing is stored", async () => {
    const before = Date.now();
    publishCore("hb.hh-01", heartbeatBytes({ node_id: "hh-01", ts_ms: 1234, online: true, fps: 9.5 }));
    publishCore("hb.hh-01", heartbeatBytes({ node_id: "hh-01", ts_ms: 1235, online: false, fps: NaN }));
    const lines = await waitFor("two heartbeat lines", () => {
      const hb = consumer.lines.filter((l): l is HeartbeatLine => l.kind === "heartbeat");
      return hb.length === 2 && hb;
    });
    expect(lines.map(({ received_at_ms, ...rest }) => rest)).toEqual([
      { kind: "heartbeat", node_id: "hh-01", online: true, fps: 9.5, ts_ms: 1234 },
      { kind: "heartbeat", node_id: "hh-01", online: false, fps: null, ts_ms: 1235 },
    ]);
    for (const l of lines) {
      expect(l.received_at_ms).toBeGreaterThanOrEqual(before);
      expect(l.received_at_ms).toBeLessThanOrEqual(Date.now());
    }
    expect(await traffic()).toEqual([]);
    expect(await detections()).toEqual([]);
  });
});

describe("rejects and redelivery", () => {
  test("a message that does not decode is terminated, logged and counted; it never becomes a row with zeros", async () => {
    publishJs(GRID_SUBJECT, new Uint8Array([0xff, 0xff, 0xff, 0xff, 0x0f]), crypto.randomUUID());
    publishJs(SIGNAL_SUBJECT, new Uint8Array([0xff, 0xff, 0xff, 0xff, 0x0f]));
    sendGrid(newSession(), 0, { event_id: undefined }); // a GridState with no usable Nats-Msg-Id
    publishJs(GRID_SUBJECT, gridBytes({ event_id: "", session_id: newSession(), frame_seq: 0, captured_at_ms: piNow() }));
    await settled();
    expect(await detections()).toEqual([]);
    expect(await traffic()).toEqual([]);
    expect(consumer.rejects).toBe(4);
    expect(consumer.stderr).toContain("does not decode");
    expect(consumer.stderr).toContain("Nats-Msg-Id is not a uuid");
    expect(durable()).toMatchObject({ redelivered: 0, ack_pending: 0 });
  });

  test("a save that can never succeed by retrying (SQLSTATE 42501) is terminated, counted and never redelivered", async () => {
    await admin`REVOKE INSERT ON experiment.traffic FROM recorder`;
    try {
      sendSignal({ remaining_s: 8 });
      await waitFor("the reject", () => consumer.rejects >= 1);
      expect(consumer.stderr).toContain("SQLSTATE 42501");
    } finally {
      await admin`GRANT INSERT ON experiment.traffic TO recorder`;
    }
    sendSignal({ remaining_s: 3 });
    await waitFor("the row after the grant", async () => (await traffic()).length === 1);
    await settled();
    expect((await traffic()).map((r) => r.remaining_seconds)).toEqual([3]);
    expect(consumer.rejects).toBe(1);
    expect(durable()).toMatchObject({ redelivered: 0 });
  });

  test("a stored message is acked and never redelivered", async () => {
    sendGrid(newSession(), 0);
    sendSignal();
    await settled();
    await Bun.sleep(300);
    expect(durable()).toMatchObject({ pending: 0, ack_pending: 0, redelivered: 0, delivered: 2 });
  });
});

describe("each event_id is stored once", () => {
  test("a repeat inside the JetStream window is dropped by JetStream", async () => {
    const s = newSession();
    const g = { event_id: crypto.randomUUID(), session_id: s, frame_seq: 0, captured_at_ms: piNow() };
    expect(publishJs(GRID_SUBJECT, gridBytes(g), g.event_id).duplicate).toBe(false);
    expect(publishJs(GRID_SUBJECT, gridBytes(g), g.event_id).duplicate).toBe(true);
    await settled();
    expect(await detections()).toHaveLength(1);
  });

  test("a repeat after the window is dropped by the event_ids claim", async () => {
    await consumer.stop();
    await reset(300); // a 300 ms duplicate window
    consumer = await new Consumer().started();
    const g = { event_id: crypto.randomUUID(), session_id: newSession(), frame_seq: 0, captured_at_ms: piNow() };
    publishJs(GRID_SUBJECT, gridBytes(g), g.event_id);
    await waitFor("the row", detections);
    await Bun.sleep(600);
    expect(publishJs(GRID_SUBJECT, gridBytes(g), g.event_id).duplicate).toBe(false);
    await settled();
    expect(durable()?.delivered).toBe(2);
    expect(await detections()).toHaveLength(1);
    expect(consumer.rejects).toBe(0);
  });
});
