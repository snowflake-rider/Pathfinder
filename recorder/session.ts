// recorder/session.ts: the session API (design doc › Server › Recorder › Session API).
// With experiment.bind, the only writer of experiment.sessions.
import type { SQL } from "bun";
import type {
  Command,
  CommandReply,
  RecordingView,
  Session,
  SessionApi,
  SessionCommand,
  SessionOutcome,
} from "./contracts.ts";
import { checkName } from "./wire.ts";

/** The SQL half of the session API. */
export interface RecordingStore {
  /** SELECT experiment.bind($1): the experiment.sessions.id of that session's recording. */
  bind(session_id: string): Promise<string>;
  /**
   * The Restart, in one transaction under the sessions lock: read the cut, then await `ask` (Pi160's answer).
   * true: close the open recording at the cut and open one there with this name and no stream_id.
   * false: change nothing and resolve null. A throw from `ask` rolls back and rethrows.
   * Holding the lock while Pi160 is asked means no bind runs between Pi160's restart and the new recording, and
   * reading the cut first means every message of the relaunched session is seen after the cut, never as backlog.
   */
  reopen(name: string | null, ask: () => Promise<boolean>): Promise<Session | null>;
  /** The open recording, or null before the first one opens. */
  recording(): Promise<RecordingView>;
}

interface SessionRow {
  id: string;
  name: string | null;
  started_at: Date | string;
}

const epochMs = (t: Date | string): number => new Date(t).getTime();

export function pgStore(sql: SQL): RecordingStore {
  return {
    async bind(session_id) {
      const [row] = await sql`SELECT experiment.bind(${session_id}) AS id`;
      return row.id as string;
    },
    reopen(name, ask) {
      return sql.begin(async (tx) => {
        await tx`LOCK TABLE experiment.sessions IN SHARE ROW EXCLUSIVE MODE`;
        // One cut, read after the lock: now() is the transaction start and can precede a bind it waited on.
        const [{ cut }] = (await tx`
          SELECT greatest(clock_timestamp(),
                          (SELECT max(started_at) FROM experiment.sessions WHERE ended_at IS NULL))::text AS cut`) as {
          cut: string;
        }[];
        if (!(await ask())) return null;
        await tx`UPDATE experiment.sessions SET ended_at = ${cut}::timestamptz WHERE ended_at IS NULL`;
        const [row] = (await tx`
          INSERT INTO experiment.sessions (name, started_at) VALUES (${name}, ${cut}::timestamptz)
          RETURNING id, name, started_at`) as SessionRow[];
        return { id: row!.id, name: row!.name, started_at: epochMs(row!.started_at) };
      });
    },
    async recording() {
      const [row] = (await sql`
        SELECT name, started_at FROM experiment.sessions WHERE ended_at IS NULL`) as SessionRow[];
      return row ? { name: row.name, started_at: epochMs(row.started_at) } : null;
    },
  };
}

const RESTART: Command = { kind: "restart" };

/**
 * Restart sends Pi160 a Command that carries only its kind; the name never leaves the Server. Pi160 is asked inside
 * the store's Restart transaction, so the recording opens before any bind of the relaunched session can run.
 * No complete reply means Pi160 is between its exit and its relaunch: RESTARTING, and no recording
 * closes or opens. A complete reply other than ok is a fault in this server, so it throws.
 */
export function sessionApi(piUrl: string, store: RecordingStore, timeoutMs = 2000): SessionApi {
  async function askPi(): Promise<boolean> {
    let status: number;
    let reply: CommandReply;
    try {
      const res = await fetch(`${piUrl}/command`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(RESTART),
        signal: AbortSignal.timeout(timeoutMs),
      });
      status = res.status;
      reply = (await res.json()) as CommandReply;
    } catch {
      return false;
    }
    if (status !== 200 || reply.result !== "ok") {
      throw new Error(`Pi160 refused Restart: HTTP ${status} ${JSON.stringify(reply)}`);
    }
    return true;
  }

  return {
    async handle(cmd: SessionCommand): Promise<SessionOutcome> {
      // Checked before Pi160 is asked, so a name experiment.sessions would refuse never restarts it.
      const check = cmd.name === undefined ? null : checkName(cmd.name);
      if (check && !check.ok) throw new Error(`bad recording name (${check.problem}); Pi160 was not restarted`);
      const session = await store.reopen(check?.name ?? null, askPi);
      return session ? { kind: "ok", session } : { kind: "rejected", reason: "RESTARTING" };
    },
    bind: (session_id) => store.bind(session_id),
    recording: () => store.recording(),
  };
}
