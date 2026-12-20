import { describe, expect, test } from "bun:test";
import { readdirSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import type { RecordingView, ViewState } from "../../recorder/contracts.ts";
import { render, renderBadge, type ViewPoll } from "../../ui/app.ts";
import { IDS, Page, PageBoundary, Stage } from "../../ui/viewer.tsx";

const fixture = async (name: string): Promise<ViewState> =>
  Bun.file(new URL(`../fixtures/view/${name}.json`, import.meta.url)).json();
const reply = async (name: string): Promise<ViewPoll> => ({ kind: "reply", view: await fixture(name) });

/** The page's markup for one poll, as the browser first paints it. */
function page(poll: ViewPoll, recording: RecordingView = null, outcome = "") {
  return renderToStaticMarkup(
    <Theme theme={neutralTheme} mode="dark">
      <Page
        screen={render(poll)}
        badge={renderBadge({ kind: "no_reply" }, recording, 0)}
        recording={recording}
        relayUrl="https://relay.test/anon"
        broadcast="bev-01"
        outcome={outcome}
        pending={false}
        onRestart={() => {}}
      />
    </Theme>,
  );
}

const videoBox = (html: string) => html.match(/<div id="video"[^>]*>/)![0];

describe("the page draws what /view says", () => {
  test("LIVE shows the video and no placeholder", async () => {
    const html = page(await reply("live_ready"));
    expect(videoBox(html)).not.toContain("hidden");
    expect(html).not.toContain(`id="${IDS.noVideo}"`);
    expect(html).toContain('<moq-watch url="https://relay.test/anon" name="bev-01">');
    expect(html).toContain("Route shown");
    expect(html).toContain('data-state="LIVE"');
  });

  test("outside LIVE the video is hidden, never left on screen, and the player stays mounted", async () => {
    for (const poll of [await reply("starting"), { kind: "waiting" } as const, { kind: "no_reply" } as const]) {
      const html = page(poll);
      expect(videoBox(html)).toContain("hidden");
      expect(html).toContain(`id="${IDS.noVideo}"`);
      expect(html).toContain("<moq-watch");
    }
  });

  test("a hidden route names its reason", async () => {
    expect(page(await reply("person"))).toContain("Route hidden: person in view");
    expect(page(await reply("recalibrate"))).toContain("python -m topst_nav calibrate");
    expect(page(await reply("starting"))).toContain("waiting for three clean pairs");
  });

  test("RESTARTING has no Restart; any reply offers Restart with an optional name", async () => {
    const restarting = page({ kind: "no_reply" });
    expect(restarting).toContain('data-state="RESTARTING"');
    expect(restarting).not.toContain(`id="${IDS.restart}"`);
    for (const name of ["starting", "live_ready", "person", "recalibrate"]) {
      const html = page(await reply(name));
      expect(html).toContain(`id="${IDS.restartForm}"`);
      expect(html).toContain(`id="${IDS.name}"`);
      expect(html).toMatch(/<button type="submit"[^>]*id="restart"/);
    }
  });

  test("the header names the open recording and the last Restart's outcome shows", async () => {
    const html = page(
      await reply("live_ready"),
      { name: "lap 1", started_at: 0 },
      'Restarted; recording "lap 1" opened',
    );
    expect(html).toContain("recording: lap 1");
    expect(html).toContain("Restarted; recording &quot;lap 1&quot; opened");
    expect(page(await reply("live_ready"))).toContain("no recording");
  });

  test("every element id the page paints is there for a reply", async () => {
    const html = page(await reply("live_ready"));
    for (const id of Object.values(IDS).filter((id) => id !== IDS.noVideo)) expect(html).toContain(`id="${id}"`);
  });
});

describe("a render error never stops the polls", () => {
  const props = (resetKey: unknown) => ({ resetKey, fallback: "fallback", children: "page" });

  test("after an error the boundary paints its fallback until the next poll, then tries the page again", () => {
    const first = {};
    const next = {};
    let state = PageBoundary.getDerivedStateFromProps(props(first), { failed: false, key: undefined })!;
    expect(state).toEqual({ failed: false, key: first });
    state = { ...state, ...PageBoundary.getDerivedStateFromError() };
    expect(PageBoundary.getDerivedStateFromProps(props(first), state)).toBeNull();
    const boundary = new PageBoundary(props(first));
    boundary.state = state;
    expect(boundary.render()).toBe("fallback");
    expect(PageBoundary.getDerivedStateFromProps(props(next), state)).toEqual({ failed: false, key: next });
  });
});

describe("traffic light never affects the navigation display", () => {
  test("the badge sits beside the video, never inside it", async () => {
    const screen = render(await reply("live_ready"));
    const stage = renderToStaticMarkup(<Stage screen={screen} relayUrl="" broadcast="" />);
    expect(stage).not.toContain(`id="${IDS.light}"`);
    expect(page(await reply("live_ready"))).toContain(`id="${IDS.light}"`);
  });

  test("the video box and the route legend read the same whatever the light says", async () => {
    const poll = await reply("live_ready");
    const navigation = (html: string) => [
      html.slice(html.indexOf(`id="${IDS.stage}"`), html.indexOf(`id="${IDS.light}"`)),
      html.slice(html.indexOf("<figcaption"), html.indexOf("</figcaption>")),
    ];
    const plain = page(poll);
    const mock = page(poll, { name: "MOCK · lap 1", started_at: 0 });
    expect(mock).toContain("mock RED 10 s");
    expect(mock).toContain('class="countdown"');
    expect(plain).toContain("no signal");
    expect(navigation(mock)).toEqual(navigation(plain));
  });
});

describe("nothing on the page commands rover motion", () => {
  test("the page requests only /view, /signal, /recording and POST /command", async () => {
    const urls = new Set<string>();
    for (const f of readdirSync(new URL("../../ui", import.meta.url)).filter((f) => /\.tsx?$/.test(f))) {
      const text = await Bun.file(new URL(`../../ui/${f}`, import.meta.url)).text();
      for (const m of text.matchAll(/(?:fetch|getJson)\("([^"]+)"/g)) urls.add(m[1]!);
    }
    expect([...urls].sort()).toEqual(["/command", "/recording", "/signal", "/view"]);
  });
});
