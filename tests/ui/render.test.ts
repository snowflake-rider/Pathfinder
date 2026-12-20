import { describe, expect, test } from "bun:test";
import { readdirSync } from "node:fs";
import type { SignalView, ViewState } from "../../recorder/contracts.ts";
import { IDS, mockSignal, outcomeText, render, renderBadge, type SignalPoll } from "../../ui/app.ts";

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
    expect(render(reply(await fixture("recalibrate"))).route).toContain("topst calibrate");
    expect(render(reply(await fixture("starting")))).toMatchObject({ seq: "-", obstacles: "-", rejects: "none" });
  });

  test("the session shown is the reply's session", async () => {
    const v = await fixture("live_ready");
    expect(render(reply(v)).session).toBe(v.session_id);
  });
});

describe("light badge", () => {
  const signal = (s: Partial<NonNullable<SignalView>>): SignalPoll => ({
    kind: "reply",
    signal: { node_id: "hh-01", signal: "RED", remaining_seconds: 4, confidence: 0.9, received_at_ms: 0, online: true, ...s },
  });

  test("shows the colour and remaining seconds of the latest reading", () => {
    expect(renderBadge(signal({}), null, 0)).toEqual({ colour: "RED", text: "RED 4 s", grey: false, mock: false });
    expect(renderBadge(signal({ signal: "GREEN", remaining_seconds: null }), null, 0).text).toBe("GREEN");
  });

  test("greys out while offline (2 s of silence), before the first reading, and when /signal does not answer", () => {
    for (const poll of [signal({ online: false }), { kind: "reply", signal: null } as const, { kind: "no_reply" } as const]) {
      expect(renderBadge(poll, null, 0)).toMatchObject({ grey: true, text: "no signal" });
    }
  });

  test("a MOCK · recording counts a fixed 10 s cycle from started_at and ignores /signal", () => {
    const rec = { name: "MOCK · lap 1", started_at: 1_000_000 };
    expect(renderBadge(signal({ online: false }), rec, 1_000_000)).toEqual({
      colour: "RED",
      text: "mock RED 10 s",
      grey: false,
      mock: true,
    });
    expect(mockSignal(rec.started_at, rec.started_at + 9_999)).toEqual({ signal: "RED", seconds: 1 });
    expect(mockSignal(rec.started_at, rec.started_at + 10_000)).toEqual({ signal: "GREEN", seconds: 10 });
    expect(mockSignal(rec.started_at, rec.started_at + 19_000)).toEqual({ signal: "GREEN", seconds: 1 });
    expect(mockSignal(rec.started_at, rec.started_at + 20_000)).toEqual({ signal: "RED", seconds: 10 });
    expect(mockSignal(rec.started_at, rec.started_at - 5_000)).toEqual({ signal: "RED", seconds: 10 });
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

  test("the badge sits beside the video, never inside it", async () => {
    const html = await Bun.file(new URL("../../ui/index.html", import.meta.url)).text();
    const video = html.slice(html.indexOf('id="video"'), html.indexOf("</section>"));
    expect(video).not.toContain('id="light"');
    expect(html).toContain('id="light"');
  });
});

describe("page wiring", () => {
  test("index.html has every element app.ts paints", async () => {
    const html = await Bun.file(new URL("../../ui/index.html", import.meta.url)).text();
    for (const id of Object.values(IDS)) expect(html).toContain(`id="${id}"`);
  });

  test("outcomes read as text", () => {
    expect(outcomeText({ kind: "ok", session: { id: "x", name: "run 1", started_at: 0 } })).toContain("run 1");
    expect(outcomeText({ kind: "rejected", reason: "RESTARTING" })).toContain("restarting");
    expect(outcomeText({ kind: "rejected", reason: "BAD_ORIGIN" })).toContain("Refused");
  });

  test("BEV-CAM only: no page or server code opens a local camera", async () => {
    const files = [
      ...readdirSync(new URL("../../ui", import.meta.url)).map((f) => new URL(`../../ui/${f}`, import.meta.url)),
      ...["session.ts", "http.ts", "main.ts"].map((f) => new URL(`../../recorder/${f}`, import.meta.url)),
    ];
    for (const f of files) {
      const text = await Bun.file(f).text();
      expect(text).not.toMatch(/getUserMedia|mediaDevices|front.?cam/i);
    }
  });
});
