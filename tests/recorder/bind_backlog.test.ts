// experiment.bind against a replayed backlog (design doc › Server › Recorder › Session API, Binding).
// The consumer passes each GridState's JetStream store time (Server clock) as bind's seen_at; the /view
// proxy passes none, which means now. A session first seen before the open recording's own session
// is from the backlog: it gets a closed, empty recording of its own and never closes or takes the
// open one, nor a Restart's waiting named one.
//
// SQL only: no NATS and no consumer process. Point it at any TimescaleDB with recorder/schema.sql and
// recorder/bind.sql applied, through TOPST_PG_PORT (default 5433, `make services-up`), e.g.
//   TOPST_PG_PORT=55439 bun test tests/recorder/bind_backlog.test.ts
import { beforeEach, describe, expect, test } from "bun:test";
import { admin, newSession, recorder, restart, sessions } from "./harness.ts";

beforeEach(async () => {
  await admin`TRUNCATE experiment.detections, experiment.traffic, experiment.event_ids, experiment.sessions`;
});

/** bind as the consumer calls it: seen_at is the message's JetStream store time, ms before now. */
async function bindSeen(session: string, agoMs: number): Promise<string> {
  const [{ id }] = await recorder`
    SELECT experiment.bind(${session}, clock_timestamp() - ${agoMs} * interval '1 millisecond')::text AS id`;
  return id;
}

/** bind as the /view proxy calls it: no seen_at, so the session is seen now. */
async function bindLive(session: string): Promise<string> {
  const [{ id }] = await recorder`SELECT experiment.bind(${session})::text AS id`;
  return id;
}

async function openRecording() {
  const open = (await sessions()).filter((r) => r.ended_ms === null);
  expect(open).toHaveLength(1);
  return open[0]!;
}

async function noOverlap(): Promise<void> {
  const [overlap] = await admin`
    SELECT count(*)::int AS n FROM experiment.sessions x JOIN experiment.sessions y ON x.id < y.id
    WHERE tstzrange(x.started_at, x.ended_at) && tstzrange(y.started_at, y.ended_at)`;
  expect(overlap.n).toBe(0);
}

describe("a backlog replayed after the live session was bound", () => {
  test("older sessions get closed, empty recordings and never close the live one", async () => {
    const s1 = newSession(),
      s2 = newSession(),
      s3 = newSession();
    const r3 = await bindLive(s3); // the /view proxy saw the live session first
    const r1 = await bindSeen(s1, 60_000);
    const r2 = await bindSeen(s2, 30_000);

    expect(new Set([r1, r2, r3]).size).toBe(3);
    expect(await openRecording()).toMatchObject({ id: r3, stream_id: s3 });
    expect(await bindSeen(s3, 0)).toBe(r3); // the live session's own GridStates
    expect(await bindLive(s3)).toBe(r3);

    const recs = await sessions();
    for (const [id, s] of [
      [r1, s1],
      [r2, s2],
    ] as const) {
      const rec = recs.find((r) => r.id === id)!;
      expect(rec).toMatchObject({ stream_id: s, name: null });
      expect(rec.ended_ms).toBe(rec.started_ms); // empty: it holds no light row
    }
    // Each backlog recording sits at its own first-seen time, before the live one.
    expect(recs.map((r) => r.stream_id)).toEqual([s1, s2, s3]);
    await noOverlap();

    // A light received now joins the live recording, not a backlog one.
    await admin`
      INSERT INTO experiment.traffic (node_id, frame_seq, captured_at, received_at, signal, remaining_seconds, confidence)
      VALUES ('hh-01', 1, now(), clock_timestamp(), 'RED', 7, 0.9)`;
    const lights = await admin`SELECT session_id::text FROM experiment.timeline WHERE remaining_seconds = 7`;
    expect(lights).toEqual([{ session_id: r3 }]);
  });

  test("a backlog session never takes a Restart's waiting name; the relaunched session does", async () => {
    const old = newSession(),
      backlog = newSession(),
      relaunched = newSession();
    await bindLive(old);
    await Bun.sleep(20);
    const named = await restart("lap one");
    const late = await bindSeen(backlog, 10_000); // stored before the Restart, replayed after it

    expect(late).not.toBe(named);
    expect(await openRecording()).toMatchObject({ id: named, name: "lap one", stream_id: null });
    expect(await bindSeen(relaunched, 0)).toBe(named);
    expect(await openRecording()).toMatchObject({ id: named, name: "lap one", stream_id: relaunched });
    await noOverlap();
  });
});

describe("a backlog replayed with nothing bound yet", () => {
  test("each newer session closes the one before it; the newest stays open", async () => {
    const s1 = newSession(),
      s2 = newSession(),
      s3 = newSession();
    const r1 = await bindSeen(s1, 60_000);
    const r2 = await bindSeen(s2, 30_000);
    const r3 = await bindSeen(s3, 1_000);
    expect(await bindLive(s3)).toBe(r3);
    expect(await openRecording()).toMatchObject({ id: r3, stream_id: s3 });

    const [a, b, c] = await sessions();
    expect([a!.id, b!.id, c!.id]).toEqual([r1, r2, r3]);
    expect(a!.ended_ms).toBe(b!.started_ms); // contiguous, as when they were live
    expect(b!.ended_ms).toBe(c!.started_ms);
    await noOverlap();

    // A straggler older than all of them still opens and closes nothing.
    const s0 = newSession();
    const r0 = await bindSeen(s0, 90_000);
    expect(await openRecording()).toMatchObject({ id: r3 });
    const rec0 = (await sessions()).find((r) => r.id === r0)!;
    expect(rec0.ended_ms).toBe(rec0.started_ms);
    await noOverlap();
  });

  test("a session seen after the open one's session closes it, as a crash relaunch does", async () => {
    const a = newSession(),
      b = newSession();
    const ra = await bindSeen(a, 5_000);
    const rb = await bindSeen(b, 2_000);
    expect(rb).not.toBe(ra);
    const [first, second] = await sessions();
    expect(first).toMatchObject({ id: ra, stream_id: a });
    expect(first!.ended_ms).toBe(second!.started_ms);
    expect(second).toMatchObject({ id: rb, stream_id: b, ended_ms: null });
  });
});
