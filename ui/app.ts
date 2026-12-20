// ui/app.ts: the viewer page's logic (design doc › Viewer › Page). All decision logic is render(); ui/viewer.tsx paints.
// Pure: no DOM, no fetch, no clock reads. The words come from ./i18n.ts; lang changes text only, never a decision.
import { t, type Lang } from "./i18n.ts";
import type {
  HiddenReason,
  NameProblem,
  RecordingView,
  SessionCommand,
  SessionOutcome,
  SignalColour,
  SignalView,
  ViewState,
} from "../recorder/contracts.ts";
import { checkName, isViewState, NAME_LIMIT } from "../recorder/wire.ts";

export const VIEW_POLL_MS = 250;
export const SIGNAL_POLL_MS = 500;
export const RECORDING_POLL_MS = 1000;

/** The newest /view poll, as the tab knows it. A reloaded tab starts at "waiting". */
export type ViewPoll =
  { readonly kind: "waiting" } | { readonly kind: "reply"; readonly view: ViewState } | { readonly kind: "no_reply" };

/** A /view body as a poll: the same ViewState rule the page host applies, so a body it cannot draw is no reply. */
export function parseView(body: unknown): ViewPoll {
  return isViewState(body) ? { kind: "reply", view: body } : { kind: "no_reply" };
}

export type Label = "CONNECTING" | "STARTING" | "LIVE" | "RESTARTING";
/** The BEV-CAM status dot beside the camera name. */
export type CameraState = "online" | "connecting" | "offline";
/** How the route badge reads: green while the route shows, amber when a person or a fault hides it, plain while it waits. */
export type RouteTone = "shown" | "alert" | "waiting";

export interface Screen {
  /** STARTING or LIVE from the reply; RESTARTING (the page's own label) while polls get no reply. */
  readonly label: Label;
  readonly camera: CameraState;
  /** The video shows only when the newest poll got a reply that says LIVE. */
  readonly video: boolean;
  /** Restart is offered whenever the tab has a reply, in every capture state. */
  readonly restart: boolean;
  readonly route: string;
  readonly tone: RouteTone;
  readonly person: string;
  readonly obstacles: string;
  readonly seq: string;
  readonly session: string;
  readonly rejects: string;
}

const HIDDEN_TONE: Record<HiddenReason, RouteTone> = {
  person: "alert",
  stale: "alert",
  missing_reply: "alert",
  rejected: "alert",
  recalibrate: "alert",
  gate_closed: "waiting",
  no_path: "waiting",
};

const CAMERA: Record<Label, CameraState> = {
  CONNECTING: "connecting",
  STARTING: "connecting",
  LIVE: "online",
  RESTARTING: "offline",
};

const DASH = "-";

/** The navigation part of the page. It reads the /view poll only: no traffic reading reaches it.
 *  A reply that is not a ViewState (an unknown reason, bad rejects) reads as no reply, never as a throw. */
export function render(poll: ViewPoll, lang: Lang = "en"): Screen {
  if (poll.kind !== "reply" || !isViewState(poll.view)) {
    const label = poll.kind === "waiting" ? "CONNECTING" : "RESTARTING";
    return {
      label,
      camera: CAMERA[label],
      video: false,
      restart: false,
      route: DASH,
      tone: "waiting",
      person: DASH,
      obstacles: DASH,
      seq: DASH,
      session: DASH,
      rejects: DASH,
    };
  }
  const v = poll.view;
  const rejects = Object.entries(v.rejects)
    .filter(([, n]) => n > 0)
    .map(([name, n]) => `${name} ${n}`)
    .join(", ");
  return {
    label: v.capture,
    camera: CAMERA[v.capture],
    video: v.capture === "LIVE",
    restart: true,
    route: v.route_visible ? "shown" : t(lang, `hidden.${v.reason}`),
    tone: v.route_visible ? "shown" : HIDDEN_TONE[v.reason],
    person: v.person,
    obstacles: v.obstacle_count === null ? DASH : String(v.obstacle_count),
    seq: v.seq === null ? DASH : String(v.seq),
    session: v.session_id,
    rejects: rejects || t(lang, "facts.none"),
  };
}

