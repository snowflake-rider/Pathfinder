// tests/recorder/harness.ts: services, the consumer process, protobuf bytes and publishing.
// Runs against `make services-up` (recorder/compose.yml). A missing service fails the tests.
import { SQL } from "bun";
import { join } from "node:path";
import type { ConsumerLine } from "../../recorder/contracts.ts";

const ROOT = join(import.meta.dir, "../..");
export const CONSUMER_BIN = join(ROOT, "nats/consumer/topst-consumer");
const TEST_PUB = join(ROOT, "nats/consumer/test-pub");

const PG_HOST = `127.0.0.1:${process.env.TOPST_PG_PORT ?? "5433"}`;
export const PG_RECORDER = `postgres://recorder:recorder-local@${PG_HOST}/topst`;
const PG_ADMIN = `postgres://postgres:postgres-local@${PG_HOST}/topst`;
export const NATS_RECORDER = "nats://recorder:recorder-local@127.0.0.1:4222";
const NATS_ADMIN = "nats://admin:admin-local@127.0.0.1:4222";

export const admin = new SQL(PG_ADMIN);
export const recorder = new SQL(PG_RECORDER);

/** Builds the consumer and test-pub, and fails at once when a service is missing. */
export async function ready(): Promise<void> {
  const make = Bun.spawnSync(["make", "-s", "-C", join(ROOT, "nats/consumer"), "all"]);
  if (make.exitCode !== 0) throw new Error(`make failed: ${make.stderr}`);
  await admin`SELECT 1`;
  await recorder`SELECT 1`;
  testPub(["info"]);
}

/** Empty tables and a fresh CROSSWALK stream with no durable. */
export async function reset(dupWindowMs?: number): Promise<void> {
  await admin`TRUNCATE experiment.detections, experiment.traffic, experiment.event_ids, experiment.sessions`;
  testPub(dupWindowMs === undefined ? ["reset"] : ["reset", String(dupWindowMs)]);
}

/** Deletes CROSSWALK; the next reset() makes it again. */
export const deleteStream = (): void => void testPub(["delete"]);

function testPub(args: string[], stdin?: Uint8Array): string {
  const r = Bun.spawnSync([TEST_PUB, ...args], {
    env: { ...process.env, TOPST_NATS_URL: NATS_ADMIN },
    stdin: stdin ?? new Uint8Array(),
  });
  if (r.exitCode !== 0) throw new Error(`test-pub ${args.join(" ")}: ${r.stderr.toString()}`);
  return r.stdout.toString().trim();
}

export function publishJs(subject: string, bytes: Uint8Array, msgId?: string): { seq: number; duplicate: boolean } {
  return JSON.parse(testPub(msgId ? ["js", subject, msgId] : ["js", subject], bytes));
}

export function publishCore(subject: string, bytes: Uint8Array): void {
  testPub(["core", subject], bytes);
}

export type DurableInfo = { pending: number; ack_pending: number; redelivered: number; delivered: number } | null;
export const durable = (): DurableInfo => JSON.parse(testPub(["info"]));

type Truthy<T> = Exclude<T, false | null | undefined | 0 | "">;

export async function waitFor<T>(what: string, probe: () => T | Promise<T>, ms = 10_000): Promise<Truthy<T>> {
  const end = Date.now() + ms;
  for (;;) {
    const v = await probe();
    if (v && !(Array.isArray(v) && v.length === 0)) return v as Truthy<T>; // an empty list is not there yet
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await Bun.sleep(50);
  }
}

/** Every message the durable was given has been acked or terminated. */
export const settled = () =>
  waitFor("the durable to settle", () => {
    const d = durable();
    return d !== null && d.pending === 0 && d.ack_pending === 0;
  });

// ---- the consumer process ----

export class Consumer {
  readonly lines: ConsumerLine[] = [];
  stderr = "";
  private proc: Bun.Subprocess<"ignore", "pipe", "pipe">;
  private done: Promise<void>;

  constructor(env: Record<string, string> = {}) {
    this.proc = Bun.spawn([CONSUMER_BIN], {
      env: { ...process.env, TOPST_NATS_URL: NATS_RECORDER, TOPST_PG_URL: PG_RECORDER, ...env },
      stdin: "ignore",
      stdout: "pipe",
      stderr: "pipe",
    });
    this.done = Promise.all([this.pump(this.proc.stdout, true), this.pump(this.proc.stderr, false)]).then(() => {});
  }

