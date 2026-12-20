// recorder/wire.ts: the runtime checks for contracts.ts that the server and the page share, so both apply one rule.
// Pure: no I/O. recorder/http.ts guards its routes with them; ui/ (bundled for the browser) parses with them too.
import type { HiddenReason, NameProblem, ViewState } from "./contracts.ts";

/** The recorder's limit for a recording name, in UTF-16 code units (topst-mini live/web.py). */
export const NAME_LIMIT = 60;

export type NameCheck =
  { readonly ok: true; readonly name: string } | { readonly ok: false; readonly problem: NameProblem };

/** Every C0 and C1 control and DEL. NEL (U+0085) is one, and the only one Postgres's [:space:] adds to JS trim(). */
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;

/**
 * The one recording-name rule: no control character anywhere, then trimmed, then 1..60 UTF-16 code units.
 * A name that passes always has a character outside Postgres's [:space:], so experiment.sessions.name's
 * CHECK (name ~ '[^[:space:]]') accepts it: [:space:] there is 9-d, 20, 85, 2000-2006, 2008-200a, 2028, 2029,
 * 205f and 3000, and all but 85 (a control) are trimmed.
 */
export function checkName(raw: string): NameCheck {
  if (CONTROL.test(raw)) return { ok: false, problem: "control" };
  const name = raw.trim();
  if (!name) return { ok: false, problem: "empty" };
  if (name.length > NAME_LIMIT) return { ok: false, problem: "too_long" };
  return { ok: true, name };
}

const CAPTURES = new Set(["STARTING", "LIVE"]);
const HIDDEN_REASONS: Record<HiddenReason, true> = {
  person: true,
  stale: true,
  missing_reply: true,
  rejected: true,
  gate_closed: true,
  no_path: true,
  recalibrate: true,
};

const isCounts = (v: unknown) =>
  typeof v === "object" && v !== null && !Array.isArray(v) && Object.values(v).every((n) => typeof n === "number");

/** The ViewState facts the server relies on (a session to bind, no motion fields) and the page draws from
 *  (a capture state, a known reason exactly when the route is hidden, reject counts). */
export function isViewState(v: unknown): v is ViewState {
  if (typeof v !== "object" || v === null) return false;
  const o = v as Record<string, unknown>;
  return (
    typeof o.session_id === "string" &&
    /^[0-9a-f]{32}$/.test(o.session_id) &&
    CAPTURES.has(o.capture as string) &&
    typeof o.route_visible === "boolean" &&
    (o.route_visible ? o.reason === null : Object.hasOwn(HIDDEN_REASONS, o.reason as string)) &&
    isCounts(o.rejects) &&
    Array.isArray(o.path) &&
    o.path.length === 0 &&
    o.motion_clearance === null
  );
}
