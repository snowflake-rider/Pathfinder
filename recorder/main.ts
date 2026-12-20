// recorder/main.ts: the recorder's one Bun process (design doc › Mac mini › Processes).
// Serves the viewer on 127.0.0.1:8765 and spawns nats/consumer/ at start and again whenever it exits.
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { SQL } from "bun";
import type { ConsumerLine, SignalColour } from "./contracts.ts";
import { SignalBook, startServer } from "./http.ts";
import { pgStore, sessionApi } from "./session.ts";

const root = (p: string) => fileURLToPath(new URL(`../${p}`, import.meta.url));

/** recorder/compose.yml's local services; the environment overrides them. Bun and the consumer share them. */
export const LOCAL_SERVICES = {
  TOPST_PG_URL: "postgres://recorder:recorder-local@127.0.0.1:5433/topst",
  TOPST_NATS_URL: "nats://recorder:recorder-local@127.0.0.1:4222",
};

/** nats/include/topst_nats.h TOPST_CON_BIN. */
export const CONSUMER_BIN = root("nats/consumer/topst-consumer");

const COLOURS = new Set<SignalColour>(["RED", "GREEN", "UNKNOWN"]);
const num = (v: unknown) => typeof v === "number" && Number.isFinite(v);
const numOrNull = (v: unknown) => v === null || num(v);

/** One stdout line of the consumer, or null when it is not a ConsumerLine. */
export function parseConsumerLine(text: string): ConsumerLine | null {
  let o: Record<string, unknown>;
  try {
    o = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof o !== "object" || o === null || typeof o.node_id !== "string" || !num(o.received_at_ms)) return null;
  if (o.kind === "signal") {
    const ok =
      COLOURS.has(o.signal as SignalColour) &&
      numOrNull(o.remaining_seconds) &&
      numOrNull(o.confidence) &&
      num(o.frame_seq) &&
      num(o.captured_at_ms);
    return ok ? (o as unknown as ConsumerLine) : null;
  }
  if (o.kind === "heartbeat") {
    const ok = typeof o.online === "boolean" && numOrNull(o.fps) && num(o.ts_ms);
    return ok ? (o as unknown as ConsumerLine) : null;
  }
  return null;
}

export interface ConsumerOptions {
  /** argv; argv[0] is the binary. */
  cmd: string[];
  onLine: (line: ConsumerLine) => void;
  log: (msg: string) => void;
  /** Wait before each respawn, and before each retry while the binary is missing. */
  respawnMs?: number;
  env?: Record<string, string | undefined>;
}

/** Runs the consumer and respawns it whenever it exits. A binary that is missing or cannot be started, and a read
 *  that fails, are logged and retried after respawnMs; none of them ever stops the server. */
export function superviseConsumer(opts: ConsumerOptions): { stop(): void } {
  const respawnMs = opts.respawnMs ?? 1000;
  let stopped = false;
  let child: Bun.Subprocess<"ignore", "pipe", "inherit"> | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  // The last reason the consumer could not start, logged once until it starts or the reason changes.
  let lastProblem = "";

  const later = () => {
    if (!stopped) timer = setTimeout(run, respawnMs);
  };
  const cannotStart = (problem: string) => {
    if (problem !== lastProblem) opts.log(`consumer: ${problem}`);
    lastProblem = problem;
    later();
  };

  async function read(stdout: ReadableStream<Uint8Array>) {
    const decoder = new TextDecoder();
    let buf = "";
    const reader = stdout.getReader();
    for (let r = await reader.read(); !r.done; r = await reader.read()) {
      buf += decoder.decode(r.value, { stream: true });
      let nl: number;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const text = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (text === "") continue;
        const line = parseConsumerLine(text);
        if (line) opts.onLine(line);
        else opts.log(`consumer: dropped a line that is not a ConsumerLine: ${text.slice(0, 200)}`);
      }
    }
  }

  function run() {
    timer = null;
    if (stopped) return;
    const bin = opts.cmd[0]!;
    if (!existsSync(bin)) {
      return cannotStart(`${bin} is missing; serving without it, GET /signal stays null until it appears`);
    }
    let proc: Bun.Subprocess<"ignore", "pipe", "inherit">;
    try {
      proc = Bun.spawn(opts.cmd, { stdin: "ignore", stdout: "pipe", stderr: "inherit", env: opts.env });
    } catch (e) {
      return cannotStart(`could not start ${bin} (${(e as Error).message}); retrying every ${respawnMs} ms`);
    }
    lastProblem = "";
    child = proc;
    opts.log(`consumer: started pid ${proc.pid}`);
    // A failed read stops the lines, so the child is stopped too and respawned like any other exit.
    const reading = read(proc.stdout).catch((e: Error) => {
      opts.log(`consumer: reading pid ${proc.pid} failed (${e.message}); stopping it`);
      proc.kill("SIGTERM");
    });
    void Promise.all([reading, proc.exited]).then(([, code]) => {
      child = null;
      if (stopped) return;
      opts.log(`consumer: exited with status ${code}; respawning in ${respawnMs} ms`);
      later();
    });
  }

  run();
  return {
    stop() {
      stopped = true;
      if (timer) clearTimeout(timer);
      child?.kill("SIGTERM");
    },
  };
}

function main() {
  const piUrl = process.env.TOPST_PI_URL;
  if (!piUrl) {
    console.error("TOPST_PI_URL is not set (Pi160's worker, e.g. http://127.0.0.1:8766 for make replay)");
    process.exit(64);
  }
  const log = (m: string) => console.error(`[recorder] ${m}`);
  const env = { ...LOCAL_SERVICES, ...process.env };
  const sql = new SQL(env.TOPST_PG_URL);
  const signals = new SignalBook();
  const server = startServer({
    piUrl: piUrl.replace(/\/$/, ""),
    session: sessionApi(piUrl.replace(/\/$/, ""), pgStore(sql)),
    signals,
    uiDir: root("ui"),
    relayUrl: process.env.TOPST_RELAY_URL,
    broadcast: process.env.TOPST_BROADCAST,
    log,
  });
  log(`serving ${server.url.origin}, Pi160 at ${piUrl}, database ${new URL(env.TOPST_PG_URL).host}`);
  const consumer = superviseConsumer({
    cmd: [CONSUMER_BIN],
    onLine: (line) => signals.apply(line, Date.now()),
    log,
    env,
  });
  const shutdown = () => {
    consumer.stop();
    void server.stop(true);
    void sql.close({ timeout: 1 });
    process.exit(0);
  };
  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);
}

if (import.meta.main) main();
