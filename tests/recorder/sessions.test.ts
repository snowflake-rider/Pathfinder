// Recordings, experiment.bind, the Restart's close-and-open and the timeline
// (design doc › Verification › Recorder; Mac mini › Recorder › Recording identity, Session API, Light rows).
// The Restart is the harness's copy of what recorder/session.ts runs once Pi160 answers Ok.
import { afterEach, beforeAll, beforeEach, describe, expect, setDefaultTimeout, test } from "bun:test";
import {
  admin,
  Consumer,
  CONSUMER_BIN,
  deleteStream,
  detections,
  durable,
  NATS_RECORDER,
  newSession,
  PG_RECORDER,
  ready,
  recorder,
  reset,
  restart,
  sendGrid,
  sendSignal,
  sessions,
  settled,
  traffic,
  waitFor,
} from "./harness.ts";

let consumer: Consumer | null;

setDefaultTimeout(20_000);
beforeAll(ready);
beforeEach(async () => {
  await reset();
  consumer = await new Consumer().started();
});
afterEach(async () => {
  if (consumer) expect(await consumer.stop()).toBe(0);
});

const rowCount = async (n: number) => waitFor(`${n} grid rows`, async () => (await detections()).length === n);
/** Each row joins the recording whose stream_id is its own session. */
async function everyRowInItsSession(): Promise<void> {
  const [bad] = await admin`
    SELECT count(*)::int AS n FROM experiment.detections d
    JOIN experiment.sessions s ON s.id = d.session_id
    WHERE s.stream_id IS DISTINCT FROM d.session`;
  expect(bad.n).toBe(0);
}

