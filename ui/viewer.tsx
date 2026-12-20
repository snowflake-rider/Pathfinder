// ui/viewer.tsx: the viewer page's look, ported from topst-mini grid-navigation/ui (Astryx, neutral theme, dark).
// It paints what render() and renderBadge() say and holds no navigation state. recorder/bundle.ts builds it.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Avatar, AvatarStatusDot } from "@astryxdesign/core/Avatar";
import { Badge as AstryxBadge, type BadgeVariant } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { TextInput } from "@astryxdesign/core/TextInput";
import { Timer } from "@astryxdesign/core/Timer";
import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import type { RecordingView, SessionOutcome, SignalView, ViewState } from "../recorder/contracts.ts";
import {
  outcomeText,
  PHASE_SECONDS,
  RECORDING_POLL_MS,
  render,
  renderBadge,
  SIGNAL_POLL_MS,
  VIEW_POLL_MS,
  type Badge,
  type CameraState,
  type Label,
  type RouteTone,
  type Screen,
  type SignalPoll,
  type ViewPoll,
} from "./app.ts";

declare module "react" {
  namespace JSX {
    interface IntrinsicElements {
      "moq-watch": { url: string; name: string; children?: ReactNode };
    }
  }
}

/** Element ids the page paints; tests/ui checks each one. */
export const IDS = {
  capture: "capture",
  stage: "stage",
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

const CAPTURE_VARIANT: Record<Label, BadgeVariant> = {
  CONNECTING: "neutral",
  STARTING: "neutral",
  LIVE: "success",
  RESTARTING: "warning",
};
const ROUTE_VARIANT: Record<RouteTone, BadgeVariant> = { shown: "green", alert: "warning", waiting: "neutral" };
const CAMERA_TEXT: Record<CameraState, string> = { online: "Online", connecting: "Connecting", offline: "Offline" };
const CAMERA_DOT = { online: "success", connecting: "neutral", offline: "error" } as const;
const PERSON_TEXT: Record<string, string> = { SEEN: "Person in view", NONE: "No person", UNKNOWN: "Person unknown" };

function Logo() {
  return (
    <svg viewBox="0 0 40 40" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
      <path d="M7 30V18L19 6H31M17 20H31V34H17Z" strokeLinejoin="round" />
      <circle cx="7" cy="32" r="4" fill="#80ecae" stroke="#80ecae" />
      <circle cx="32" cy="6" r="4" fill="currentColor" />
    </svg>
  );
}

const cameraIcon =
  "data:image/svg+xml," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36"><rect width="36" height="36" fill="#364250"/><g stroke="#d6eaff" fill="none" stroke-width="1.8" stroke-linejoin="round"><rect x="7.5" y="11" width="14" height="14" rx="3"/><path d="M21.5 15l6.5-3v12l-6.5-3Z"/></g></svg>',
  );

function CameraStatus({ state }: { state: CameraState }) {
  const label = CAMERA_TEXT[state];
  return (
    <div className="feed">
      <div aria-hidden="true">
        <Avatar
          size={32}
          shape="rounded"
          name="BEV-CAM"
          src={cameraIcon}
          tooltip={false}
          status={<AvatarStatusDot variant={CAMERA_DOT[state]} label={label} />}
        />
      </div>
      <div className="feedLabel">
        <b>
          BEV-CAM <span>· PI160</span>
        </b>
        <span>{label}</span>
      </div>
    </div>
  );
}

/** The light badge: display only, below the video and never over it. */
function TrafficLight({ badge }: { badge: Badge }) {
  const tone = badge.grey ? "grey" : badge.colour.toLowerCase();
  const note = badge.mock ? "Mock, 10 s per phase" : badge.grey ? "No reading" : "Latest reading";
  return (
    <div
      id={IDS.light}
      className={`mockLight ${tone}`}
      data-colour={badge.colour}
      role="group"
      aria-label="Traffic light"
    >
      <div className="lights" aria-hidden="true">
        <i />
        <i />
      </div>
      <div className="mockTitle">
        <b>Traffic light</b>
        <small>{note}</small>
      </div>
      {badge.mock && (
        <div className="countdown" aria-hidden="true">
          {Array.from({ length: PHASE_SECONDS }, (_, i) => (
            <i key={i} className={i < badge.lit ? "lit" : ""} />
          ))}
        </div>
      )}
      <strong id={IDS.lightText} aria-live="polite">
        {badge.text}
      </strong>
    </div>
  );
}

