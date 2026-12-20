// ui/chat.ts: the opening chat that names a recording, ported from topst-mini grid-navigation (live/web.py chat_reply,
// ui/viewer.jsx Setup). Pure: no DOM, no fetch, no clock; the random source is passed in.
// The chat only names a recording through the same Restart the header sends. It commands no motion and decides no route.
import type { NameProblem, SessionCommand } from "../recorder/contracts.ts";
import { checkName } from "../recorder/wire.ts";
import type { RestartResult, ViewPoll } from "./app.ts";
import type { Lang } from "./i18n.ts";

/** topst-mini's quick-start words, adjective then noun. */
export const QUICK_WORDS: Record<Lang, { readonly first: readonly string[]; readonly last: readonly string[] }> = {
  ko: { first: ["푸른", "고요한", "맑은", "작은", "밝은"], last: ["궤도", "혜성", "달빛", "별빛", "노을"] },
  en: {
    first: ["Blue", "Quiet", "Clear", "Bright", "Silver"],
    last: ["Orbit", "Comet", "Moon", "Star", "Nova"],
  },
};

/** An integer in [0, n). The page passes one built on crypto.getRandomValues; tests pass a fixed one. */
export type RandomBelow = (n: number) => number;

/** "<adjective> <noun> <100..999>", as topst-mini's quick start names a session. */
export function quickName(lang: Lang, randomBelow: RandomBelow): string {
  const { first, last } = QUICK_WORDS[lang];
  return `${first[randomBelow(first.length)]} ${last[randomBelow(last.length)]} ${100 + randomBelow(900)}`;
}

export type ChatError =
  | { readonly kind: "name"; readonly problem: NameProblem }
  | { readonly kind: "restart"; readonly result: RestartResult };

export type Chat =
  /** The greeting and the name box. */
  | { readonly phase: "naming"; readonly error: ChatError | null }
  /** The Restart is on its way. `old` holds every session a /view reply has named since the name was given. */
  | { readonly phase: "sending"; readonly name: string; readonly old: readonly string[] }
  /**
   * Restart answered ok when the tab had sent `from` /view requests. Waiting for a reply to a later request
   * that reports LIVE for a session not in `old`. Replies to requests up to `from` only add to `old`.
   */
  | { readonly phase: "starting"; readonly name: string; readonly old: readonly string[]; readonly from: number }
  /** Finished or skipped: the normal page shows. */
  | { readonly phase: "done" };

export type ChatEvent =
  /** A typed or quick name. `session` is the session the newest /view reply named, if any. */
  | { readonly kind: "submit"; readonly text: string; readonly session: string | null }
  | { readonly kind: "skip" }
  /** The Restart's answer. `requested` is how many /view requests the tab had sent when it arrived. */
  | { readonly kind: "restarted"; readonly result: RestartResult; readonly requested: number }
  /** One /view poll. `request` numbers its request, from 1, in the order the tab sent them. */
  | { readonly kind: "view"; readonly poll: ViewPoll; readonly request: number };

export const CHAT_START: Chat = { phase: "naming", error: null };

/** The chat with the poll's session added to `old`, or the same chat when it is no reply or already there. */
function remember<C extends { readonly old: readonly string[] }>(chat: C, poll: ViewPoll): C {
  return poll.kind === "reply" && !chat.old.includes(poll.view.session_id)
    ? { ...chat, old: [...chat.old, poll.view.session_id] }
    : chat;
}

/**
 * One chat step. `send` is the one request it asks for: a Restart with the name, or nothing.
 * The old worker keeps answering /view with its LIVE session until it exits, and a reply requested before the
 * Restart was answered can arrive after it. So only a reply requested after the answer can finish the chat,
 * and only for a session no reply named before then.
 */
export function chatStep(chat: Chat, event: ChatEvent): { readonly chat: Chat; readonly send: SessionCommand | null } {
  const stay = { chat, send: null };
  if (event.kind === "skip") return chat.phase === "sending" ? stay : { chat: { phase: "done" }, send: null };
  switch (chat.phase) {
    case "naming": {
      if (event.kind !== "submit") return stay;
      const check = checkName(event.text);
      if (!check.ok) return { chat: { phase: "naming", error: { kind: "name", problem: check.problem } }, send: null };
      return {
        chat: { phase: "sending", name: check.name, old: event.session === null ? [] : [event.session] },
        send: { kind: "restart", name: check.name },
      };
    }
    case "sending":
      if (event.kind === "view") return { chat: remember(chat, event.poll), send: null };
      if (event.kind !== "restarted") return stay;
      return event.result.kind === "ok"
        ? { chat: { phase: "starting", name: chat.name, old: chat.old, from: event.requested }, send: null }
        : { chat: { phase: "naming", error: { kind: "restart", result: event.result } }, send: null };
    case "starting": {
      if (event.kind !== "view") return stay;
      if (event.request <= chat.from) return { chat: remember(chat, event.poll), send: null };
      if (event.poll.kind !== "reply") return stay;
      const v = event.poll.view;
      return v.capture === "LIVE" && !chat.old.includes(v.session_id) ? { chat: { phase: "done" }, send: null } : stay;
    }
    case "done":
      return stay;
  }
}
