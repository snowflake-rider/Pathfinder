// A named Restart against the relaunched worker's first bind (docs/mac-mini.md › Session API, Restart and Binding).
// recorder/session.ts runs for real against Postgres; Pi160 is a fake on port 0 whose relaunched worker gets its
// session bound before Pi160's Ok reaches Bun, the fastest a relaunch can be.
//
// SQL only: no NATS and no consumer process. Point it at any TimescaleDB with recorder/schema.sql and
// recorder/bind.sql applied, through TOPST_PG_PORT (default 5433, `make services-up`), e.g.
//   TOPST_PG_PORT=55439 bun test tests/recorder/restart_order.test.ts
import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import { pgStore, sessionApi } from "../../recorder/session.ts";
import { deadUrl, fakePi } from "../server/fakes.ts";
import { admin, newSession, recorder, sessions } from "./harness.ts";

const servers: { stop(force: boolean): Promise<void> }[] = [];
beforeEach(async () => {
  await admin`TRUNCATE experiment.detections, experiment.traffic, experiment.event_ids, experiment.sessions`;
});
afterEach(async () => {
  for (const s of servers.splice(0)) await s.stop(true);
});

/** A bind as the /view proxy calls it (seen now), or as the consumer does (seen when its GridState was stored). */
type BindCall = (session: string) => Promise<string>;
const bindLive: BindCall = async (s) => (await recorder`SELECT experiment.bind(${s})::text AS id`)[0].id;
const bindStored: BindCall = async (s) =>
  (await recorder`SELECT experiment.bind(${s}, clock_timestamp())::text AS id`)[0].id;

/** Resolves once `bind` has finished or is waiting for the sessions lock, whichever comes first. */
async function settledOrWaiting(bind: Promise<unknown>): Promise<void> {
  let done = false;
  void bind.then(() => (done = true));
  for (let i = 0; i < 100 && !done; i++) {
    const [{ n }] = await admin`
      SELECT count(*)::int AS n FROM pg_stat_activity
      WHERE wait_event_type = 'Lock' AND query LIKE '%experiment.bind%' AND pid <> pg_backend_pid()`;
    if (n > 0) return;
    await Bun.sleep(10);
  }
}

/** A Pi160 that relaunches at once: the new session's first bind is sent before Pi160's Ok reaches Bun. */
function fastRelaunch(bind: BindCall, relaunched: string) {
  let first: Promise<string> | null = null;
  const pi = fakePi({
    view: null,
    async command() {
      first = bind(relaunched);
      await settledOrWaiting(first);
      return Response.json({ result: "ok" });
    },
  });
  servers.push(pi.server);
  return { url: pi.url, first: () => first! };
}

describe("a named Restart and the relaunched session's first bind", () => {
  for (const [how, bind] of [
    ["a /view reply", bindLive],
    ["a GridState", bindStored],
  ] as const) {
    test(`the relaunched session bound by ${how} before Bun hears Ok still lands in the named recording`, async () => {
      const old = newSession(),
        relaunched = newSession();
      const before = await bindLive(old);
      const pi = fastRelaunch(bind, relaunched);

      const outcome = await sessionApi(pi.url, pgStore(recorder)).handle({ kind: "restart", name: "lap one" });
      expect(outcome.kind).toBe("ok");
      const named = outcome.kind === "ok" ? outcome.session.id : "";
      expect(await pi.first()).toBe(named);

      const recs = await sessions();
      expect(recs.map((r) => [r.id, r.name, r.stream_id, r.ended_ms === null])).toEqual([
        [before, null, old, false],
        [named, "lap one", relaunched, true],
      ]);
      expect(recs[0]!.ended_ms).toBe(recs[1]!.started_ms);
      expect(await bind(old)).toBe(before); // the old session's late rows keep their own recording
    });
  }

  test("no answer from Pi160 is RESTARTING and leaves every recording as it was", async () => {
    const old = newSession();
    await bindLive(old);
    const before = await sessions();
    const outcome = await sessionApi(await deadUrl(), pgStore(recorder)).handle({ kind: "restart", name: "lap one" });
    expect(outcome).toEqual({ kind: "rejected", reason: "RESTARTING" });
    expect(await sessions()).toEqual(before);
  });

  test("a refusal from Pi160 throws and leaves every recording as it was", async () => {
    const old = newSession();
    await bindLive(old);
    const before = await sessions();
    const pi = fakePi({ view: null, command: () => Response.json({ result: "exiting" }, { status: 503 }) });
    servers.push(pi.server);
    expect(sessionApi(pi.url, pgStore(recorder)).handle({ kind: "restart", name: "lap one" })).rejects.toThrow(
      /refused/,
    );
    await Bun.sleep(50);
    expect(await sessions()).toEqual(before);
  });
});
