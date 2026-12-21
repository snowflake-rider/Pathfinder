// recorder/http.ts: the Bun page host (design doc › Viewer › Routes, Page host).
// Serves ui/ (built by bundle.ts), proxies GET /view and POST /command to Pi160, answers GET /signal and GET /recording.
import { join } from "node:path";
import type { Server } from "bun";
import { bundleScript, bundleStyle } from "./bundle.ts";
import type { ConsumerLine, SessionApi, SessionCommand, SessionOutcome, SignalLine, SignalView } from "./contracts.ts";
import { checkName, isViewState } from "./wire.ts";

/** A node is offline after this long with no new consumer line from it, on the Server clock. */
export const SILENCE_MS = 2000;

/** The latest SignalState and Heartbeat per node, as GET /signal reports them. */
export class SignalBook {
  #latest: SignalLine | null = null;
  #seenAt = new Map<string, number>();
  #heartbeatOnline = new Map<string, boolean>();

  apply(line: ConsumerLine, nowMs: number): void {
    this.#seenAt.set(line.node_id, nowMs);
    if (line.kind === "heartbeat") this.#heartbeatOnline.set(line.node_id, line.online);
    else this.#latest = line;
  }

  view(nowMs: number): SignalView {
    const s = this.#latest;
    if (s === null) return null;
    const silent = nowMs - (this.#seenAt.get(s.node_id) ?? -Infinity) >= SILENCE_MS;
    return {
      node_id: s.node_id,
      signal: s.signal,
      remaining_seconds: s.remaining_seconds,
      confidence: s.confidence,
      received_at_ms: s.received_at_ms,
      online: !silent && this.#heartbeatOnline.get(s.node_id) !== false,
    };
  }
}

type BadCommand = { readonly kind: "rejected"; readonly reason: "BAD_COMMAND" };
type BadName = Extract<SessionOutcome, { reason: "BAD_NAME" }>;

/** A Restart with its name already checked and trimmed, or why it is refused. A refused one never reaches Pi160. */
function parseSessionCommand(v: unknown): SessionCommand | BadCommand | BadName {
  const bad: BadCommand = { kind: "rejected", reason: "BAD_COMMAND" };
  if (typeof v !== "object" || v === null) return bad;
  const { kind, name, ...rest } = v as Record<string, unknown>;
  if (kind !== "restart" || Object.keys(rest).length > 0) return bad;
  if (name === undefined || name === null) return { kind };
  if (typeof name !== "string") return bad;
  const check = checkName(name);
  return check.ok ? { kind, name: check.name } : { kind: "rejected", reason: "BAD_NAME", problem: check.problem };
}

/** The viewer's own origin under each loopback name, so a tab opened at localhost or [::1] can Restart too. */
function loopbackOrigins(url: URL): Set<string> {
  const port = url.port ? `:${url.port}` : "";
  return new Set(["127.0.0.1", "localhost", "[::1]"].map((host) => `${url.protocol}//${host}${port}`));
}

export interface ServerOptions {
  /** Pi160's worker, e.g. http://100.64.0.2:8765, or replay's http://127.0.0.1:8766. */
  piUrl: string;
  session: SessionApi;
  signals: SignalBook;
  /** The folder holding index.html, viewer.tsx, app.ts and style.css. */
  uiDir: string;
  hostname?: string;
  port?: number;
  /** moq-relay URL and broadcast name for <moq-watch>. */
  relayUrl?: string;
  broadcast?: string;
  viewTimeoutMs?: number;
  now?: () => number;
  log?: (msg: string) => void;
}

const noStore = { "cache-control": "no-store" };
const json = (status: number, body: unknown) => Response.json(body, { status, headers: noStore });
const attr = (s: string) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

export function startServer(opts: ServerOptions): Server<undefined> {
  const now = opts.now ?? Date.now;
  const log = opts.log ?? ((m: string) => console.error(m));
  const viewTimeoutMs = opts.viewTimeoutMs ?? 1000;
  let lastBindError = "";

  async function page(): Promise<Response> {
    const html = (await Bun.file(join(opts.uiDir, "index.html")).text())
      .replaceAll("{{RELAY_URL}}", attr(opts.relayUrl ?? ""))
      .replaceAll("{{BROADCAST}}", attr(opts.broadcast ?? ""));
    return new Response(html, { headers: { "content-type": "text/html; charset=utf-8", ...noStore } });
  }

  /** Built from ui/ on each request (about 20 ms), so the page always matches the source and bun.lock. */
  async function asset(build: (uiDir: string) => Promise<string>, type: string): Promise<Response> {
    try {
      return new Response(await build(opts.uiDir), {
        headers: { "content-type": `${type}; charset=utf-8`, ...noStore },
      });
    } catch (e) {
      log(`page build failed: ${(e as Error).message}`);
      return json(500, { error: "page_build_failed" });
    }
  }

  /** Any reply but a valid ViewState is no reply: the page shows RESTARTING. Binding comes first, so a
   *  tab that sees a session has it bound before it can press Restart. */
  async function view(): Promise<Response> {
    let v: unknown;
    try {
      const res = await fetch(`${opts.piUrl}/view`, { signal: AbortSignal.timeout(viewTimeoutMs) });
      if (res.status !== 200) return json(502, { error: "no_reply" });
      v = await res.json();
    } catch {
      return json(502, { error: "no_reply" });
    }
    if (!isViewState(v)) return json(502, { error: "invalid_view" });
    try {
      await opts.session.bind(v.session_id);
      lastBindError = "";
    } catch (e) {
      const msg = `bind(${v.session_id}) failed: ${(e as Error).message}`;
      if (msg !== lastBindError) log(msg);
      lastBindError = msg;
    }
    return json(200, v);
  }

  async function command(req: Request, origins: Set<string>): Promise<Response> {
    if (!origins.has(req.headers.get("origin") ?? "")) return json(403, { kind: "rejected", reason: "BAD_ORIGIN" });
    const cmd = parseSessionCommand(await req.json().catch(() => undefined));
    if (cmd.kind === "rejected") return json(400, cmd);
    try {
      const outcome = await opts.session.handle(cmd);
      return json(outcome.kind === "ok" ? 200 : 409, outcome);
    } catch (e) {
      log(`Restart failed: ${(e as Error).message}`);
      return json(502, { error: (e as Error).message });
    }
  }

  async function recording(): Promise<Response> {
    try {
      return json(200, await opts.session.recording());
    } catch (e) {
      log(`recording() failed: ${(e as Error).message}`);
      return json(502, { error: "recording_unavailable" });
    }
  }

  return Bun.serve({
    hostname: opts.hostname ?? "127.0.0.1",
    port: opts.port ?? 8765,
    async fetch(req, server) {
      const { pathname } = new URL(req.url);
      const route = `${req.method} ${pathname}`;
      switch (route) {
        case "GET /":
          return page();
        case "GET /app.js":
          return asset(bundleScript, "text/javascript");
        case "GET /style.css":
          return asset(bundleStyle, "text/css");
        case "GET /view":
          return view();
        case "POST /command":
          return command(req, loopbackOrigins(server.url));
        case "GET /signal":
          return json(200, opts.signals.view(now()));
        case "GET /recording":
          return recording();
        default:
          return json(404, { error: "not_found" });
      }
    },
  });
}
