// The AI chat: a Cursor Cloud Agent without a repo that works in the session through
// anyfield's MCP tools. The browser talks to anyfield's proxy (`/agent/...`, backend
// agent.py), never to Cursor directly (CORS). With every request go the login's token
// (renewed, see `Transport.bearer`: the proxy hands it to the agent as its anyfield
// login) and the user's Cursor API key, which stays in this browser only.
import type { Model, ModelRef } from "./chat-models";
import type { Transport } from "./client/transport";

const KEY_STORE = "anyfield.cursor.key";
const CHAT_STORE = "anyfield.chat.";

/** The user's Cursor API key, kept in this browser (not per session, not on the server). */
export const cursorKey = {
  get: (): string | null => localStorage.getItem(KEY_STORE),
  set: (key: string) => localStorage.setItem(KEY_STORE, key.trim()),
  forget: () => localStorage.removeItem(KEY_STORE),
};

export type ChatItem =
  | { kind: "user"; text: string; model?: ModelRef }
  | { kind: "assistant"; text: string }
  | { kind: "tool"; id: string; name: string; done: boolean; args?: unknown; result?: unknown }
  | { kind: "error"; text: string };

/** This browser's choices for the chat panel: the model last chosen (for new chats), and per session
 * the chat last open (an agent id; "" for a new chat). The chats themselves are kept by
 * anyfield, per user and session (list_chats, save_chat, get_chat, delete_chat). */
export const chatPrefs = {
  model: (): ModelRef | null => {
    const raw = localStorage.getItem(CHAT_STORE + "model");
    if (!raw) return null;
    try {
      const ref = JSON.parse(raw) as ModelRef;
      return typeof ref?.id === "string" ? ref : null;
    } catch {
      return { id: raw }; // before parameters: the model's id
    }
  },
  setModel: (model: ModelRef | null) =>
    model ? localStorage.setItem(CHAT_STORE + "model", JSON.stringify(model)) : localStorage.removeItem(CHAT_STORE + "model"),
  current: (session: string): string | null => localStorage.getItem(CHAT_STORE + "current." + session),
  setCurrent: (session: string, agentId: string) => localStorage.setItem(CHAT_STORE + "current." + session, agentId),
};

/** A chat this browser kept before chats were stored in the session (then removed). */
export function legacyChat(session: string): { agentId: string; items: ChatItem[] } | null {
  const key = CHAT_STORE + session;
  try {
    const raw = localStorage.getItem(key);
    const old = raw ? (JSON.parse(raw) as { agentId?: string | null; items?: ChatItem[] }) : null;
    return old?.agentId && old.items?.length ? { agentId: old.agentId, items: old.items } : null;
  } catch {
    return null;
  }
}
export const forgetLegacyChat = (session: string) => localStorage.removeItem(CHAT_STORE + session);

/** The chat's title: its first message, shortened. */
export function chatTitle(items: ChatItem[]): string {
  const first = items.find((i) => i.kind === "user")?.text.replace(/\s+/g, " ").trim() ?? "";
  return first.length > 60 ? `${first.slice(0, 59)}…` : first;
}

const MAX_TOOL_TEXT = 2000;
const shorten = (value: unknown): unknown => {
  if (value === undefined) return undefined;
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text && text.length > MAX_TOOL_TEXT ? `${text.slice(0, MAX_TOOL_TEXT)} …` : value;
};

/** The transcript to store: tool calls' arguments and results shortened (they can be large). */
export function forSaving(items: ChatItem[]): ChatItem[] {
  return items.map((i) => (i.kind === "tool" ? { ...i, args: shorten(i.args), result: shorten(i.result) } : i));
}

/** Said to the agent before the user's first message (text for the AI: English). */
export function briefing(session: string, text: string): string {
  return [
    "You are the assistant inside anyfield, a web app for planning virtual MRI scans (phantom, field of view, sequence, simulated measurement).",
    `The user has the anyfield session \`${session}\` open right now and sees every change you make within a second.`,
    `Work through the anyfield MCP tools, always with session_key="${session}": start with get_state; change the session with patch_state and the specific tools (select_phantom, set_fov, move_fov, select_sequence, run_measurement, ...).`,
    "Do not call the open_* tools: they show UI in a chat, and the user already sees the UI.",
    "You have no repository. Use the terminal only for your own calculations or research.",
    "Answer briefly, in the language of the user's message.",
    "",
    "The user's message:",
    text,
  ].join("\n");
}

export interface ChatEvent {
  event: string;
  data: unknown;
  id: string | null;
}

/** Server-sent events from a text stream, fed in chunks as they come. */
export class SseParser {
  private buffer = "";
  private event = "";
  private data: string[] = [];
  private id: string | null = null;
  lastId: string | null = null;

  push(chunk: string): ChatEvent[] {
    this.buffer += chunk;
    const out: ChatEvent[] = [];
    let nl: number;
    while ((nl = this.buffer.search(/\r?\n/)) >= 0) {
      const line = this.buffer.slice(0, nl);
      this.buffer = this.buffer.slice(nl + (this.buffer[nl] === "\r" ? 2 : 1));
      if (line === "") {
        if (this.data.length) {
          const raw = this.data.join("\n");
          let data: unknown = raw;
          try {
            data = JSON.parse(raw);
          } catch {
            // not JSON: keep the text
          }
          out.push({ event: this.event || "message", data, id: this.id });
          if (this.id) this.lastId = this.id;
        }
        this.event = "";
        this.data = [];
        this.id = null;
        continue;
      }
      if (line.startsWith(":")) continue; // comment (keep-alive)
      const colon = line.indexOf(":");
      const field = colon < 0 ? line : line.slice(0, colon);
      const value = colon < 0 ? "" : line.slice(colon + 1).replace(/^ /, "");
      if (field === "event") this.event = value;
      else if (field === "data") this.data.push(value);
      else if (field === "id") this.id = value;
    }
    return out;
  }
}

