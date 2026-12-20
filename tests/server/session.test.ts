import { afterEach, describe, expect, test } from "bun:test";
import type { RecordingView, Session } from "../../recorder/contracts.ts";
import { type RecordingStore, sessionApi } from "../../recorder/session.ts";
import { deadUrl, fakePi } from "./fakes.ts";

/** experiment.sessions in memory: what the Restart's close-and-open would leave behind. */
class MemoryStore implements RecordingStore {
  rows: { id: string; name: string | null; started_at: number; ended_at: number | null }[] = [];
  clock = 1000;
  async bind() {
    return "unused";
  }
  /** Asks inside the Restart, as pgStore does: nothing changes unless `ask` resolves true. */
  async reopen(name: string | null, ask: () => Promise<boolean> = async () => true): Promise<Session | null> {
    const t = this.clock++;
    if (!(await ask())) return null;
    for (const r of this.rows) if (r.ended_at === null) r.ended_at = t;
    const row = { id: `rec-${this.rows.length + 1}`, name, started_at: t, ended_at: null };
    this.rows.push(row);
    return { id: row.id, name, started_at: t };
  }
  async recording(): Promise<RecordingView> {
    const open = this.rows.find((r) => r.ended_at === null);
    return open ? { name: open.name, started_at: open.started_at } : null;
  }
}

const servers: { stop(force: boolean): Promise<void> }[] = [];
afterEach(async () => {
  for (const s of servers.splice(0)) await s.stop(true);
});

describe("session API Restart", () => {
  test("Ok closes the open recording and opens one with the name; Pi160 never gets the name", async () => {
    const pi = fakePi({ view: null });
    servers.push(pi.server);
    const store = new MemoryStore();
    await store.reopen(null);
    const api = sessionApi(pi.url, store);

    const outcome = await api.handle({ kind: "restart", name: "  run 1  " });

    expect(pi.commands).toEqual([{ kind: "restart" }]);
    expect(outcome).toEqual({ kind: "ok", session: { id: "rec-2", name: "run 1", started_at: 1001 } });
    expect(store.rows.map((r) => [r.name, r.ended_at])).toEqual([
      [null, 1001],
      ["run 1", null],
    ]);
    expect(await api.recording()).toEqual({ name: "run 1", started_at: 1001 });
  });

  test("no name opens an unnamed recording; a blank one is refused before Pi160 is asked", async () => {
    const pi = fakePi({ view: null });
    servers.push(pi.server);
    const store = new MemoryStore();
    const api = sessionApi(pi.url, store);
    await expect(api.handle({ kind: "restart", name: "   " })).rejects.toThrow("Pi160 was not restarted");
    expect(pi.commands).toEqual([]);
    const outcome = await api.handle({ kind: "restart" });
    expect(outcome.kind === "ok" && outcome.session.name).toBeNull();
  });

  test("no reply from Pi160 (between exit and relaunch) is RESTARTING, and no recording closes or opens", async () => {
    const store = new MemoryStore();
    await store.reopen("before");
    const outcome = await sessionApi(await deadUrl(), store).handle({ kind: "restart", name: "after" });
    expect(outcome).toEqual({ kind: "rejected", reason: "RESTARTING" });
    expect(store.rows.map((r) => [r.name, r.ended_at])).toEqual([["before", null]]);
  });

  test("a Pi160 that hangs past the timeout is RESTARTING", async () => {
    const pi = fakePi({ view: null, command: () => Bun.sleep(1000).then(() => Response.json({ result: "ok" })) });
    servers.push(pi.server);
    const store = new MemoryStore();
    const outcome = await sessionApi(pi.url, store, 100).handle({ kind: "restart" });
    expect(outcome).toEqual({ kind: "rejected", reason: "RESTARTING" });
    expect(store.rows).toEqual([]);
  });

  test("a refusal from Pi160 is an error, not an outcome, and changes nothing", async () => {
    const pi = fakePi({
      view: null,
      command: () => Response.json({ result: "rejected", reason: "BAD_COMMAND" }, { status: 400 }),
    });
    servers.push(pi.server);
    const store = new MemoryStore();
    expect(sessionApi(pi.url, store).handle({ kind: "restart" })).rejects.toThrow(/refused/);
    await Bun.sleep(20);
    expect(store.rows).toEqual([]);
  });
});
