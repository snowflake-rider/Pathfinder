// Shared fakes for tests/server: a fake Pi160 worker and a fake SessionApi. No Postgres, no NATS.
import type { Server } from "bun";
import type { RecordingView, Session, SessionApi, SessionCommand, SessionOutcome, ViewState } from "../../recorder/contracts.ts";

export const fixture = async (name: string): Promise<ViewState> =>
  Bun.file(new URL(`../fixtures/view/${name}.json`, import.meta.url)).json();

/** A fake Pi160 worker: GET /view serves `view`; POST /command answers with `command`. */
export function fakePi(state: { view: unknown; command?: (body: unknown) => Response | Promise<Response> }) {
  const commands: unknown[] = [];
  const server: Server<undefined> = Bun.serve({
    hostname: "127.0.0.1",
    port: 0,
    async fetch(req) {
      const { pathname } = new URL(req.url);
      if (req.method === "GET" && pathname === "/view") return Response.json(state.view);
      if (req.method === "POST" && pathname === "/command") {
        const body = await req.json();
        commands.push(body);
        return state.command ? state.command(body) : Response.json({ result: "ok" });
      }
      return new Response("not found", { status: 404 });
    },
  });
  return { server, url: server.url.origin, commands };
}

/** A URL where nothing listens: a stopped Pi160 between its exit and its relaunch. */
export async function deadUrl(): Promise<string> {
  const s = Bun.serve({ hostname: "127.0.0.1", port: 0, fetch: () => new Response() });
  const url = s.url.origin;
  await s.stop(true);
  return url;
}

export class FakeSessionApi implements SessionApi {
  handled: SessionCommand[] = [];
  bound: string[] = [];
  outcome: SessionOutcome = {
    kind: "ok",
    session: { id: "00000000-0000-4000-8000-000000000001", name: null, started_at: 0 } satisfies Session,
  };
  open: RecordingView = null;
  /** When set, bind waits for this promise before it resolves. */
  bindGate: Promise<void> | null = null;

  async handle(cmd: SessionCommand) {
    this.handled.push(cmd);
    return this.outcome;
  }
  async bind(session_id: string) {
    if (this.bindGate) await this.bindGate;
    this.bound.push(session_id);
    return "00000000-0000-4000-8000-000000000001";
  }
  async recording() {
    return this.open;
  }
}
