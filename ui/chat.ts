// ui/chat.ts: the opening chat that names a recording, ported from topst-mini grid-navigation (live/web.py chat_reply,
// ui/viewer.jsx Setup). Pure: no DOM, no fetch, no clock; the random source is passed in.
// The chat only names a recording through the same Restart the header sends. It commands no motion and decides no route.
import type { SessionCommand } from "../recorder/contracts.ts";
import type { RestartResult, ViewPoll } from "./app.ts";
import type { Lang } from "./i18n.ts";

/** The recorder's limit, in UTF-16 code units (topst-mini live/web.py). */
export const NAME_LIMIT = 60;

export type NameProblem = "control" | "empty" | "too_long";
export type NameCheck =
  { readonly ok: true; readonly name: string } | { readonly ok: false; readonly problem: NameProblem };

/** topst-mini's rule: no control character anywhere, then trimmed, then 1..60 UTF-16 code units. */
export function checkName(raw: string): NameCheck {
  if ([...raw].some((c) => c.codePointAt(0)! < 32)) return { ok: false, problem: "control" };
  const name = raw.trim();
  if (!name) return { ok: false, problem: "empty" };
  if (name.length > NAME_LIMIT) return { ok: false, problem: "too_long" };
  return { ok: true, name };
}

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
  /** The Restart is on its way. */
  | { readonly phase: "sending"; readonly name: string; readonly after: string | null }
  /** Restart answered ok; waiting for /view to report a session other than `after`, LIVE. */
  | { readonly phase: "starting"; readonly name: string; readonly after: string | null }
  /** Finished or skipped: the normal page shows. */
  | { readonly phase: "done" };

export type ChatEvent =
  /** A typed or quick name. `session` is the session the newest /view reply named, if any. */
  | { readonly kind: "submit"; readonly text: string; readonly session: string | null }
  | { readonly kind: "skip" }
  | { readonly kind: "restarted"; readonly result: RestartResult }
  | { readonly kind: "view"; readonly poll: ViewPoll };

export const CHAT_START: Chat = { phase: "naming", error: null };

/** One chat step. `send` is the one request it asks for: a Restart with the name, or nothing. */
export function chatStep(chat: Chat, event: ChatEvent): { readonly chat: Chat; readonly send: SessionCommand | null } {
  const stay = { chat, send: null };
  if (event.kind === "skip") return chat.phase === "sending" ? stay : { chat: { phase: "done" }, send: null };
  switch (chat.phase) {
    case "naming": {
      if (event.kind !== "submit") return stay;
      const check = checkName(event.text);
      if (!check.ok) return { chat: { phase: "naming", error: { kind: "name", problem: check.problem } }, send: null };
      return {
        chat: { phase: "sending", name: check.name, after: event.session },
        send: { kind: "restart", name: check.name },
      };
    }
    case "sending":
      if (event.kind !== "restarted") return stay;
      return event.result.kind === "ok"
        ? { chat: { phase: "starting", name: chat.name, after: chat.after }, send: null }
        : { chat: { phase: "naming", error: { kind: "restart", result: event.result } }, send: null };
    case "starting": {
      if (event.kind !== "view" || event.poll.kind !== "reply") return stay;
      const v = event.poll.view;
      return v.capture === "LIVE" && v.session_id !== chat.after ? { chat: { phase: "done" }, send: null } : stay;
    }
    case "done":
      return stay;
  }
}