const square = (
  <svg width="12" height="12" aria-hidden="true">
    <rect x="1.5" y="1.5" width="9" height="9" rx="1" stroke="currentColor" strokeWidth="1.5" fill="none" />
  </svg>
);

function routeText(screen: Screen): string {
  if (screen.tone === "shown") return "Route shown";
  return screen.route === "-" ? "Route unknown" : `Route ${screen.route}`;
}

/** The colours Pi160 draws into the frame (src/topst_nav/core/plan.py), named. */
function Legend({ screen }: { screen: Screen }) {
  const line = (
    <svg width="14" height="12" aria-hidden="true">
      <path
        d="M1 6H13"
        stroke="currentColor"
        strokeWidth="3"
        strokeDasharray={screen.tone === "shown" ? undefined : "5 2"}
      />
    </svg>
  );
  return (
    <figcaption>
      <AstryxBadge variant="green" label="Start" icon={square} />
      <AstryxBadge variant="cyan" label="Goal" icon={square} />
      <AstryxBadge
        id={IDS.obstacles}
        variant="pink"
        label={screen.obstacles === "-" ? "Obstacles" : `Obstacles · ${screen.obstacles}`}
        icon={square}
      />
      <AstryxBadge
        id={IDS.person}
        variant={screen.person === "SEEN" ? "red" : "neutral"}
        label={PERSON_TEXT[screen.person] ?? "Person"}
        icon={square}
      />
      <AstryxBadge
        id={IDS.route}
        className="routeBadge"
        variant={ROUTE_VARIANT[screen.tone]}
        label={routeText(screen)}
        icon={line}
      />
    </figcaption>
  );
}

/** The video box. The browser draws nothing over the frame: Pi160 drew the route into it. */
export function Stage({ screen, relayUrl, broadcast }: { screen: Screen; relayUrl: string; broadcast: string }) {
  return (
    <div id={IDS.stage} className="image" aria-label="BEV-CAM overhead view">
      {/* Always mounted so <moq-watch> follows the broadcast through a Restart; hidden outside LIVE. */}
      <div id={IDS.video} className="video" hidden={!screen.video}>
        <moq-watch url={relayUrl} name={broadcast}>
          <canvas />
        </moq-watch>
      </div>
      {!screen.video && (
        <div id={IDS.noVideo} className="empty">
          No video
          <small>{screen.label === "RESTARTING" ? "Pi160 is restarting" : screen.label}</small>
        </div>
      )}
    </div>
  );
}

function RestartForm({ pending, onRestart }: { pending: boolean; onRestart: (name: string) => void }) {
  const [name, setName] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onRestart(name.trim());
  };
  return (
    <form id={IDS.restartForm} className="restart" onSubmit={submit}>
      <TextInput
        id={IDS.name}
        label="Recording name"
        isLabelHidden
        placeholder="Recording name (optional)"
        autoComplete="off"
        value={name}
        onChange={setName}
        width={220}
      />
      <Button id={IDS.restart} type="submit" variant="secondary" label="Restart" isDisabled={pending} />
    </form>
  );
}

export interface PageProps {
  readonly screen: Screen;
  readonly badge: Badge;
  readonly recording: RecordingView;
  readonly relayUrl: string;
  readonly broadcast: string;
  /** The last Restart's outcome as text, or "" before the first one. */
  readonly outcome: string;
  /** A Restart request is open. */
  readonly pending: boolean;
  readonly onRestart: (name: string) => void;
}