const field = (data: unknown, name: string): unknown =>
  data && typeof data === "object" ? (data as Record<string, unknown>)[name] : undefined;

/** The chat with one more event of a run's stream (a new array; items that change are replaced). */
export function applyEvent(items: ChatItem[], ev: ChatEvent): ChatItem[] {
  const last = items.at(-1);
  switch (ev.event) {
    case "assistant": {
      const text = String(field(ev.data, "text") ?? "");
      if (!text) return items;
      if (last?.kind === "assistant") return [...items.slice(0, -1), { kind: "assistant", text: last.text + text }];
      return [...items, { kind: "assistant", text }];
    }
    case "tool_call": {
      const id = String(field(ev.data, "callId") ?? "");
      const args = field(ev.data, "args");
      // An MCP call is named `mcp`; the tool itself is in its arguments
      const inner = field(args, "toolName") ?? field(args, "name");
      const name = String(field(ev.data, "name") === "mcp" && inner ? inner : (field(ev.data, "name") ?? "?"));
      const item: ChatItem = {
        kind: "tool",
        id,
        name,
        done: field(ev.data, "status") === "completed",
        args,
        result: field(ev.data, "result"),
      };
      const at = id ? items.findIndex((i) => i.kind === "tool" && i.id === id) : -1;
      if (at < 0) return [...items, item];
      const before = items[at] as Extract<ChatItem, { kind: "tool" }>;
      // A later event may lack the arguments: keep the tool's name and arguments from before
      const merged: ChatItem = { ...item, name: item.name === "mcp" ? before.name : item.name, args: item.args ?? before.args };
      return items.map((it, i) => (i === at ? merged : it));
    }
    case "error": {
      const text = String(field(ev.data, "message") ?? field(ev.data, "code") ?? JSON.stringify(ev.data));
      return [...items, { kind: "error", text }];
    }
    default:
      return items;
  }
}

export class AgentError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly code: string | null = null,
  ) {
    super(message);
    this.name = "AgentError";
  }
}

/** Calls to the Cursor API through anyfield's proxy. */
export class AgentClient {
  constructor(
    private transport: Transport,
    private key: () => string | null,
    private base = "/agent",
  ) {}

  private async headers(extra: Record<string, string> = {}): Promise<Record<string, string>> {
    const key = this.key();
    if (!key) throw new AgentError(400, "Cursor API key missing.", "no_key");
    const token = this.transport.bearer ? await this.transport.bearer() : null;
    return { "X-Cursor-Key": key, ...(token ? { Authorization: `Bearer ${token}` } : {}), ...extra };
  }

  private async request(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
    const init: RequestInit = { method, signal, headers: await this.headers(body ? { "Content-Type": "application/json" } : {}) };
    if (body) init.body = JSON.stringify(body);
    const r = await fetch(`${this.base}/${path}`, init);
    if (!r.ok) {
      let message = `${r.status} ${r.statusText}`;
      let code: string | null = null;
      try {
        // Cursor: `{code, message}`; the proxy: `{error: {message}}`
        const body = await r.json();
        const err = field(body, "error") ?? body;
        message = String(field(err, "message") ?? field(err, "code") ?? message);
        code = (field(err, "code") as string | undefined) ?? null;
      } catch {
        // no JSON body
      }
      throw new AgentError(r.status, message, code);
    }
    return r;
  }

  async models(): Promise<Model[]> {
    const answer = await (await this.request("GET", "models")).json();
    const list = field(answer, "items") ?? field(answer, "models") ?? answer;
    return Array.isArray(list) ? (list as Model[]) : [];
  }

  /** A new agent with the first message; its first run starts at once. `url`: the agent at Cursor. */
  async create(text: string, model: ModelRef | null): Promise<{ agentId: string; runId: string; url: string | null }> {
    const body = { prompt: { text }, ...(model ? { model } : {}) };
    const answer = await (await this.request("POST", "agents", body)).json();
    const agent = field(answer, "agent");
    const url = field(agent, "url");
    return { agentId: String(field(agent, "id")), runId: String(field(field(answer, "run"), "id")), url: typeof url === "string" ? url : null };
  }

  /** The agent's page at Cursor; null if Cursor names none. */
  async url(agentId: string): Promise<string | null> {
    const answer = await (await this.request("GET", `agents/${agentId}`)).json();
    const url = field(answer, "url") ?? field(field(answer, "agent"), "url");
    return typeof url === "string" ? url : null;
  }

  /** A follow-up message: a new run of the agent (409 `agent_busy` while one runs), on `model` if given. */
  async send(agentId: string, text: string, model: ModelRef | null = null): Promise<string> {
    const body = { prompt: { text }, ...(model ? { model } : {}) };
    const answer = await (await this.request("POST", `agents/${agentId}/runs`, body)).json();
    return String(field(field(answer, "run"), "id") ?? field(answer, "id"));
  }

  /** The run's events until it is done (or `signal` aborts). */
  async *stream(agentId: string, runId: string, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
    const r = await this.request("GET", `agents/${agentId}/runs/${runId}/stream`, undefined, signal);
    const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader();
    const parser = new SseParser();
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) return;
        for (const ev of parser.push(value)) {
          yield ev;
          if (ev.event === "done") return;
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  async cancel(agentId: string, runId: string): Promise<void> {
    await this.request("POST", `agents/${agentId}/runs/${runId}/cancel`, {});
  }

  /** Delete the agent at Cursor (a new chat). */
  async remove(agentId: string): Promise<void> {
    await this.request("DELETE", `agents/${agentId}`);
  }
}
