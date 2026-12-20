// ui/app.ts: the viewer page (design doc › Viewer › Page). All decision logic is render(); the rest paints.
// Type imports only: Bun transpiles this file for the browser and erases them.
import type {
  HiddenReason,
  RecordingView,
  SessionOutcome,
  SignalColour,
  SignalView,
  ViewState,
} from "../recorder/contracts.ts";

export const VIEW_POLL_MS = 250;
export const SIGNAL_POLL_MS = 500;
export const RECORDING_POLL_MS = 1000;

/** The newest /view poll, as the tab knows it. A reloaded tab starts at "waiting". */
export type ViewPoll =
  | { readonly kind: "waiting" }
  | { readonly kind: "reply"; readonly view: ViewState }
  | { readonly kind: "no_reply" };

export interface Screen {
  /** STARTING or LIVE from the reply; RESTARTING (the page's own label) while polls get no reply. */
  readonly label: "CONNECTING" | "STARTING" | "LIVE" | "RESTARTING";
  /** The video shows only when the newest poll got a reply that says LIVE. */
  readonly video: boolean;
  /** Restart is offered whenever the tab has a reply, in every capture state. */
  readonly restart: boolean;
  readonly route: string;
  readonly person: string;
  readonly obstacles: string;
  readonly seq: string;
  readonly session: string;
  readonly rejects: string;
}

const HIDDEN_TEXT: Record<HiddenReason, string> = {
  person: "hidden: person in view",
  stale: "hidden: stale input",
  missing_reply: "hidden: a board did not reply",
  rejected: "hidden: a board reply was rejected",
  gate_closed: "hidden: waiting for three clean pairs",
  no_path: "hidden: no path",
  recalibrate: "hidden: no floor reference, run topst calibrate",
};

const DASH = "-";

/** The navigation part of the page. It reads the /view poll only: no traffic reading reaches it. */
export function render(poll: ViewPoll): Screen {
  if (poll.kind !== "reply") {
    return {
      label: poll.kind === "waiting" ? "CONNECTING" : "RESTARTING",
      video: false,
      restart: false,
      route: DASH,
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
    video: v.capture === "LIVE",
    restart: true,
    route: v.route_visible ? "shown" : HIDDEN_TEXT[v.reason],
    person: v.person,
    obstacles: v.obstacle_count === null ? DASH : String(v.obstacle_count),
    seq: v.seq === null ? DASH : String(v.seq),
    session: v.session_id,
    rejects: rejects || "none",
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
  /** Greyed ("no signal") while the light is offline or unknown to Bun. */
  readonly grey: boolean;
  readonly mock: boolean;
}

/** The light badge beside the video. It never feeds render(). */
export function renderBadge(signal: SignalPoll, recording: RecordingView, nowMs: number): Badge {
  if (recording?.name?.startsWith(MOCK_PREFIX)) {
    const m = mockSignal(recording.started_at, nowMs);
    return { colour: m.signal, text: `mock ${m.signal} ${m.seconds} s`, grey: false, mock: true };
  }
  if (signal.kind === "no_reply" || signal.signal === null || !signal.signal.online) {
    return { colour: "UNKNOWN", text: "no signal", grey: true, mock: false };
  }
  const s = signal.signal;
  const secs = s.remaining_seconds === null ? "" : ` ${s.remaining_seconds} s`;
  return { colour: s.signal, text: `${s.signal}${secs}`, grey: false, mock: false };
}

export function outcomeText(outcome: SessionOutcome): string {
  if (outcome.kind === "ok") {
    const name = outcome.session.name ?? "unnamed";
    return `Restarted; recording "${name}" opened`;
  }
  return outcome.reason === "RESTARTING"
    ? "Pi160 is restarting and did not answer; nothing changed"
    : "Refused: this page is not the viewer's origin";
}

/** Element ids this page paints; tests/ui checks that index.html has each one. */
export const IDS = {
  capture: "capture",
  video: "video",
  noVideo: "no-video",
  route: "route",
  person: "person",
  obstacles: "obstacles",
  seq: "seq",
  session: "session",
  rejects: "rejects",
  restartForm: "restart-form",
  name: "name",
  restart: "restart",
  outcome: "outcome",
  light: "light",
  lightText: "light-text",
  recording: "recording",
} as const;

async function getJson(path: string, timeoutMs: number): Promise<unknown> {
  const res = await fetch(path, { cache: "no-store", signal: AbortSignal.timeout(timeoutMs) });
  if (res.status !== 200) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}

/** Runs a poll with one request open at a time, starting every periodMs at most. */
function every(periodMs: number, poll: () => Promise<void>) {
  const tick = async () => {
    const started = Date.now();
    await poll();
    setTimeout(tick, Math.max(0, periodMs - (Date.now() - started)));
  };
  void tick();
}

function boot(doc: Document) {
  const el = <T extends HTMLElement = HTMLElement>(id: string) => doc.getElementById(id) as T;
  let viewPoll: ViewPoll = { kind: "waiting" };
  let signalPoll: SignalPoll = { kind: "no_reply" };
  let recording: RecordingView = null;

  const paint = () => {
    const s = render(viewPoll);
    el(IDS.capture).textContent = s.label;
    el(IDS.capture).dataset.state = s.label;
    el(IDS.video).hidden = !s.video;
    el(IDS.noVideo).hidden = s.video;
    el(IDS.restartForm).hidden = !s.restart;
    el(IDS.route).textContent = s.route;
    el(IDS.person).textContent = s.person;
    el(IDS.obstacles).textContent = s.obstacles;
    el(IDS.seq).textContent = s.seq;
    el(IDS.session).textContent = s.session;
    el(IDS.rejects).textContent = s.rejects;

    const b = renderBadge(signalPoll, recording, Date.now());
    el(IDS.light).dataset.colour = b.colour;
    el(IDS.light).classList.toggle("grey", b.grey);
    el(IDS.lightText).textContent = b.text;
    el(IDS.recording).textContent = recording ? `recording: ${recording.name ?? "unnamed"}` : "no recording";
  };

  every(VIEW_POLL_MS, async () => {
    try {
      viewPoll = { kind: "reply", view: (await getJson("/view", 2000)) as ViewState };
    } catch {
      viewPoll = { kind: "no_reply" };
    }
    paint();
  });
  every(SIGNAL_POLL_MS, async () => {
    try {
      signalPoll = { kind: "reply", signal: (await getJson("/signal", 2000)) as SignalView };
    } catch {
      signalPoll = { kind: "no_reply" };
    }
    paint();
  });
  every(RECORDING_POLL_MS, async () => {
    try {
      recording = (await getJson("/recording", 2000)) as RecordingView;
    } catch {
      // keep the last known recording; the badge still counts from it
    }
    paint();
  });

  el<HTMLFormElement>(IDS.restartForm).addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = el<HTMLButtonElement>(IDS.restart);
    const name = el<HTMLInputElement>(IDS.name).value.trim();
    button.disabled = true;
    try {
      const res = await fetch("/command", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(name ? { kind: "restart", name } : { kind: "restart" }),
      });
      const body = (await res.json()) as SessionOutcome | { error: string };
      el(IDS.outcome).textContent = "kind" in body ? outcomeText(body) : `Restart failed: ${body.error}`;
    } catch (e) {
      el(IDS.outcome).textContent = `Restart failed: ${(e as Error).message}`;
    } finally {
      button.disabled = false;
    }
  });
  paint();
}

if (typeof document !== "undefined") boot(document);