/** topst-mini ui/traffic.js:1-19: a MOCK · recording counts a fixed 10 s cycle from its started_at. */
export const MOCK_PREFIX = "MOCK · ";
export const PHASE_SECONDS = 10;

export function mockSignal(startedAtMs: number, nowMs: number): { signal: "RED" | "GREEN"; seconds: number } {
  const elapsed = Math.floor(Math.max(0, nowMs - startedAtMs) / 1000);
  const phase = elapsed % (2 * PHASE_SECONDS);
  return { signal: phase < PHASE_SECONDS ? "RED" : "GREEN", seconds: PHASE_SECONDS - (phase % PHASE_SECONDS) };
}

export type SignalPoll = { readonly kind: "reply"; readonly signal: SignalView } | { readonly kind: "no_reply" };

export interface Badge {
  readonly colour: SignalColour;
  readonly text: string;
  /** Seconds left in the phase, when the reading or the mock cycle has them. */
  readonly seconds: number | null;
  /** Countdown dots lit out of PHASE_SECONDS: the mock cycle only, 0 otherwise (topst-mini ui/traffic.js litDots). */
  readonly lit: number;
  /** Greyed ("no signal") while the light is offline or unknown to Bun. */
  readonly grey: boolean;
  readonly mock: boolean;
}

/** The light badge beside the video. It never feeds render(). */
export function renderBadge(signal: SignalPoll, recording: RecordingView, nowMs: number, lang: Lang = "en"): Badge {
  if (recording?.name?.startsWith(MOCK_PREFIX)) {
    const m = mockSignal(recording.started_at, nowMs);
    const lit = m.signal === "RED" ? PHASE_SECONDS + 1 - m.seconds : m.seconds;
    return {
      colour: m.signal,
      text: t(lang, "light.mock", `${t(lang, `light.${m.signal}`)} ${t(lang, "light.seconds", m.seconds)}`),
      seconds: m.seconds,
      lit,
      grey: false,
      mock: true,
    };
  }
  if (signal.kind === "no_reply" || signal.signal === null || !signal.signal.online) {
    return { colour: "UNKNOWN", text: t(lang, "light.none"), seconds: null, lit: 0, grey: true, mock: false };
  }
  const s = signal.signal;
  const secs = s.remaining_seconds === null ? "" : ` ${t(lang, "light.seconds", s.remaining_seconds)}`;
  return {
    colour: s.signal,
    text: `${t(lang, `light.${s.signal}`)}${secs}`,
    seconds: s.remaining_seconds,
    lit: 0,
    grey: false,
    mock: false,
  };
}

/** What the last Restart came to: Pi160's answer, or the error that kept one from arriving. */
export type RestartResult = SessionOutcome | { readonly kind: "failed"; readonly error: string };

export function outcomeText(outcome: RestartResult, lang: Lang = "en"): string {
  if (outcome.kind === "ok") return t(lang, "restart.ok", outcome.session.name ?? t(lang, "recording.unnamed"));
  if (outcome.kind === "failed") return t(lang, "restart.failed", outcome.error);
  if (outcome.reason === "BAD_NAME") return nameProblemText(outcome.problem, lang);
  return t(lang, outcome.reason === "RESTARTING" ? "restart.restarting" : "restart.bad_origin");
}

export function nameProblemText(problem: NameProblem, lang: Lang = "en"): string {
  return t(lang, `chat.name.${problem}`, NAME_LIMIT);
}

/** The header's Restart from its name box: blank restarts unnamed; any other text must pass the recorder's rule. */
export function headerRestart(
  raw: string,
): { readonly ok: true; readonly cmd: SessionCommand } | { readonly ok: false; readonly problem: NameProblem } {
  const check = checkName(raw);
  if (check.ok) return { ok: true, cmd: { kind: "restart", name: check.name } };
  return check.problem === "empty" ? { ok: true, cmd: { kind: "restart" } } : check;
}
