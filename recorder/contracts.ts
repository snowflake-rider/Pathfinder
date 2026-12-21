// recorder/contracts.ts: shared TypeScript contracts (BUILD_PLAN.md P0). Types only.
// Spec: design doc › Viewer › Routes, Server › Recorder › Session API and Consumer.

// ---- Pi160 GET /view: ViewState.to_json() ----

export type Capture = "STARTING" | "LIVE";
export type RouteStatus = "UNKNOWN" | "HIDDEN" | "NO_PATH" | "READY";
export type PersonState = "UNKNOWN" | "NONE" | "SEEN";
export type HiddenReason =
  "person" | "stale" | "missing_reply" | "rejected" | "gate_closed" | "no_path" | "recalibrate";

/** One route point in grid cells: START [0, 0] first, GOAL [8, 10] last. A record, never a motion command. */
export type RoutePoint = readonly [x: number, y: number];

interface ViewStateFields {
  /** The SessionId: 32 lowercase hex digits. Every reply carries it, STARTING included. */
  readonly session_id: string;
  readonly capture: Capture;
  /** seq of the newest drawn frame; null before the first draw. */
  readonly seq: number | null;
  readonly route_status: RouteStatus;
  readonly person: PersonState;
  readonly obstacle_count: number | null;
  /** Empty unless the newest drawn frame was drawn with its route. The page ignores them. */
  readonly route_points: readonly RoutePoint[];
  /** Reject counters by RejectReason name (TRUNCATED, CRC_MISMATCH, ...), as core/replies.py names them. */
  readonly rejects: Readonly<Record<string, number>>;
  readonly path: readonly [];
  readonly motion_clearance: null;
}

/** reason is null exactly when the route shows. */
export type ViewState = ViewStateFields &
  (
    | { readonly route_visible: true; readonly reason: null }
    | { readonly route_visible: false; readonly reason: HiddenReason }
  );

// ---- Commands ----

/** POST /command body that Bun sends to Pi160. It carries only its kind; the name never leaves the Server. */
export type Command = { readonly kind: "restart" };

/** Pi160's reply to POST /command: 200 ok, or 400 for any other body (io/http, never step()). */
export type CommandReply = { readonly result: "ok" } | { readonly result: "rejected"; readonly reason: "BAD_COMMAND" };

/** POST /command body from the viewer page to Bun. name becomes experiment.sessions.name. */
export type SessionCommand = { readonly kind: "restart"; readonly name?: string };

/** Why recorder/wire.ts checkName refused a recording name. */
export type NameProblem = "control" | "empty" | "too_long";

// ---- Recordings (experiment.sessions) ----

/** One recording, as Bun reports it. Times are epoch ms on the Server clock. */
export interface Session {
  /** experiment.sessions.id, a uuid. */
  readonly id: string;
  readonly name: string | null;
  readonly started_at: number;
}

/** Bun's reply to the viewer's POST /command. Decided at once; a rejected command changes nothing. */
export type SessionOutcome =
  | { readonly kind: "ok"; readonly session: Session }
  | { readonly kind: "rejected"; readonly reason: "RESTARTING" | "BAD_ORIGIN" }
  /** 400 from http.ts before Pi160 is asked anything. */
  | { readonly kind: "rejected"; readonly reason: "BAD_NAME"; readonly problem: NameProblem };

/** GET /recording: the open recording, or null before the first one opens. started_at is epoch ms, Server clock. */
export type RecordingView = { readonly name: string | null; readonly started_at: number } | null;

/** recorder/session.ts. http.ts checks the origin and answers BAD_ORIGIN itself before calling handle. */
export interface SessionApi {
  /** Restart: sends Pi160 a Command; on ok closes the open recording and opens one with the name and no stream_id. */
  handle(cmd: SessionCommand): Promise<SessionOutcome>;
  /** SELECT experiment.bind($1) for the session of every /view reply; resolves to experiment.sessions.id. */
  bind(session_id: string): Promise<string>;
  /** The open recording for GET /recording. */
  recording(): Promise<RecordingView>;
}

// ---- nats/consumer stdout: one JSON line per SignalState and Heartbeat ----

export type SignalColour = "RED" | "GREEN" | "UNKNOWN";

/** A SignalState, with the same NULL rules as its experiment.traffic row. */
export interface SignalLine {
  readonly kind: "signal";
  readonly node_id: string;
  readonly signal: SignalColour;
  /** NULL when remaining_s is -1 or the signal is UNKNOWN. */
  readonly remaining_seconds: number | null;
  /** NULL when the signal is UNKNOWN or signal_conf is not finite. */
  readonly confidence: number | null;
  readonly frame_seq: number;
  /** SignalState.ts_ms, Pi 5 clock; data only, never compared with the Server clock. */
  readonly captured_at_ms: number;
  /** The consumer's received_at stamp, epoch ms on the Server clock; the same value it writes to the row. */
  readonly received_at_ms: number;
}

export interface HeartbeatLine {
  readonly kind: "heartbeat";
  readonly node_id: string;
  readonly online: boolean;
  /** null when fps is not finite. */
  readonly fps: number | null;
  /** Heartbeat.ts_ms, Pi 5 clock; data only. */
  readonly ts_ms: number;
  /** The consumer's receive stamp, epoch ms on the Server clock. */
  readonly received_at_ms: number;
}

export type ConsumerLine = SignalLine | HeartbeatLine;

/** GET /signal: the latest SignalState, or null before the first reading. online is false after 2 s with no
 *  new line from that node, or when its latest heartbeat says online=false, timed on the Server clock only. */
export type SignalView = {
  readonly node_id: string;
  readonly signal: SignalColour;
  readonly remaining_seconds: number | null;
  readonly confidence: number | null;
  readonly received_at_ms: number;
  readonly online: boolean;
} | null;
