import { describe, expect, test } from "bun:test";
import { readdirSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import type { HiddenReason, ViewState } from "../../recorder/contracts.ts";
import { outcomeText, render, renderBadge, type ViewPoll } from "../../ui/app.ts";
import { parseLang, STRINGS, t, type Lang } from "../../ui/i18n.ts";
import { IDS, Page } from "../../ui/viewer.tsx";

const fixture = async (name: string): Promise<ViewState> =>
  Bun.file(new URL(`../fixtures/view/${name}.json`, import.meta.url)).json();
const reply = async (name: string): Promise<ViewPoll> => ({
  kind: "reply",
  view: await fixture(name),
});

function page(poll: ViewPoll, lang: Lang) {
  return renderToStaticMarkup(
    <Theme theme={neutralTheme} mode="dark">
      <Page
        screen={render(poll, lang)}
        badge={renderBadge({ kind: "no_reply" }, null, 0, lang)}
        recording={{ name: "lap 1", started_at: 0 }}
        relayUrl="https://relay.test/anon"
        broadcast="bev-01"
        outcome=""
        pending={false}
        onRestart={() => {}}
        lang={lang}
      />
    </Theme>,
  );
}

const HANGUL = /[가-힣]/;
const REASONS = Object.keys({
  person: 0,
  stale: 0,
  missing_reply: 0,
  rejected: 0,
  recalibrate: 0,
  gate_closed: 0,
  no_path: 0,
} satisfies Record<HiddenReason, 0>) as HiddenReason[];

describe("every string has both languages", () => {
  test("each key has English and Korean, with the same {0} slots", () => {
    for (const [key, text] of Object.entries(STRINGS)) {
      expect(text.en.length, key).toBeGreaterThan(0);
      expect(text.ko, key).toMatch(HANGUL);
      expect(text.ko.includes("{0}"), key).toBe(text.en.includes("{0}"));
    }
  });

  test("a filled-in value is literal text, $ patterns included", () => {
    expect(t("en", "recording.named", "a$'b")).toBe("recording: a$'b");
    expect(t("en", "recording.named", "Run $& 1")).toBe("recording: Run $& 1");
    expect(t("en", "recording.named", "a$$b $` $1")).toBe("recording: a$$b $` $1");
    expect(t("ko", "restart.ok", "Run $& 1")).toBe('다시 시작했어요. 녹화 "Run $& 1"을 열었어요.');
    expect(outcomeText({ kind: "ok", session: { id: "x", name: "a$'b", started_at: 0 } })).toBe(
      'Restarted; recording "a$\'b" opened',
    );
  });

  test("names stay untranslated in Korean", () => {
    expect(t("ko", "stage.label")).toContain("BEV-CAM");
    expect(t("ko", "hidden.recalibrate")).toContain("python -m topst_nav calibrate");
    expect(t("ko", "restart.restarting")).toContain("Pi160");
  });

  test("Korean is the default unless the tab stored English, as in topst-mini", () => {
    expect(parseLang(null)).toBe("ko");
    expect(parseLang("ko")).toBe("ko");
    expect(parseLang("en")).toBe("en");
    expect(parseLang("fr")).toBe("ko");
  });
});

describe("Korean page", () => {
  test("every hidden reason reads in Korean on the route badge", async () => {
    const base = await fixture("person");
    for (const reason of REASONS) {
      const poll: ViewPoll = {
        kind: "reply",
        view: { ...base, route_visible: false, reason } as ViewState,
      };
      expect(render(poll, "ko").route).toBe(t("ko", `hidden.${reason}`));
      expect(page(poll, "ko")).toContain(`경로 ${t("ko", `hidden.${reason}`)}`);
    }
  });

  test("header, Restart, camera bar, legend, light, facts and outcomes read in Korean", async () => {
    const html = page(await reply("live_ready"), "ko");
    for (const word of ["녹화: lap 1", "다시 시작", "녹화 이름", "연결됨", "라이브", "출발", "도착", "장애물 2개"]) {
      expect(html).toContain(word);
    }
    for (const word of ["경로 표시", "신호등", "신호 없음", "프레임", "세션", "거부", "언어"])
      expect(html).toContain(word);
    expect(page({ kind: "no_reply" }, "ko")).toContain("다시 시작 중");
    expect(outcomeText({ kind: "rejected", reason: "RESTARTING" }, "ko")).toContain("Pi160");
    expect(outcomeText({ kind: "failed", error: "HTTP 500" }, "ko")).toBe("다시 시작 실패: HTTP 500");
    expect(renderBadge({ kind: "no_reply" }, { name: "MOCK · lap 1", started_at: 0 }, 0, "ko").text).toBe(
      "모의 빨강 10초",
    );
  });
});

describe("the toggle changes words only", () => {
  test("the KOR/ENG switch sits in the header and marks the chosen language", async () => {
    for (const lang of ["en", "ko"] as const) {
      const html = page(await reply("live_ready"), lang);
      const header = html.slice(html.indexOf("<header"), html.indexOf("</header>"));
      expect(header).toContain(`id="${IDS.lang}"`);
      expect(header).toContain("English");
      expect(header).toContain("한국어");
      expect(header).toMatch(
        new RegExp(`aria-checked="true"[^>]*data-value="${lang}"|data-value="${lang}"[^>]*aria-checked="true"`),
      );
    }
  });

  test("both languages make the same navigation decisions and paint the same elements", async () => {
    const polls: ViewPoll[] = [{ kind: "waiting" }, { kind: "no_reply" }];
    for (const name of ["starting", "live_ready", "person", "recalibrate"]) polls.push(await reply(name));
    const decisions = (lang: Lang, poll: ViewPoll) => {
      const { route: _route, rejects: _rejects, ...rest } = render(poll, lang);
      return rest;
    };
    const skeleton = (html: string) => ({
      ids: [...html.matchAll(/ id="([^"]+)"/g)].map((m) => m[1]),
      states: [...html.matchAll(/data-state="([^"]+)"/g)].map((m) => m[1]),
      video: html.match(/<div id="video"[^>]*>/)![0],
      player: html.match(/<moq-watch[^>]*>/)![0],
    });
    for (const poll of polls) {
      expect(decisions("ko", poll)).toEqual(decisions("en", poll));
      expect(skeleton(page(poll, "ko"))).toEqual(skeleton(page(poll, "en")));
    }
    expect(page(await reply("live_ready"), "en")).toContain(">Restart<");
    expect(page(await reply("live_ready"), "ko")).not.toContain(">Restart<");
  });

  test("the choice stays in the tab: no cookie, so no request carries it", async () => {
    for (const f of readdirSync(new URL("../../ui", import.meta.url)).filter((f) => /\.tsx?$/.test(f))) {
      const text = await Bun.file(new URL(`../../ui/${f}`, import.meta.url)).text();
      expect(text, f).not.toContain("document.cookie");
    }
  });
});