/** The whole page from its props: no fetch, no timers but the Astryx Timer's own text. */
export function Page({ screen, badge, recording, relayUrl, broadcast, outcome, pending, onRestart }: PageProps) {
  return (
    <main>
      <header>
        <div className="brand">
          <Logo />
          <h1>Pathfinder</h1>
        </div>
        <div className="sessionSummary">
          <span id={IDS.recording} title={recording?.name ?? undefined}>
            {recording ? `recording: ${recording.name ?? "unnamed"}` : "no recording"}
          </span>
          {recording && (
            <Timer
              key={recording.started_at}
              startTime={recording.started_at}
              format="clock"
              aria-label="Recording time"
              color="primary"
              weight="semibold"
              size="sm"
            />
          )}
        </div>
        <div className="actions">{screen.restart && <RestartForm pending={pending} onRestart={onRestart} />}</div>
      </header>
      <section className="preview">
        <figure>
          <div className="bar camBar">
            <CameraStatus state={screen.camera} />
            <AstryxBadge
              id={IDS.capture}
              data-state={screen.label}
              variant={CAPTURE_VARIANT[screen.label]}
              label={screen.label}
            />
          </div>
          <Stage screen={screen} relayUrl={relayUrl} broadcast={broadcast} />
          <TrafficLight badge={badge} />
          <Legend screen={screen} />
          <dl className="facts">
            <div>
              <dt>Frame</dt>
              <dd id={IDS.seq}>{screen.seq}</dd>
            </div>
            <div>
              <dt>Session</dt>
              <dd id={IDS.session} className="mono">
                {screen.session}
              </dd>
            </div>
            <div>
              <dt>Rejects</dt>
              <dd id={IDS.rejects}>{screen.rejects}</dd>
            </div>
          </dl>
        </figure>
        <p id={IDS.outcome} className="notice" role="status">
          {outcome}
        </p>
      </section>
    </main>
  );
}

async function getJson(path: string, timeoutMs: number): Promise<unknown> {
  const res = await fetch(path, { cache: "no-store", signal: AbortSignal.timeout(timeoutMs) });
  if (res.status !== 200) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}

/** Runs a poll with one request open at a time, starting every periodMs at most. Returns a stop function. */
function every(periodMs: number, poll: () => Promise<void>): () => void {
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const tick = async () => {
    const started = Date.now();
    await poll();
    if (!stopped) timer = setTimeout(tick, Math.max(0, periodMs - (Date.now() - started)));
  };
  void tick();
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}

function App({ relayUrl, broadcast }: { relayUrl: string; broadcast: string }) {
  const [viewPoll, setViewPoll] = useState<ViewPoll>({ kind: "waiting" });
  const [signalPoll, setSignalPoll] = useState<SignalPoll>({ kind: "no_reply" });
  const [recording, setRecording] = useState<RecordingView>(null);
  const [outcome, setOutcome] = useState("");
  const [pending, setPending] = useState(false);

  useEffect(() => {
    const stops = [
      every(VIEW_POLL_MS, async () => {
        try {
          setViewPoll({ kind: "reply", view: (await getJson("/view", 2000)) as ViewState });
        } catch {
          setViewPoll({ kind: "no_reply" });
        }
      }),
      every(SIGNAL_POLL_MS, async () => {
        try {
          setSignalPoll({ kind: "reply", signal: (await getJson("/signal", 2000)) as SignalView });
        } catch {
          setSignalPoll({ kind: "no_reply" });
        }
      }),
      every(RECORDING_POLL_MS, async () => {
        try {
          setRecording((await getJson("/recording", 2000)) as RecordingView);
        } catch {
          // keep the last known recording; the badge still counts from it
        }
      }),
    ];
    return () => stops.forEach((stop) => stop());
  }, []);

  async function restart(name: string) {
    setPending(true);
    try {
      const res = await fetch("/command", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(name ? { kind: "restart", name } : { kind: "restart" }),
      });
      const body = (await res.json()) as SessionOutcome | { error: string };
      setOutcome("kind" in body ? outcomeText(body) : `Restart failed: ${body.error}`);
    } catch (e) {
      setOutcome(`Restart failed: ${(e as Error).message}`);
    } finally {
      setPending(false);
    }
  }

  return (
    <Page
      screen={render(viewPoll)}
      // The view and signal polls re-render at least every 500 ms, so the mock light keeps counting.
      badge={renderBadge(signalPoll, recording, Date.now())}
      recording={recording}
      relayUrl={relayUrl}
      broadcast={broadcast}
      outcome={outcome}
      pending={pending}
      onRestart={(name) => void restart(name)}
    />
  );
}

/** Mounts the page into #root; index.html carries the relay URL and broadcast the page host filled in. */
export function boot(doc: Document) {
  const root = doc.getElementById("root")!;
  createRoot(root).render(
    <Theme theme={neutralTheme} mode="dark">
      <App relayUrl={root.dataset.relayUrl ?? ""} broadcast={root.dataset.broadcast ?? ""} />
    </Theme>,
  );
}

if (typeof document !== "undefined" && document.getElementById("root")) boot(document);