describe("recording identity", () => {
  test("boot with no tab: the first GridState of a session opens a recording with no name", async () => {
    const s = newSession();
    sendGrid(s, 0);
    sendGrid(s, 1);
    await rowCount(2);
    const recs = await sessions();
    expect(recs).toHaveLength(1);
    expect(recs[0]).toMatchObject({ name: null, ended_ms: null, stream_id: s });
    expect(new Set((await detections()).map((r) => r.session_id))).toEqual(new Set([recs[0]!.id]));
  });

  test("crash: a relaunched worker's new SessionId closes the old recording and opens its own", async () => {
    const a = newSession(), b = newSession();
    sendGrid(a, 0);
    sendGrid(a, 1);
    await rowCount(2);
    sendGrid(b, 0); // no Restart: the worker died and systemd relaunched it
    sendGrid(b, 1);
    await rowCount(4);
    const [ra, rb] = await sessions();
    expect(ra).toMatchObject({ stream_id: a, name: null });
    expect(rb).toMatchObject({ stream_id: b, name: null, ended_ms: null });
    expect(ra!.ended_ms).toBe(rb!.started_ms); // no gap and no overlap
    await everyRowInItsSession();
  });

  test("named Restart: the old recording closes, the named one opens, and the relaunched session binds it", async () => {
    const a = newSession(), b = newSession();
    sendGrid(a, 0);
    await rowCount(1);
    const named = await restart("lap one");
    const [ra, rn] = await sessions();
    expect(ra!.ended_ms).not.toBeNull();
    expect(rn).toMatchObject({ id: named, name: "lap one", stream_id: null, ended_ms: null });
    sendGrid(b, 0);
    await rowCount(2);
    expect((await sessions())[1]).toMatchObject({ id: named, name: "lap one", stream_id: b, ended_ms: null });
    expect((await detections())[1]!.session_id).toBe(named);
  });

  test("backlog: a late message of an earlier SessionId, delivered after a Restart, never joins the new recording", async () => {
    const a = newSession(), b = newSession();
    sendGrid(a, 0);
    await rowCount(1);
    const named = await restart("lap two");
    sendGrid(a, 5); // queued on Pi160 and delivered late
    await rowCount(2);
    const recs = await sessions();
    expect(recs).toHaveLength(2);
    expect(recs[1]).toMatchObject({ id: named, stream_id: null }); // still waiting for its own session
    sendGrid(b, 0);
    sendGrid(a, 6);
    await rowCount(4);
    expect((await sessions()).map((r) => r.stream_id)).toEqual([a, b]);
    await everyRowInItsSession();
  });

  test("Restart in the gap: with no Restart Ok, late rows of the exited session open and close nothing", async () => {
    const a = newSession(), b = newSession();
    sendGrid(a, 0);
    await rowCount(1);
    const before = await sessions();
    // Pi160 is between exit and relaunch: the session API answers RESTARTING and runs no SQL.
    sendGrid(a, 1);
    sendGrid(a, 2);
    await rowCount(3);
    expect(await sessions()).toEqual(before);
    sendGrid(b, 0); // the relaunch
    await rowCount(4);
    const after = await sessions();
    expect(after.map((r) => [r.stream_id, r.name])).toEqual([[a, null], [b, null]]);
    await everyRowInItsSession();
  });

  test("bind is idempotent: the same session gets the same recording, open or closed", async () => {
    const a = newSession(), b = newSession();
    const [{ id: first }] = await recorder`SELECT experiment.bind(${a})::text AS id`;
    const [{ id: again }] = await recorder`SELECT experiment.bind(${a})::text AS id`;
    expect(again).toBe(first);
    await recorder`SELECT experiment.bind(${b})`;
    const [{ id: closed }] = await recorder`SELECT experiment.bind(${a})::text AS id`;
    expect(closed).toBe(first);
    expect(await sessions()).toHaveLength(2);
    expect((await sessions())[0]!.ended_ms).not.toBeNull();
  });

  test("bind refuses a session that is not 32 hex digits and changes nothing", async () => {
    await recorder`SELECT experiment.bind(${newSession()})`;
    const before = await sessions();
    expect(recorder`SELECT experiment.bind('not-a-session')`).rejects.toThrow();
    await Bun.sleep(100);
    expect(await sessions()).toEqual(before);
  });

  test("a Restart that races a save leaves each row in exactly one recording", async () => {
    const a = newSession(), b = newSession();
    sendGrid(a, 0);
    await rowCount(1);
    // The Restart holds the sessions lock while the relaunched session's first row and late rows arrive.
    const held = restart("raced", 600);
    await Bun.sleep(100);
    sendGrid(b, 0);
    sendGrid(a, 1);
    const named = await held;
    await rowCount(3);
    const rows = await detections();
    expect(rows.find((r) => r.session === b)!.session_id).toBe(named);
    await everyRowInItsSession();

    // Then many saves against many Restarts at once.
    const c = newSession();
    const restarts = Array.from({ length: 5 }, (_, i) => Bun.sleep(i * 40).then(() => restart(`burst ${i}`)));
    for (let i = 0; i < 20; i++) sendGrid(i % 2 ? b : c, 100 + i);
    await Promise.all(restarts);
    await rowCount(23);
    await settled();
    await everyRowInItsSession();
    const [open] = await admin`SELECT count(*)::int AS n FROM experiment.sessions WHERE ended_at IS NULL`;
    expect(open.n).toBe(1);
    const [overlap] = await admin`
      SELECT count(*)::int AS n FROM experiment.sessions x JOIN experiment.sessions y ON x.id < y.id
      WHERE tstzrange(x.started_at, x.ended_at) && tstzrange(y.started_at, y.ended_at)`;
    expect(overlap.n).toBe(0);
    expect(consumer!.rejects).toBe(0);
  });
});

