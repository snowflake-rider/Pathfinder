import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import type { Server } from "bun";
import { fileURLToPath } from "node:url";
import { SignalBook, startServer } from "../../recorder/http.ts";
import { deadUrl, fakePi, FakeSessionApi, fixture } from "./fakes.ts";

const uiDir = fileURLToPath(new URL("../../ui", import.meta.url));

let pi: ReturnType<typeof fakePi>;
let session: FakeSessionApi;
let signals: SignalBook;
let server: Server<undefined>;
let base: string;
let clock = 0;

function start(piUrl: string) {
  server = startServer({
    piUrl,
    session,
    signals,
    uiDir,
    port: 0,
    relayUrl: "https://relay.test/anon",
    broadcast: "topst/bev",
    now: () => clock,
    log: () => {},
  });
  base = server.url.origin;
}

beforeEach(async () => {
  pi = fakePi({ view: await fixture("live_ready") });
  session = new FakeSessionApi();
  signals = new SignalBook();
  clock = 0;
  start(pi.url);
});

afterEach(async () => {
  await server.stop(true);
  await pi.server.stop(true);
});

const post = (body: unknown, origin: string | null = base) =>
  fetch(`${base}/command`, {
    method: "POST",
    headers: { "content-type": "application/json", ...(origin === null ? {} : { origin }) },
    body: JSON.stringify(body),
  });

describe("page host", () => {
  test("serves the page, its script and its style on its own origin", async () => {
    const html = await (await fetch(`${base}/`)).text();
    expect(html).toContain('<script defer src="/app.js">');
    expect(html).toContain('data-relay-url="https://relay.test/anon" data-broadcast="topst/bev"');
    const js = await fetch(`${base}/app.js`);
    expect(js.headers.get("content-type")).toContain("javascript");
    const code = await js.text();
    expect(code).toContain("hidden: person in view");
    expect(code).not.toMatch(/^\s*import\s/m);
    expect(code).not.toContain("process.env.NODE_ENV");
    const style = await fetch(`${base}/style.css`);
    expect(style.headers.get("content-type")).toContain("text/css");
    const css = await style.text();
    expect(css).toContain("@layer");
    expect(css).toContain(".mockLight");
    expect((await fetch(`${base}/nope`)).status).toBe(404);
  });

  test("the script carries a licence notice for every package it bundles", async () => {
    const code = await (await fetch(`${base}/app.js`)).text();
    const notices = code.slice(code.indexOf("/*! Third-party notices"));
    for (const pkg of ["@astryxdesign/core", "@stylexjs/stylex", "react", "react-dom", "scheduler"]) {
      expect(notices).toContain(`\n${pkg}\n`);
    }
    expect(notices).toContain("MIT License");
  });

  test("is bound to loopback on the port it was given", () => {
    expect(server.hostname).toBe("127.0.0.1");
  });
});

describe("GET /view", () => {
  for (const name of ["starting", "live_ready", "person", "recalibrate"]) {
    test(`proxies Pi160's ${name} reply unchanged and binds its session`, async () => {
      const view = await fixture(name);
      pi = (await pi.server.stop(true), fakePi({ view }));
      await server.stop(true);
      start(pi.url);
      const res = await fetch(`${base}/view`);
      expect(res.status).toBe(200);
      expect(await res.json()).toEqual(view);
      expect(session.bound).toEqual([view.session_id]);
    });
  }

  test("answers only after the session is bound", async () => {
    let release!: () => void;
    session.bindGate = new Promise((r) => (release = r));
    let answered = false;
    const reply = fetch(`${base}/view`).then((r) => ((answered = true), r));
    await Bun.sleep(50);
    expect(answered).toBe(false);
    release();
    expect((await reply).status).toBe(200);
  });

  test("still serves the view when binding fails", async () => {
    session.bind = async () => {
      throw new Error("database down");
    };
    expect((await fetch(`${base}/view`)).status).toBe(200);
  });

  test("no reply from Pi160 is a 502 and binds nothing", async () => {
    await server.stop(true);
    start(await deadUrl());
    const res = await fetch(`${base}/view`);
    expect(res.status).toBe(502);
    expect(session.bound).toEqual([]);
  });

  test("a reply that is not a ViewState is a 502 and binds nothing", async () => {
    const bad = { ...(await fixture("live_ready")), path: [[0, 0]] };
    pi = (await pi.server.stop(true), fakePi({ view: bad }));
    await server.stop(true);
    start(pi.url);
    expect((await fetch(`${base}/view`)).status).toBe(502);
    expect(session.bound).toEqual([]);
  });
});

describe("POST /command", () => {
  test("from the page's origin reaches the session API with its name", async () => {
    const res = await post({ kind: "restart", name: "run 1" });
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual(session.outcome);
    expect(session.handled).toEqual([{ kind: "restart", name: "run 1" }]);
  });

  test("without a name is still a Restart", async () => {
    expect((await post({ kind: "restart" })).status).toBe(200);
    expect(session.handled).toEqual([{ kind: "restart" }]);
  });

  for (const [what, origin] of [
    ["a foreign origin", "http://evil.test"],
    ["localhost instead of 127.0.0.1", "http://localhost:8765"],
    ["no origin", null],
  ] as const) {
    test(`from ${what} is BAD_ORIGIN and changes nothing`, async () => {
      const res = await post({ kind: "restart" }, origin);
      expect(res.status).toBe(403);
      expect(await res.json()).toEqual({ kind: "rejected", reason: "BAD_ORIGIN" });
      expect(session.handled).toEqual([]);
      expect(pi.commands).toEqual([]);
    });
  }

  test("RESTARTING passes through and is not a 200", async () => {
    session.outcome = { kind: "rejected", reason: "RESTARTING" };
    const res = await post({ kind: "restart" });
    expect(res.status).toBe(409);
    expect(await res.json()).toEqual({ kind: "rejected", reason: "RESTARTING" });
  });

  for (const body of [{ kind: "stop" }, { kind: "restart", name: 5 }, { kind: "restart", extra: 1 }, "restart"]) {
    test(`refuses ${JSON.stringify(body)} without calling the session API`, async () => {
      expect((await post(body)).status).toBe(400);
      expect(session.handled).toEqual([]);
    });
  }

  test("a fault in the session API is a 502, not an outcome", async () => {
    session.handle = async () => {
      throw new Error("Pi160 refused Restart");
    };
    expect((await post({ kind: "restart" })).status).toBe(502);
  });
});

describe("GET /signal and GET /recording", () => {
  test("/signal is null before the first reading, then the latest one", async () => {
    expect(await (await fetch(`${base}/signal`)).json()).toBeNull();
    signals.apply(
      {
        kind: "signal",
        node_id: "hh-01",
        signal: "RED",
        remaining_seconds: 7,
        confidence: 0.9,
        frame_seq: 3,
        captured_at_ms: 123,
        received_at_ms: 1000,
      },
      0,
    );
    expect(await (await fetch(`${base}/signal`)).json()).toEqual({
      node_id: "hh-01",
      signal: "RED",
      remaining_seconds: 7,
      confidence: 0.9,
      received_at_ms: 1000,
      online: true,
    });
    clock = 2500;
    expect((await (await fetch(`${base}/signal`)).json()).online).toBe(false);
  });

  test("/recording reports the open recording", async () => {
    expect(await (await fetch(`${base}/recording`)).json()).toBeNull();
    session.open = { name: "MOCK · lap 1", started_at: 1_700_000_000_000 };
    expect(await (await fetch(`${base}/recording`)).json()).toEqual(session.open);
  });
});