  private async pump(stream: ReadableStream<Uint8Array>, isStdout: boolean): Promise<void> {
    const dec = new TextDecoder();
    let buf = "";
    const reader = stream.getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      const text = dec.decode(value, { stream: true });
      if (!isStdout) {
        this.stderr += text;
        continue;
      }
      buf += text;
      let nl: number;
      while ((nl = buf.indexOf("\n")) >= 0) {
        this.lines.push(JSON.parse(buf.slice(0, nl)) as ConsumerLine);
        buf = buf.slice(nl + 1);
      }
    }
  }

  /** Waits until the durable exists, so later publishes reach it. */
  async started(): Promise<this> {
    await waitFor("the consumer to bind its durable", () => durable() !== null || this.proc.exitCode !== null);
    if (this.proc.exitCode !== null) throw new Error(`consumer exited ${this.proc.exitCode}: ${this.stderr}`);
    return this;
  }

  get rejects(): number {
    return (this.stderr.match(/: reject \d+:/g) ?? []).length;
  }

  /** The exit status; a SIGKILL leaves none. */
  async stop(sig: "SIGTERM" | "SIGKILL" = "SIGTERM"): Promise<number> {
    this.proc.kill(sig);
    const code = await this.proc.exited;
    await this.done;
    return code;
  }

  get exited(): Promise<number> {
    return this.proc.exited;
  }
}

// ---- protobuf wire bytes (crosswalk.proto), written by hand: field numbers are the contract ----

class Wire {
  private out: number[] = [];
  private varint(v: bigint): void {
    let n = BigInt.asUintN(64, v);
    while (n >= 0x80n) {
      this.out.push(Number(n & 0x7fn) | 0x80);
      n >>= 7n;
    }
    this.out.push(Number(n));
  }
  int(field: number, v: number | bigint | undefined): this {
    if (v === undefined) return this;
    this.varint(BigInt((field << 3) | 0));
    this.varint(BigInt(v));
    return this;
  }
  bool(field: number, v: boolean | undefined): this {
    return v === undefined ? this : this.int(field, v ? 1 : 0);
  }
  float(field: number, v: number | undefined): this {
    if (v === undefined) return this;
    this.varint(BigInt((field << 3) | 5));
    const b = new Uint8Array(4);
    new DataView(b.buffer).setFloat32(0, v, true);
    this.out.push(...b);
    return this;
  }
  bytes(field: number, v: Uint8Array | undefined): this {
    if (v === undefined) return this;
    this.varint(BigInt((field << 3) | 2));
    this.varint(BigInt(v.length));
    this.out.push(...v);
    return this;
  }
  str(field: number, v: string | undefined): this {
    return v === undefined ? this : this.bytes(field, new TextEncoder().encode(v));
  }
  done(): Uint8Array {
    return new Uint8Array(this.out);
  }
}

export const PERSON = { UNKNOWN: 0, NONE: 1, SEEN: 2 } as const;
export const ROUTE = { UNKNOWN: 0, HIDDEN: 1, NO_PATH: 2, READY: 3 } as const;
export const SIGNAL = { UNKNOWN: 0, RED: 1, GREEN: 2 } as const;

export interface Grid {
  event_id: string;
  session_id: string;
  frame_seq: number;
  captured_at_ms: number;
  person?: number;
  obstacle_count?: number; // absent unless set, as the oneof says
  route?: number;
  route_points?: [number, number][];
}

export function gridBytes(g: Grid): Uint8Array {
  const w = new Wire()
    .str(1, g.event_id)
    .str(2, g.session_id)
    .int(3, g.frame_seq)
    .int(4, g.captured_at_ms)
    .int(5, g.person)
    .int(6, g.obstacle_count)
    .int(7, g.route);
  for (const [x, y] of g.route_points ?? []) w.bytes(9, new Wire().float(1, x).float(2, y).done());
  return w.done();
}

export interface Signal {
  node_id: string;
  ts_ms: number;
  signal: number;
  remaining_s: number;
  signal_conf: number;
  frame_seq: number;
}

export const signalBytes = (s: Signal): Uint8Array =>
  new Wire()
    .str(1, s.node_id)
    .int(2, s.ts_ms)
    .int(3, s.signal)
    .int(4, s.remaining_s)
    .int(5, s.ts_ms - 2000) // changed_at_ms, not stored
    .float(6, s.signal_conf)
    .int(7, s.frame_seq)
    .int(8, 40) // infer_rtt_ms, not stored
    .int(9, 55) // latency_ms, not stored
    .done();

