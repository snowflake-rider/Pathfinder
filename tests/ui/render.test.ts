import { describe, expect, test } from "bun:test";
import { readdirSync } from "node:fs";
import type { SignalView, ViewState } from "../../recorder/contracts.ts";
import {
  headerRestart,
  mockSignal,
  outcomeText,
  render,
  renderBadge,
  parseView,
  type SignalPoll,
} from "../../ui/app.ts";

const fixture = async (name: string): Promise<ViewState> =>
  Bun.file(new URL(`../fixtures/view/${name}.json`, import.meta.url)).json();
const reply = (view: ViewState) => ({ kind: "reply", view }) as const;

describe("render(view)", () => {
  test("Restart is offered in every capture state", async () => {
    for (const name of ["starting", "live_ready", "person", "recalibrate"]) {
      expect(render(reply(await fixture(name))).restart).toBe(true);
    }
  });

  test("a reloaded tab offers Restart from its first reply, whatever the capture state", async () => {
    expect(render({ kind: "waiting" })).toMatchObject({ restart: false, video: false, label: "CONNECTING" });
    expect(render(reply(await fixture("starting")))).toMatchObject({ restart: true, label: "STARTING" });
  });

  test("the video shows only for a reply that says LIVE", async () => {
    expect(render(reply(await fixture("starting"))).video).toBe(false);
    expect(render({ kind: "waiting" }).video).toBe(false);
    expect(render({ kind: "no_reply" }).video).toBe(false);
    for (const name of ["live_ready", "person", "recalibrate"]) {
      expect(render(reply(await fixture(name))).video).toBe(true);
    }
  });

  test("no reply shows RESTARTING with no video and no Restart, until a poll answers again", async () => {
    expect(render({ kind: "no_reply" })).toMatchObject({ label: "RESTARTING", video: false, restart: false });
    expect(render(reply(await fixture("live_ready")))).toMatchObject({ label: "LIVE", video: true, restart: true });
  });

  test("the route text follows route_visible and its reason", async () => {
    const live = render(reply(await fixture("live_ready")));
    expect(live).toMatchObject({ route: "shown", obstacles: "2", seq: "42", rejects: "CRC_MISMATCH 1" });
    expect(render(reply(await fixture("person"))).route).toContain("person");
    expect(render(reply(await fixture("recalibrate"))).route).toContain("python -m topst_nav calibrate");
    expect(render(reply(await fixture("starting")))).toMatchObject({ seq: "-", obstacles: "-", rejects: "none" });
  });

  test("the route badge tone: shown, an alert for a person or a fault, plain while the gate waits", async () => {
    expect(render(reply(await fixture("live_ready"))).tone).toBe("shown");
    expect(render(reply(await fixture("person"))).tone).toBe("alert");
    expect(render(reply(await fixture("recalibrate"))).tone).toBe("alert");
    expect(render(reply(await fixture("starting"))).tone).toBe("waiting");
    expect(render({ kind: "no_reply" }).tone).toBe("waiting");
  });

  test("the BEV-CAM dot is online only for LIVE and offline while polls get no reply", async () => {
    expect(render(reply(await fixture("live_ready"))).camera).toBe("online");
    expect(render(reply(await fixture("starting"))).camera).toBe("connecting");
    expect(render({ kind: "waiting" }).camera).toBe("connecting");
    expect(render({ kind: "no_reply" }).camera).toBe("offline");
  });

  test("the session shown is the reply's session", async () => {
    const v = await fixture("live_ready");
    expect(render(reply(v)).session).toBe(v.session_id);
  });
});

describe("a /view body the page cannot draw is no reply", () => {
  const broken = async () => {
    const live = await fixture("live_ready");
    return [
      { ...live, route_visible: false, reason: "weird_new_reason" },
      { ...live, route_visible: false, reason: null },
      { ...live, rejects: null },
      { ...live, rejects: [1] },
      { ...live, rejects: { CRC_MISMATCH: "1" } },
      { ...live, capture: "PAUSED" },
      null,
      "LIVE",
    ];
  };

  test("render never throws on it and shows RESTARTING, in both languages", async () => {
    for (const bad of await broken()) {
      for (const lang of ["en", "ko"] as const) {
        const poll = { kind: "reply", view: bad as unknown as ViewState } as const;
        expect(render(poll, lang)).toEqual(render({ kind: "no_reply" }, lang));
      }
    }
  });

  test("parseView keeps a ViewState as a reply and turns anything else into no reply", async () => {
    for (const name of ["starting", "live_ready", "person", "recalibrate"]) {
      const v = await fixture(name);
      expect(parseView(v)).toEqual({ kind: "reply", view: v });
    }
    for (const bad of await broken()) expect(parseView(bad)).toEqual({ kind: "no_reply" });
  });
});

