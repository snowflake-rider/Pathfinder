import { describe, expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import type { SessionCommand, ViewState } from "../../recorder/contracts.ts";
import { render, renderBadge, type ViewPoll } from "../../ui/app.ts";
import { checkName } from "../../recorder/wire.ts";
import { CHAT_START, chatStep, quickName, type Chat, type ChatEvent } from "../../ui/chat.ts";
import type { Lang } from "../../ui/i18n.ts";
import { CHAT_IDS, IDS, Page } from "../../ui/viewer.tsx";

const fixture = async (name: string): Promise<ViewState> =>
  Bun.file(new URL(`../fixtures/view/${name}.json`, import.meta.url)).json();

const reply = (view: ViewState, request: number): ChatEvent => ({
  kind: "view",
  poll: { kind: "reply", view },
  request,
});

/** Runs events through the chat and collects every request it asks for. */
function run(events: ChatEvent[], from: Chat = CHAT_START) {
  const sends: SessionCommand[] = [];
  let chat = from;
  for (const e of events) {
    const next = chatStep(chat, e);
    chat = next.chat;
    if (next.send) sends.push(next.send);
  }
  return { chat, sends };
}

function page(chat: Chat, lang: Lang) {
  return renderToStaticMarkup(
    <Theme theme={neutralTheme} mode="dark">
      <Page
        screen={render({ kind: "waiting" }, lang)}
        badge={renderBadge({ kind: "no_reply" }, null, 0, lang)}
        recording={null}
        relayUrl="https://relay.test/anon"
        broadcast="bev-01"
        outcome=""
        pending={false}
        onRestart={() => {}}
        lang={lang}
        chat={{ chat, onSubmit: () => {}, onQuick: () => {}, onSkip: () => {} }}
      />
    </Theme>,
  );
}

describe("session names (topst-mini live/web.py chat_reply)", () => {
  test("control characters are refused before trimming", () => {
    for (const raw of ["lap\u00071", "lap\n1", "\tlap", "lap\u0000", "lap\u007f1", "lap\u00851", "\u0085", "lap\u009f"])
      expect(checkName(raw)).toEqual({ ok: false, problem: "control" });
    expect(checkName("lap\u00a01").ok).toBe(true);
  });

  test("nothing Postgres counts as space alone gets through: Unicode spaces trim to empty", () => {
    // experiment.sessions.name CHECK (name ~ '[^[:space:]]'); its [:space:] is 9-d, 20, 85, 2000-2006, 2008-200a,
    // 2028, 2029, 205f, 3000 (measured on the recorder database). 85 is a control; the rest trim.
    for (const raw of ["\u3000", "\u2028\u2029", "\u2000\u200a\u205f", " \u00a0 "])
      expect(checkName(raw)).toEqual({ ok: false, problem: "empty" });
  });

  test("empty or blank names are refused; others are trimmed", () => {
    expect(checkName("")).toEqual({ ok: false, problem: "empty" });
    expect(checkName("   ")).toEqual({ ok: false, problem: "empty" });
    expect(checkName("  lap 1  ")).toEqual({ ok: true, name: "lap 1" });
  });

  test("the limit is 60 UTF-16 code units after trimming, Korean and emoji included", () => {
    expect(checkName("가".repeat(60))).toEqual({ ok: true, name: "가".repeat(60) });
    expect(checkName("가".repeat(61))).toEqual({ ok: false, problem: "too_long" });
    expect(checkName("😀".repeat(30)).ok).toBe(true);
    expect(checkName("😀".repeat(30) + "a")).toEqual({ ok: false, problem: "too_long" });
    expect(checkName(` ${"a".repeat(60)} `).ok).toBe(true);
  });
});

describe("quick names", () => {
  test("adjective, noun and 100..999 from topst-mini's word lists, in each language", () => {
    expect(quickName("ko", () => 0)).toBe("푸른 궤도 100");
    expect(quickName("ko", (n) => n - 1)).toBe("밝은 노을 999");
    expect(quickName("en", () => 0)).toBe("Blue Orbit 100");
    expect(quickName("en", (n) => n - 1)).toBe("Silver Nova 999");
    expect(checkName(quickName("ko", (n) => n - 1)).ok).toBe(true);
  });
});

describe("the chat only names a recording through Restart", () => {
  test("a name sends exactly one Restart carrying that name, then waits for a new LIVE session", async () => {
    const live = await fixture("live_ready");
    const old = live.session_id;
    const fresh = { ...live, session_id: "f".repeat(32) };
    const step1 = run([{ kind: "submit", text: "  lap 1 ", session: old }]);
    expect(step1.sends).toEqual([{ kind: "restart", name: "lap 1" }]);
    expect(JSON.stringify(step1.sends[0])).toBe('{"kind":"restart","name":"lap 1"}');

    const { chat, sends } = run(
      [
        { kind: "submit", text: "  lap 1 ", session: old },
        { kind: "submit", text: "lap 2", session: old },
        { kind: "restarted", result: { kind: "ok", session: { id: "x", name: "lap 1", started_at: 0 } }, requested: 4 },
        reply(live, 5), // the old worker, still answering /view while it drains
        { kind: "view", poll: { kind: "no_reply" }, request: 6 },
        reply({ ...fresh, capture: "STARTING" }, 7),
      ],
      CHAT_START,
    );
    expect(sends).toHaveLength(1);
    expect(chat).toEqual({ phase: "starting", name: "lap 1", old: [old], from: 4 });
    const done = run([reply(fresh, 8), { kind: "submit", text: "lap 3", session: null }], chat);
    expect(done).toEqual({ chat: { phase: "done" }, sends: [] });
  });

  test("Quick start before any /view reply: the old session's replies never finish the chat", async () => {
    const live = await fixture("live_ready");
    const fresh = { ...live, session_id: "f".repeat(32) };
    const ok: ChatEvent = {
      kind: "restarted",
      result: { kind: "ok", session: { id: "x", name: "Blue Orbit 100", started_at: 0 } },
      requested: 1,
    };
    // The first /view (request 1) was in flight at submit and is still in flight when the Restart is answered.
    const { chat } = run([
      { kind: "submit", text: "Blue Orbit 100", session: null },
      ok,
      reply(live, 1), // requested before the answer: the old session
      reply(live, 2), // requested after it, but the old worker still answers while it drains
    ]);
    expect(chat).toEqual({ phase: "starting", name: "Blue Orbit 100", old: [live.session_id], from: 1 });
    expect(run([reply(fresh, 3)], chat).chat).toEqual({ phase: "done" });
  });

  test("a reply that reaches the chat while the Restart is on its way names an old session", async () => {
    const live = await fixture("live_ready");
    const fresh = { ...live, session_id: "f".repeat(32) };
    const { chat } = run([
      { kind: "submit", text: "lap 1", session: null },
      reply(live, 1),
      { kind: "restarted", result: { kind: "ok", session: { id: "x", name: "lap 1", started_at: 0 } }, requested: 2 },
      reply(fresh, 2), // requested before the answer: never finishes the chat, whatever it names
      reply(live, 3),
    ]);
    expect(chat).toEqual({ phase: "starting", name: "lap 1", old: [live.session_id, fresh.session_id], from: 2 });
  });

  test("Skip sends nothing, before or after a name", () => {
    expect(run([{ kind: "skip" }])).toEqual({ chat: { phase: "done" }, sends: [] });
    const starting: Chat = { phase: "starting", name: "lap 1", old: [], from: 0 };
    expect(run([{ kind: "skip" }], starting)).toEqual({ chat: { phase: "done" }, sends: [] });
  });

  test("a bad name or a refused Restart goes back to naming and sends nothing more", () => {
    expect(run([{ kind: "submit", text: "a\nb", session: null }]).sends).toEqual([]);
    const refused = run([
      { kind: "submit", text: "lap 1", session: null },
      { kind: "restarted", result: { kind: "rejected", reason: "RESTARTING" }, requested: 0 },
    ]);
    expect(refused.sends).toHaveLength(1);
    expect(refused.chat).toEqual({
      phase: "naming",
      error: { kind: "restart", result: { kind: "rejected", reason: "RESTARTING" } },
    });
  });
});

describe("the chat on the page", () => {
  test("it shows first, in Korean and in English, in place of the viewer", () => {
    const ko = page(CHAT_START, "ko");
    for (const word of [
      "Pathfinder에 오신 걸 환영해요!",
      "이번 세션의 이름을 정해 주세요.",
      "빠른 시작",
      "건너뛰기",
      "세션 이름 입력",
    ]) {
      expect(ko).toContain(word);
    }
    const en = page(CHAT_START, "en");
    for (const word of ["Welcome to Pathfinder!", "What should we call this session?", "Quick start", "Skip"]) {
      expect(en).toContain(word);
    }
    for (const html of [ko, en]) {
      expect(html).toContain(`id="${IDS.lang}"`);
      expect(html).toContain(`id="${CHAT_IDS.name}"`);
      expect(html).not.toContain("<moq-watch");
      expect(html).not.toContain("Rover Path Planner");
    }
  });

  test("after a name it shows the name and Starting stream; errors read in the chosen language", () => {
    const html = page({ phase: "starting", name: "푸른 궤도 100", old: [], from: 0 }, "ko");
    expect(html).toContain("푸른 궤도 100");
    expect(html).toContain("스트리밍 준비 중");
    expect(html).not.toContain(`id="${CHAT_IDS.name}"`);
    expect(page({ phase: "naming", error: { kind: "name", problem: "too_long" } }, "ko")).toContain(
      "이름은 60자까지 쓸 수 있어요.",
    );
    expect(page({ phase: "naming", error: { kind: "name", problem: "control" } }, "en")).toContain(
      "control characters",
    );
  });

  test("once done, the normal viewer shows", () => {
    const html = page({ phase: "done" }, "en");
    expect(html).toContain("<moq-watch");
    expect(html).not.toContain(`id="${CHAT_IDS.chat}"`);
  });
});
