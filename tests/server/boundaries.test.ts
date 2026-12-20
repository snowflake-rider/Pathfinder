// What the recorder refuses or survives at its edges: a consumer that cannot start or be read, a /view reply the
// page cannot draw, a recording name the database would refuse, and the loopback origins of the viewer's own port.
// Throwaway servers on port 0 and no database, so it runs beside the live demo.
import { afterEach, describe, expect, test } from "bun:test";
import type { Server } from "bun";
import { chmodSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { SignalBook, startServer } from "../../recorder/http.ts";
import { superviseConsumer } from "../../recorder/main.ts";
import { sessionApi, type RecordingStore } from "../../recorder/session.ts";
import { fakePi, FakeSessionApi, fixture } from "./fakes.ts";

const uiDir = fileURLToPath(new URL("../../ui", import.meta.url));
const fakeConsumer = fileURLToPath(new URL("./fake_consumer.ts", import.meta.url));

async function until(cond: () => boolean, ms = 3000) {
  const end = Date.now() + ms;
  while (!cond()) {
    if (Date.now() > end) throw new Error("timed out");
    await Bun.sleep(10);
  }
}

const cleanups: (() => unknown)[] = [];
afterEach(async () => {
  for (const c of cleanups.splice(0).reverse()) await c();
});

function serve(view: unknown) {
  const pi = fakePi({ view });
  const session = new FakeSessionApi();
  const server: Server<undefined> = startServer({
    piUrl: pi.url,
    session,
    signals: new SignalBook(),
    uiDir,
    port: 0,
    log: () => {},
  });
  cleanups.push(
    () => pi.server.stop(true),
    () => server.stop(true),
  );
  return { pi, session, server, base: server.url.origin, port: server.url.port };
}

const post = (base: string, body: unknown, origin: string | null = base) =>
  fetch(`${base}/command`, {
    method: "POST",
    headers: { "content-type": "application/json", ...(origin === null ? {} : { origin }) },
    body: JSON.stringify(body),
  });

describe("the consumer child never takes the server down", () => {
  test("a binary that cannot be started is logged and retried until it starts", async () => {
    const dir = mkdtempSync(join(tmpdir(), "topst-consumer-"));
    cleanups.push(() => rmSync(dir, { recursive: true, force: true }));
    const bin = join(dir, "topst-consumer");
    const line = { kind: "heartbeat", node_id: "hh-01", online: true, fps: 1, ts_ms: 1, received_at_ms: 2 };
    writeFileSync(bin, `#!/bin/sh\necho '${JSON.stringify(line)}'\nsleep 5\n`, { mode: 0o644 });
    const logs: string[] = [];
    const lines: unknown[] = [];
    const c = superviseConsumer({ cmd: [bin], onLine: (l) => lines.push(l), log: (m) => logs.push(m), respawnMs: 10 });
    cleanups.push(() => c.stop());
    await until(() => logs.some((m) => m.includes("could not start")));
    await Bun.sleep(50);
    expect(logs.filter((m) => m.includes("could not start"))).toHaveLength(1);
    chmodSync(bin, 0o755);
    await until(() => lines.length > 0);
    expect(lines[0]).toEqual(line);
  });

  test("a read that fails still ends in a respawn", async () => {
    const logs: string[] = [];
    let first = true;
    const c = superviseConsumer({
      cmd: [process.execPath, fakeConsumer],
      onLine: () => {
        if (first) ((first = false), raise("onLine broke"));
      },
      log: (m) => logs.push(m),
      respawnMs: 10,
    });
    cleanups.push(() => c.stop());
    await until(() => logs.filter((m) => m.includes("started pid")).length >= 2);
    expect(logs.some((m) => m.includes("onLine broke"))).toBe(true);
  });
});

function raise(msg: string): never {
  throw new Error(msg);
}

describe("GET /view refuses a reply the page cannot draw", () => {
  for (const [what, change] of [
    ["an unknown hidden reason", { route_visible: false, reason: "weird_new_reason" }],
    ["a reason while the route shows", { route_visible: true, reason: "person" }],
    ["null rejects", { rejects: null }],
    ["rejects as a list", { rejects: [1] }],
    ["a reject count that is not a number", { rejects: { CRC_MISMATCH: "1" } }],
  ] as const) {
    test(`${what} is a 502 and binds nothing`, async () => {
      const { session, base } = serve({ ...(await fixture("live_ready")), ...change });
      const res = await fetch(`${base}/view`);
      expect(res.status).toBe(502);
      expect(await res.json()).toEqual({ error: "invalid_view" });
      expect(session.bound).toEqual([]);
    });
  }

  test("every hidden reason Pi160 sends still passes", async () => {
    const reasons = ["person", "stale", "missing_reply", "rejected", "gate_closed", "no_path", "recalibrate"];
    for (const reason of reasons) {
      const { base } = serve({ ...(await fixture("person")), reason });
      expect((await fetch(`${base}/view`)).status, reason).toBe(200);
    }
  });
});

describe("POST /command refuses a bad recording name before Pi160 restarts", () => {
  for (const [what, name, problem] of [
    ["a control character", "lap\u00071", "control"],
    ["DEL", "lap\u007f1", "control"],
    ["a C1 control (NEL), which Postgres counts as space", "\u0085", "control"],
    ["a blank name", "   ", "empty"],
    ["ideographic space only", "\u3000", "empty"],
    ["61 characters", "a".repeat(61), "too_long"],
  ] as const) {
    test(`${what} is a 400 BAD_NAME and reaches neither the session API nor Pi160`, async () => {
      const { pi, session, base } = serve(await fixture("live_ready"));
      const res = await post(base, { kind: "restart", name });
      expect(res.status).toBe(400);
      expect(await res.json()).toEqual({ kind: "rejected", reason: "BAD_NAME", problem });
      expect(session.handled).toEqual([]);
      expect(pi.commands).toEqual([]);
    });
  }

  test("a good name reaches the session API trimmed", async () => {
    const { session, base } = serve(await fixture("live_ready"));
    expect((await post(base, { kind: "restart", name: "  lap 1  " })).status).toBe(200);
    expect(session.handled).toEqual([{ kind: "restart", name: "lap 1" }]);
  });

  test("the session API itself never restarts Pi160 for a name the database would refuse", async () => {
    const pi = fakePi({ view: null });
    cleanups.push(() => pi.server.stop(true));
    const reopened: (string | null)[] = [];
    const store: RecordingStore = {
      bind: async () => "unused",
      reopen: async (name, ask) => ((await ask()) ? (reopened.push(name), { id: "rec", name, started_at: 0 }) : null),
      recording: async () => null,
    };
    const api = sessionApi(pi.url, store);
    for (const name of ["\u0085", "lap\u00071", "   ", "a".repeat(61)]) {
      await expect(api.handle({ kind: "restart", name })).rejects.toThrow("Pi160 was not restarted");
    }
    expect(pi.commands).toEqual([]);
    expect(reopened).toEqual([]);
  });
});

describe("POST /command origins", () => {
  for (const host of ["127.0.0.1", "localhost", "[::1]"]) {
    test(`accepts the viewer's own port on ${host}`, async () => {
      const { session, base, port } = serve(await fixture("live_ready"));
      expect((await post(base, { kind: "restart" }, `http://${host}:${port}`)).status).toBe(200);
      expect(session.handled).toEqual([{ kind: "restart" }]);
    });
  }

  test("refuses another port, another scheme, another host and no origin", async () => {
    const { pi, session, base, port } = serve(await fixture("live_ready"));
    const other = Number(port) === 65535 ? 65534 : Number(port) + 1;
    for (const origin of [
      `http://localhost:${other}`,
      `https://localhost:${port}`,
      `http://127.0.0.2:${port}`,
      `http://localhost.evil.test:${port}`,
      "http://evil.test",
      "null",
      null,
    ]) {
      const res = await post(base, { kind: "restart" }, origin);
      expect(res.status, String(origin)).toBe(403);
      expect(await res.json()).toEqual({ kind: "rejected", reason: "BAD_ORIGIN" });
    }
    expect(session.handled).toEqual([]);
    expect(pi.commands).toEqual([]);
  });
});