describe("the header's Restart name", () => {
  test("a blank box restarts unnamed; other text is checked by the same rule as the server", () => {
    expect(headerRestart("")).toEqual({ ok: true, cmd: { kind: "restart" } });
    expect(headerRestart("   ")).toEqual({ ok: true, cmd: { kind: "restart" } });
    expect(headerRestart("  lap 1 ")).toEqual({ ok: true, cmd: { kind: "restart", name: "lap 1" } });
    expect(headerRestart("lap\u00851")).toEqual({ ok: false, problem: "control" });
    expect(headerRestart("a".repeat(61))).toEqual({ ok: false, problem: "too_long" });
    expect(headerRestart("\u3000")).toEqual({ ok: true, cmd: { kind: "restart" } });
  });
});

describe("light badge", () => {
  const signal = (s: Partial<NonNullable<SignalView>>): SignalPoll => ({
    kind: "reply",
    signal: {
      node_id: "hh-01",
      signal: "RED",
      remaining_seconds: 4,
      confidence: 0.9,
      received_at_ms: 0,
      online: true,
      ...s,
    },
  });

  test("shows the colour and remaining seconds of the latest reading", () => {
    expect(renderBadge(signal({}), null, 0)).toEqual({
      colour: "RED",
      text: "RED 4 s",
      seconds: 4,
      lit: 0,
      grey: false,
      mock: false,
    });
    expect(renderBadge(signal({ signal: "GREEN", remaining_seconds: null }), null, 0).text).toBe("GREEN");
  });

  test("greys out while offline (2 s of silence), before the first reading, and when /signal does not answer", () => {
    for (const poll of [
      signal({ online: false }),
      { kind: "reply", signal: null } as const,
      { kind: "no_reply" } as const,
    ]) {
      expect(renderBadge(poll, null, 0)).toMatchObject({ grey: true, text: "no signal" });
    }
  });

  test("a MOCK · recording counts a fixed 10 s cycle from started_at and ignores /signal", () => {
    const rec = { name: "MOCK · lap 1", started_at: 1_000_000 };
    expect(renderBadge(signal({ online: false }), rec, 1_000_000)).toEqual({
      colour: "RED",
      text: "mock RED 10 s",
      seconds: 10,
      lit: 1,
      grey: false,
      mock: true,
    });
    expect(mockSignal(rec.started_at, rec.started_at + 9_999)).toEqual({ signal: "RED", seconds: 1 });
    expect(mockSignal(rec.started_at, rec.started_at + 10_000)).toEqual({ signal: "GREEN", seconds: 10 });
    expect(mockSignal(rec.started_at, rec.started_at + 19_000)).toEqual({ signal: "GREEN", seconds: 1 });
    expect(mockSignal(rec.started_at, rec.started_at + 20_000)).toEqual({ signal: "RED", seconds: 10 });
    expect(mockSignal(rec.started_at, rec.started_at - 5_000)).toEqual({ signal: "RED", seconds: 10 });
  });

  test("the mock countdown lights one more dot each red second and one fewer each green second", () => {
    const rec = { name: "MOCK · lap 1", started_at: 0 };
    const lit = (ms: number) => renderBadge({ kind: "no_reply" }, rec, ms).lit;
    expect([0, 1_000, 9_000].map(lit)).toEqual([1, 2, 10]);
    expect([10_000, 11_000, 19_000].map(lit)).toEqual([10, 9, 1]);
  });

  test("a recording that is not MOCK · uses /signal", () => {
    expect(renderBadge(signal({}), { name: "lap 1", started_at: 0 }, 0).mock).toBe(false);
    expect(renderBadge(signal({}), { name: null, started_at: 0 }, 0).mock).toBe(false);
  });
});

describe("traffic light never affects the navigation display", () => {
  test("render takes the /view poll alone", () => {
    expect(render.length).toBe(1);
  });
});

describe("page wiring", () => {
  test("outcomes read as text", () => {
    expect(outcomeText({ kind: "ok", session: { id: "x", name: "run 1", started_at: 0 } })).toContain("run 1");
    expect(outcomeText({ kind: "rejected", reason: "RESTARTING" })).toContain("restarting");
    expect(outcomeText({ kind: "rejected", reason: "BAD_ORIGIN" })).toContain("Refused");
    expect(outcomeText({ kind: "rejected", reason: "BAD_NAME", problem: "too_long" })).toBe(
      "The name can be at most 60 characters.",
    );
    expect(outcomeText({ kind: "rejected", reason: "BAD_NAME", problem: "control" }, "ko")).toBe(
      "이름에 제어 문자를 쓸 수 없어요.",
    );
  });

  test("BEV-CAM only: no page or server code opens a local camera", async () => {
    const files = [
      ...readdirSync(new URL("../../ui", import.meta.url)).map((f) => new URL(`../../ui/${f}`, import.meta.url)),
      ...["session.ts", "http.ts", "main.ts", "bundle.ts"].map((f) => new URL(`../../recorder/${f}`, import.meta.url)),
    ];
    for (const f of files) {
      const text = await Bun.file(f).text();
      expect(text).not.toMatch(/getUserMedia|mediaDevices|front.?cam/i);
    }
  });
});
