// ui/viewer.tsx: the viewer page's look, ported from topst-mini grid-navigation/ui (Astryx, neutral theme, dark).
// It paints what render() and renderBadge() say and holds no navigation state. recorder/bundle.ts builds it.
import { Component, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Avatar, AvatarStatusDot } from "@astryxdesign/core/Avatar";
import { Badge as AstryxBadge, type BadgeVariant } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { ChatComposer, ChatLayout, ChatMessage, ChatMessageBubble, ChatMessageList } from "@astryxdesign/core/Chat";
import { InternationalizationProvider } from "@astryxdesign/core/i18n";
import koKR from "@astryxdesign/core/locales/ko-KR.generated.js";
import { ProgressBar } from "@astryxdesign/core/ProgressBar";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { TextInput } from "@astryxdesign/core/TextInput";
import { Timer } from "@astryxdesign/core/Timer";
import { Theme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral/built";
import type { NameProblem, RecordingView, SessionCommand, SessionOutcome, SignalView } from "../recorder/contracts.ts";
import { NAME_LIMIT } from "../recorder/wire.ts";
import { CHAT_START, chatStep, quickName, type Chat, type ChatError, type ChatEvent } from "./chat.ts";
import { LANG_KEY, parseLang, t, type Lang } from "./i18n.ts";
import {
  headerRestart,
  nameProblemText,
  outcomeText,
  parseView,
  PHASE_SECONDS,
  RECORDING_POLL_MS,
  render,
  renderBadge,
  SIGNAL_POLL_MS,
  VIEW_POLL_MS,
  type Badge,
  type CameraState,
  type Label,
  type RestartResult,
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
  lang: "lang",
} as const;

/** Element ids the opening chat paints. */
export const CHAT_IDS = {
  chat: "chat",
  name: "chat-name",
  quickStart: "quick-start",
  skip: "skip",
  starting: "chat-starting",
} as const;

const CAPTURE_VARIANT: Record<Label, BadgeVariant> = {
  CONNECTING: "neutral",
  STARTING: "neutral",
  LIVE: "success",
  RESTARTING: "warning",
};
const ROUTE_VARIANT: Record<RouteTone, BadgeVariant> = { shown: "green", alert: "warning", waiting: "neutral" };
const CAMERA_DOT = { online: "success", connecting: "neutral", offline: "error" } as const;

function personText(lang: Lang, person: string): string {
  return person === "SEEN" || person === "NONE" || person === "UNKNOWN"
    ? t(lang, `person.${person}`)
    : t(lang, "person.other");
}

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

function CameraStatus({ state, lang }: { state: CameraState; lang: Lang }) {
  const label = t(lang, `camera.${state}`);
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
function TrafficLight({ badge, lang }: { badge: Badge; lang: Lang }) {
  const tone = badge.grey ? "grey" : badge.colour.toLowerCase();
  const note = t(lang, badge.mock ? "light.mockNote" : badge.grey ? "light.noReading" : "light.latest");
  return (
    <div
      id={IDS.light}
      className={`mockLight ${tone}`}
      data-colour={badge.colour}
      role="group"
      aria-label={t(lang, "light.title")}
    >
      <div className="lights" aria-hidden="true">
        <i />
        <i />
      </div>
      <div className="mockTitle">
        <b>{t(lang, "light.title")}</b>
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

function routeText(screen: Screen, lang: Lang): string {
  if (screen.tone === "shown") return t(lang, "route.shown");
  return screen.route === "-" ? t(lang, "route.unknown") : t(lang, "route.hidden", screen.route);
}

/** The colours Pi160 draws into the frame (src/topst_nav/core/plan.py), named. */
function Legend({ screen, lang }: { screen: Screen; lang: Lang }) {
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
      <AstryxBadge variant="green" label={t(lang, "legend.start")} icon={square} />
      <AstryxBadge variant="cyan" label={t(lang, "legend.goal")} icon={square} />
      <AstryxBadge
        id={IDS.obstacles}
        variant="pink"
        label={
          screen.obstacles === "-" ? t(lang, "legend.obstacles") : t(lang, "legend.obstacleCount", screen.obstacles)
        }
        icon={square}
      />
      <AstryxBadge
        id={IDS.person}
        variant={screen.person === "SEEN" ? "red" : "neutral"}
        label={personText(lang, screen.person)}
        icon={square}
      />
      <AstryxBadge
        id={IDS.route}
        className="routeBadge"
        variant={ROUTE_VARIANT[screen.tone]}
        label={routeText(screen, lang)}
        icon={line}
      />
    </figcaption>
  );
}

/** The video box. The browser draws nothing over the frame: Pi160 drew the route into it. */
export function Stage({
  screen,
  relayUrl,
  broadcast,
  lang = "en",
}: {
  screen: Screen;
  relayUrl: string;
  broadcast: string;
  lang?: Lang;
}) {
  return (
    <div id={IDS.stage} className="image" aria-label={t(lang, "stage.label")}>
      {/* Always mounted so <moq-watch> follows the broadcast through a Restart; hidden outside LIVE. */}
      <div id={IDS.video} className="video" hidden={!screen.video}>
        <moq-watch url={relayUrl} name={broadcast}>
          <canvas />
        </moq-watch>
      </div>
      {!screen.video && (
        <div id={IDS.noVideo} className="empty">
          {t(lang, "stage.none")}
          <small>
            {screen.label === "RESTARTING" ? t(lang, "stage.restarting") : t(lang, `capture.${screen.label}`)}
          </small>
        </div>
      )}
    </div>
  );
}

function RestartForm({
  pending,
  onRestart,
  lang,
}: {
  pending: boolean;
  onRestart: (cmd: SessionCommand) => void;
  lang: Lang;
}) {
  const [name, setName] = useState("");
  const [problem, setProblem] = useState<NameProblem | null>(null);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const restart = headerRestart(name);
    setProblem(restart.ok ? null : restart.problem);
    if (restart.ok) onRestart(restart.cmd);
  };
  return (
    <form id={IDS.restartForm} className="restart" onSubmit={submit}>
      <TextInput
        id={IDS.name}
        label={t(lang, "restart.name")}
        isLabelHidden
        placeholder={t(lang, "restart.placeholder")}
        autoComplete="off"
        value={name}
        status={problem === null ? undefined : { type: "error", message: nameProblemText(problem, lang) }}
        // Astryx TextInput has no maxLength, so the box stops at the limit here, as the chat's does.
        onChange={(value) => {
          setName(value.slice(0, NAME_LIMIT));
          setProblem(null);
        }}
        width={220}
      />
      <Button
        id={IDS.restart}
        type="submit"
        variant="secondary"
        label={t(lang, "restart.button")}
        isDisabled={pending}
      />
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
  readonly onRestart: (cmd: SessionCommand) => void;
  /** The words the page shows in; English when left out. It changes text only. */
  readonly lang?: Lang;
  readonly onLang?: (lang: Lang) => void;
  /** The opening chat; the normal page shows once it is done, or when left out. */
  readonly chat?: ChatProps;
}

export interface ChatProps {
  readonly chat: Chat;
  /** A typed name. */
  readonly onSubmit: (text: string) => void;
  /** A random name from topst-mini's word lists. */
  readonly onQuick: () => void;
  readonly onSkip: () => void;
}

function chatErrorText(lang: Lang, error: ChatError): string {
  return error.kind === "restart" ? outcomeText(error.result, lang) : nameProblemText(error.problem, lang);
}

const playIcon = (
  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M4 2.5v11L13 8Z" fill="currentColor" />
  </svg>
);

/** topst-mini's setup chat: greeting, a name or a quick name, then "Starting stream" until the new session is LIVE. */
export function SessionChat({ chat, onSubmit, onQuick, onSkip, lang }: ChatProps & { lang: Lang }) {
  const [name, setName] = useState("");
  const naming = chat.phase === "naming";
  const sent = chat.phase === "sending" || chat.phase === "starting" ? chat.name : null;
  const composer = naming && (
    <ChatComposer
      value={name}
      onSubmit={onSubmit}
      input={
        <input
          id={CHAT_IDS.name}
          className="sessionName"
          autoFocus
          type="text"
          aria-label={t(lang, "chat.nameLabel")}
          placeholder={t(lang, "chat.placeholder")}
          value={name}
          maxLength={NAME_LIMIT}
          onChange={(e) => setName(e.target.value.slice(0, NAME_LIMIT))}
          onKeyDown={(e) => {
            // Enter that ends a Korean IME composition is not a send.
            if (e.key !== "Enter" || e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
            e.preventDefault();
            onSubmit(e.currentTarget.value);
          }}
        />
      }
    />
  );
  return (
    <ChatLayout id={CHAT_IDS.chat} className="setupChat" composer={composer}>
      <ChatMessageList align="top" aria-label={t(lang, "chat.list")}>
        <ChatMessage sender="assistant">
          <ChatMessageBubble group="first">{t(lang, "chat.welcome")}</ChatMessageBubble>
          <ChatMessageBubble group="last">{t(lang, "chat.prompt")}</ChatMessageBubble>
          {naming && (
            <>
              <div className="quickStart">
                <Button
                  id={CHAT_IDS.quickStart}
                  variant="primary"
                  icon={playIcon}
                  label={t(lang, "chat.quick")}
                  aria-describedby="quickStartHint"
                  onClick={onQuick}
                />
                <small id="quickStartHint">{t(lang, "chat.quickHint")}</small>
              </div>
              <small>{t(lang, "chat.note")}</small>
            </>
          )}
        </ChatMessage>
        {naming && chat.error && (
          <ChatMessage sender="assistant">
            <p role="alert">{chatErrorText(lang, chat.error)}</p>
          </ChatMessage>
        )}
        {sent !== null && (
          <ChatMessage sender="user">
            <ChatMessageBubble>
              <span className="draft">{sent}</span>
            </ChatMessageBubble>
          </ChatMessage>
        )}
        {sent !== null && (
          <ChatMessage sender="assistant">
            <ChatMessageBubble width="min(100%, 420px)">
              <ProgressBar id={CHAT_IDS.starting} label={t(lang, "chat.starting")} isIndeterminate />
            </ChatMessageBubble>
          </ChatMessage>
        )}
        {chat.phase !== "sending" && (
          <ChatMessage sender="assistant">
            <div className="quickStart">
              <Button id={CHAT_IDS.skip} variant="secondary" label={t(lang, "chat.skip")} onClick={onSkip} />
              <small>{t(lang, "chat.skipHint")}</small>
            </div>
          </ChatMessage>
        )}
      </ChatMessageList>
    </ChatLayout>
  );
}

/** The KOR/ENG switch, as in topst-mini's header. */
function LanguageToggle({ lang, onLang }: { lang: Lang; onLang: (lang: Lang) => void }) {
  return (
    <SegmentedControl id={IDS.lang} label={t(lang, "lang.label")} value={lang} onChange={(v) => onLang(parseLang(v))}>
      <SegmentedControlItem
        value="en"
        label="English"
        icon={
          <span className="languageFlag" aria-hidden="true">
            🇺🇸
          </span>
        }
      />
      <SegmentedControlItem
        value="ko"
        label="한국어"
        icon={
          <span className="languageFlag" aria-hidden="true">
            🇰🇷
          </span>
        }
      />
    </SegmentedControl>
  );
}

/** The whole page from its props: no fetch, no timers but the Astryx Timer's own text. */
export function Page({
  screen,
  badge,
  recording,
  relayUrl,
  broadcast,
  outcome,
  pending,
  onRestart,
  lang = "en",
  onLang = () => {},
  chat,
}: PageProps) {
  const setup = chat !== undefined && chat.chat.phase !== "done";
  if (setup) {
    return (
      <main className="setupPage">
        <header>
          <div className="brand">
            <Logo />
            <h1>Pathfinder</h1>
          </div>
          <div className="actions">
            <LanguageToggle lang={lang} onLang={onLang} />
          </div>
        </header>
        <SessionChat {...chat} lang={lang} />
      </main>
    );
  }
  return (
    <main>
      <header>
        <div className="brand">
          <Logo />
          <h1>Pathfinder</h1>
        </div>
        <div className="sessionSummary">
          <span id={IDS.recording} title={recording?.name ?? undefined}>
            {recording
              ? t(lang, "recording.named", recording.name ?? t(lang, "recording.unnamed"))
              : t(lang, "recording.none")}
          </span>
          {recording && (
            <Timer
              key={recording.started_at}
              startTime={recording.started_at}
              format="clock"
              aria-label={t(lang, "recording.time")}
              color="primary"
              weight="semibold"
              size="sm"
            />
          )}
        </div>
        <div className="actions">
          <LanguageToggle lang={lang} onLang={onLang} />
          {screen.restart && <RestartForm pending={pending} onRestart={onRestart} lang={lang} />}
        </div>
      </header>
      <section className="preview">
        <figure>
          <div className="bar camBar">
            <CameraStatus state={screen.camera} lang={lang} />
            <AstryxBadge
              id={IDS.capture}
              data-state={screen.label}
              variant={CAPTURE_VARIANT[screen.label]}
              label={t(lang, `capture.${screen.label}`)}
            />
          </div>
          <Stage screen={screen} relayUrl={relayUrl} broadcast={broadcast} lang={lang} />
          <TrafficLight badge={badge} lang={lang} />
          <Legend screen={screen} lang={lang} />
          <dl className="facts">
            <div>
              <dt>{t(lang, "facts.frame")}</dt>
              <dd id={IDS.seq}>{screen.seq}</dd>
            </div>
            <div>
              <dt>{t(lang, "facts.session")}</dt>
              <dd id={IDS.session} className="mono">
                {screen.session}
              </dd>
            </div>
            <div>
              <dt>{t(lang, "facts.rejects")}</dt>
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

interface BoundaryProps {
  /** A new key (each /view poll) clears a failure, so the next poll draws the page again. */
  readonly resetKey: unknown;
  readonly fallback: ReactNode;
  readonly children: ReactNode;
}
interface BoundaryState {
  readonly failed: boolean;
  readonly key: unknown;
}

/** Keeps a render error inside the page: App and its polls stay mounted while the fallback shows. */
export class PageBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { failed: false, key: this.props.resetKey };

  static getDerivedStateFromProps(props: BoundaryProps, state: BoundaryState): BoundaryState | null {
    return props.resetKey === state.key ? null : { failed: false, key: props.resetKey };
  }

  static getDerivedStateFromError(): Pick<BoundaryState, "failed"> {
    return { failed: true };
  }

  componentDidCatch(error: Error) {
    console.error("viewer: the page could not draw this poll", error);
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

/** Calls draw while rendering, so whatever it throws lands in the PageBoundary above it. */
function Draw({ draw }: { draw: () => ReactNode }) {
  return draw();
}

/** An integer in [0, n) from the browser's crypto source, as topst-mini used Python's secrets. */
function randomBelow(n: number): number {
  return crypto.getRandomValues(new Uint32Array(1))[0]! % n;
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
  const [result, setResult] = useState<RestartResult | null>(null);
  const [pending, setPending] = useState(false);
  // Shown first on every page load, as topst-mini did; Skip or a LIVE new session ends it.
  const [chat, setChat] = useState<Chat>(CHAT_START);
  const chatNow = useRef(chat);
  // /view requests sent so far. The chat finishes only on a reply to one sent after the Restart was answered.
  const viewRequests = useRef(0);
  // Remembered in this tab's localStorage, never in a cookie, so no request carries it.
  const [lang, setLang] = useState<Lang>(() => parseLang(localStorage.getItem(LANG_KEY)));

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = t(lang, "page.title");
    localStorage.setItem(LANG_KEY, lang);
  }, [lang]);

  useEffect(() => {
    const stops = [
      every(VIEW_POLL_MS, async () => {
        const request = ++viewRequests.current;
        let poll: ViewPoll;
        try {
          poll = parseView(await getJson("/view", 2000));
        } catch {
          poll = { kind: "no_reply" };
        }
        setViewPoll(poll);
        step({ kind: "view", poll, request });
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

  /** The one Restart request, from the header form and from the chat alike. */
  async function restart(cmd: SessionCommand): Promise<RestartResult> {
    setPending(true);
    let outcome: RestartResult;
    try {
      const res = await fetch("/command", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(cmd),
      });
      const body = (await res.json()) as SessionOutcome | { error: string };
      outcome = "kind" in body ? body : { kind: "failed", error: body.error };
    } catch (e) {
      outcome = { kind: "failed", error: (e as Error).message };
    } finally {
      setPending(false);
    }
    setResult(outcome);
    return outcome;
  }

  function step(event: ChatEvent) {
    const next = chatStep(chatNow.current, event);
    chatNow.current = next.chat;
    setChat(next.chat);
    if (next.send) {
      void restart(next.send).then((result) => step({ kind: "restarted", result, requested: viewRequests.current }));
    }
  }

  const session = viewPoll.kind === "reply" ? viewPoll.view.session_id : null;

  return (
    <InternationalizationProvider locale={lang === "ko" ? "ko-KR" : "en"} messages={{ "ko-KR": koKR }}>
      <PageBoundary
        resetKey={viewPoll}
        fallback={
          <main>
            <p className="notice" role="alert">
              {t(lang, "page.error")}
            </p>
          </main>
        }
      >
        <Draw
          draw={() => (
            <Page
              screen={render(viewPoll, lang)}
              // The view and signal polls re-render at least every 500 ms, so the mock light keeps counting.
              badge={renderBadge(signalPoll, recording, Date.now(), lang)}
              recording={recording}
              relayUrl={relayUrl}
              broadcast={broadcast}
              outcome={result ? outcomeText(result, lang) : ""}
              pending={pending}
              onRestart={(cmd) => void restart(cmd)}
              lang={lang}
              onLang={setLang}
              chat={{
                chat,
                onSubmit: (text) => step({ kind: "submit", text, session }),
                onQuick: () => step({ kind: "submit", text: quickName(lang, randomBelow), session }),
                onSkip: () => step({ kind: "skip" }),
              }}
            />
          )}
        />
      </PageBoundary>
    </InternationalizationProvider>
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