describe("the consumer process", () => {
  test("killed and relaunched, it stores the backlog once and acks it", async () => {
    const a = newSession();
    sendGrid(a, 0);
    sendSignal({ frame_seq: 1 });
    await rowCount(1);
    await consumer!.stop("SIGKILL");
    sendGrid(a, 1);
    sendGrid(a, 2);
    sendSignal({ frame_seq: 2 });
    consumer = await new Consumer().started();
    await rowCount(3);
    await waitFor("two light rows", async () => (await traffic()).length === 2);
    await settled();
    expect((await detections()).map((r) => r.frame_seq)).toEqual([0, 1, 2]);
    expect(durable()).toMatchObject({ pending: 0, ack_pending: 0 });
  });

  test("exit statuses: usage 64, unreachable database 75, no NATS login 69, missing stream 69", async () => {
    const run = (env: Record<string, string>) =>
      Bun.spawnSync([CONSUMER_BIN], { env: { PATH: process.env.PATH ?? "", ...env } }).exitCode;
    expect(run({ TOPST_NATS_URL: NATS_RECORDER })).toBe(64);
    expect(run({ TOPST_NATS_URL: NATS_RECORDER, TOPST_PG_URL: "postgres://recorder:x@127.0.0.1:1/topst" })).toBe(75);
    expect(run({ TOPST_NATS_URL: "nats://recorder:wrong@127.0.0.1:4222", TOPST_PG_URL: PG_RECORDER })).toBe(69);
    await consumer!.stop();
    consumer = null;
    deleteStream();
    expect(run({ TOPST_NATS_URL: NATS_RECORDER, TOPST_PG_URL: PG_RECORDER })).toBe(69);
  });
});

describe("timeline", () => {
  test("a light row joins the recording whose [started_at, ended_at) holds its received_at", async () => {
    const a = newSession(), b = newSession();
    sendGrid(a, 0);
    await rowCount(1);
    sendSignal({ frame_seq: 1, remaining_s: 11 });
    await waitFor("light 1", async () => (await traffic()).length === 1);
    await Bun.sleep(1100); // the next second's bucket
    sendGrid(b, 0);
    await rowCount(2);
    sendSignal({ frame_seq: 2, remaining_s: 22 });
    await waitFor("light 2", async () => (await traffic()).length === 2);
    const [ra, rb] = await sessions();
    const lights = await admin`
      SELECT session_id::text, remaining_seconds FROM experiment.timeline
      WHERE remaining_seconds IS NOT NULL ORDER BY bucket`;
    expect(lights).toEqual([
      { session_id: ra!.id, remaining_seconds: 11 },
      { session_id: rb!.id, remaining_seconds: 22 },
    ]);
  });

  test("the boundary belongs to the later recording, and a light outside every recording joins none", async () => {
    await consumer!.stop();
    consumer = null;
    await admin`
      INSERT INTO experiment.sessions (id, started_at, ended_at, stream_id) VALUES
        ('00000000-0000-4000-8000-00000000000a', '2026-12-20 10:00:00+00', '2026-12-20 10:00:10+00', ${"a".repeat(32)}),
        ('00000000-0000-4000-8000-00000000000b', '2026-12-20 10:00:10+00', NULL, ${"b".repeat(32)})`;
    await admin`
      INSERT INTO experiment.traffic (node_id, frame_seq, captured_at, received_at, signal, remaining_seconds, confidence) VALUES
        ('hh-01', 1, '2026-12-20 09:59:59+00', '2026-12-20 09:59:59+00', 'RED', 1, 0.9),
        ('hh-01', 2, '2026-12-20 10:00:09.999+00', '2026-12-20 10:00:09.999+00', 'RED', 2, 0.9),
        ('hh-01', 3, '2026-12-20 10:00:10+00', '2026-12-20 10:00:10+00', 'GREEN', 3, 0.9)`;
    const rows = await admin`
      SELECT session_id::text, remaining_seconds FROM experiment.timeline ORDER BY bucket`;
    expect(rows).toEqual([
      { session_id: "00000000-0000-4000-8000-00000000000a", remaining_seconds: 2 },
      { session_id: "00000000-0000-4000-8000-00000000000b", remaining_seconds: 3 },
    ]);
  });
});