export const heartbeatBytes = (h: { node_id: string; ts_ms: number; online: boolean; fps: number }): Uint8Array =>
  new Wire().str(1, h.node_id).int(2, h.ts_ms).bool(3, h.online).float(4, h.fps).done();

// ---- messages as the publishers send them ----

export const GRID_SUBJECT = "crosswalk.bev.bev-01.state";
export const SIGNAL_SUBJECT = "crosswalk.hh.hh-01.state";

export const newSession = (): string => crypto.randomUUID().replaceAll("-", "");

let clock = Date.now();
/** A Pi clock that only moves forward, so captured_at never collides. */
export const piNow = (): number => (clock = Math.max(clock + 1, Date.now()));

/** A GridState with sensible defaults; returns its event_id. */
export function sendGrid(session_id: string, frame_seq: number, over: Partial<Grid> = {}): string {
  const g: Grid = {
    event_id: crypto.randomUUID(),
    session_id,
    frame_seq,
    captured_at_ms: piNow(),
    person: PERSON.NONE,
    obstacle_count: 2,
    route: ROUTE.HIDDEN,
    ...over,
  };
  publishJs(GRID_SUBJECT, gridBytes(g), g.event_id);
  return g.event_id;
}

export function sendSignal(over: Partial<Signal> = {}): Signal {
  const s: Signal = { node_id: "hh-01", ts_ms: piNow(), signal: SIGNAL.RED, remaining_s: 6, signal_conf: 0.9, frame_seq: 0, ...over };
  publishJs(SIGNAL_SUBJECT, signalBytes(s));
  return s;
}

// ---- reads ----

export interface DetectionRow {
  event_id: string;
  session_id: string;
  session: string;
  frame_seq: number;
  captured_ms: number;
  received_ms: number;
  obstacle_count: number | null;
  person_detected: boolean | null;
  route_status: string;
  route_points: [number, number][];
}

export const detections = (): Promise<DetectionRow[]> => admin`
  SELECT event_id::text, session_id::text, session, frame_seq::int,
         (extract(epoch FROM captured_at) * 1000)::float8 AS captured_ms,
         (extract(epoch FROM received_at) * 1000)::float8 AS received_ms,
         obstacle_count, person_detected, route_status, route_points
  FROM experiment.detections ORDER BY captured_at`;

export interface TrafficRow {
  node_id: string;
  frame_seq: number;
  captured_ms: number;
  received_ms: number;
  signal: string;
  remaining_seconds: number | null;
  confidence: number | null;
}

export const traffic = (): Promise<TrafficRow[]> => admin`
  SELECT node_id, frame_seq::int,
         (extract(epoch FROM captured_at) * 1000)::float8 AS captured_ms,
         (extract(epoch FROM received_at) * 1000)::float8 AS received_ms,
         signal, remaining_seconds, confidence
  FROM experiment.traffic ORDER BY captured_at`;

export interface SessionRow {
  id: string;
  name: string | null;
  started_ms: number;
  ended_ms: number | null;
  stream_id: string | null;
}

export const sessions = (): Promise<SessionRow[]> => admin`
  SELECT id::text, name, (extract(epoch FROM started_at) * 1000)::float8 AS started_ms,
         (extract(epoch FROM ended_at) * 1000)::float8 AS ended_ms, stream_id
  FROM experiment.sessions ORDER BY started_at`;

/**
 * The Restart's close-and-open, as recorder/session.ts runs it with Pi160 answering Ok at once: one
 * transaction under the sessions lock, as the recorder role. One clock reading after the lock, taken
 * before Pi160 is asked, is both the old recording's end and the new one's start, so
 * [started_at, ended_at) never overlap. tests/recorder/restart_order.test.ts runs the real one.
 */
export async function restart(name: string | null, holdMs = 0): Promise<string> {
  return recorder.begin(async (tx) => {
    await tx`LOCK TABLE experiment.sessions IN SHARE ROW EXCLUSIVE MODE`;
    const [{ cut }] = await tx`
      SELECT greatest(clock_timestamp(),
                      (SELECT max(started_at) FROM experiment.sessions WHERE ended_at IS NULL))::text AS cut`;
    await tx`UPDATE experiment.sessions SET ended_at = ${cut}::timestamptz WHERE ended_at IS NULL`;
    const [row] = await tx`
      INSERT INTO experiment.sessions (name, started_at) VALUES (${name}, ${cut}::timestamptz) RETURNING id::text`;
    if (holdMs) await tx`SELECT pg_sleep(${holdMs / 1000})`;
    return row.id as string;
  });
}
