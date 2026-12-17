/**
 * How a component reaches the anyfield server. Components never talk to MCP
 * directly; they get a Transport, so the same component runs
 * - in the web app (McpHttpTransport: MCP over HTTP to /mcp),
 * - as MCP App inside a chat (McpAppTransport: via the host's connection),
 * - in tests and stories (MockTransport).
 */
export interface Transport {
  /** Calls an MCP tool; resolves with its structured result, rejects with ToolCallError. */
  callTool(name: string, args?: Record<string, unknown>): Promise<unknown>;
  /** The same, with `_meta` both ways: sent (e.g. `anyfield/refresh`) and that of the
   * result (e.g. `anyfield/freshness`). Absent (tests): `callTool`, no meta. */
  callToolMeta?(name: string, args: Record<string, unknown>, meta?: Record<string, unknown>): Promise<ToolAnswer>;
  /** Sent with every call as `_meta`, for the session's log (see `callMeta`): which
   * app calls, which page or app instance, which session it shows. */
  readonly context?: CallContext;
  /** In a chat (MCP App): post a message as the user. Absent elsewhere. */
  sendToChat?(text: string): Promise<void>;
  /** In a chat: tell the model something without a message (replaces the last). */
  setChatContext?(text: string): Promise<void>;
  /** In a chat: open a URL in the browser (the app's iframe may not navigate or download). */
  openLink?(url: string): Promise<void>;
  /** In a chat: hand a text file to the host to download (the iframe may not). */
  downloadText?(name: string, mimeType: string, text: string): Promise<void>;
  /** In a chat: whether the host can show the app fullscreen, and whether it does now. */
  fullscreen?(): { available: boolean; active: boolean };
  /** In a chat: ask the host for fullscreen (true) or back inline (false). */
  setFullscreen?(on: boolean): Promise<void>;
  /** Show another tool (its name without `open_`, as in the layout) with its options:
   * in the page's workspace (website, workspace app) to the front if it is there,
   * else as a new tab over the current one; in a chat without one, as a request in
   * the chat (the AI opens it). */
  openTool?(tool: string, options?: Record<string, unknown>): Promise<void>;
  /** Website: the login's access token, renewed just now (it lives 5 min), for calls
   * outside MCP (the AI chat's proxy). null: no login (local test server). Absent in
   * a chat (MCP App): the host holds the login. */
  bearer?(): Promise<string | null>;
}

/** Shows a tool in a workspace; see `Transport.openTool`. */
export type ToolOpener = (tool: string, options: Record<string, unknown>) => void;

let workspace: ToolOpener | null = null;

/** The workspace shown on this page registers itself (one per page); returns the
 * function that unregisters it. */
export function setWorkspace(opener: ToolOpener): () => void {
  workspace = opener;
  return () => {
    if (workspace === opener) workspace = null;
  };
}

/** Shows the tool in the page's workspace; false if there is none. */
export function openInWorkspace(tool: string, options: Record<string, unknown> = {}): boolean {
  if (!workspace) return false;
  workspace(tool, options);
  return true;
}

/** The chat message that asks the AI to open a tool (MCP App without workspace). */
export function openToolMessage(tool: string, options: Record<string, unknown> = {}, session?: string | null): string {
  const args = { ...(session ? { session_key: session } : {}), ...options };
  const suffix = Object.keys(args).length ? ` with ${JSON.stringify(args)}` : "";
  return `Open the ${tool} tool: call open_${tool}${suffix}.`;
}

/** A tool's result with the `_meta` of the result. */
export interface ToolAnswer {
  value: unknown;
  meta: Record<string, unknown>;
}

/** Who calls, for the server's call log (`get_session_log`). */
export interface CallContext {
  /** The anyfield app or tool, e.g. `fov_viewer` (absent on the website: one page, many panels). */
  tool?: string;
  /** One random id per page or MCP App, to tell two of them apart. */
  instance: string;
  /** The session the page or app shows: calls without a `session_key` (e.g. the maps) are logged there. */
  session?: string | null;
}

export const newCallContext = (tool?: string): CallContext => ({
  ...(tool ? { tool } : {}),
  instance: Math.random().toString(36).slice(2, 10),
});

/** `_meta` of a tool call: the client's name and the call context. */
export function callMeta(client: string, ctx?: CallContext): Record<string, string> {
  const meta: Record<string, string> = { "anyfield/client": client };
  if (ctx?.tool) meta["anyfield/tool"] = ctx.tool;
  if (ctx?.instance) meta["anyfield/instance"] = ctx.instance;
  if (ctx?.session) meta["anyfield/session"] = ctx.session;
  return meta;
}

export class ToolCallError extends Error {
  constructor(
    readonly tool: string,
    message: string,
  ) {
    super(message);
    this.name = "ToolCallError";
  }
}

interface ToolResultLike {
  isError?: boolean;
  _meta?: Record<string, unknown>;
  structuredContent?: Record<string, unknown>;
  content?: Array<{ type: string; text?: string }>;
}

/** Structured content of an MCP CallToolResult (fastmcp wraps non-objects in {result}). */
export function unwrapResult(tool: string, result: ToolResultLike): unknown {
  const text = (result.content ?? [])
    .filter((c) => c.type === "text")
    .map((c) => c.text ?? "")
    .join("\n");
  if (result.isError) throw new ToolCallError(tool, text || `${tool} failed`);
  const sc = result.structuredContent;
  if (sc === undefined) {
    try {
      return JSON.parse(text);
    } catch {
      return text;
    }
  }
  const keys = Object.keys(sc);
  return keys.length === 1 && keys[0] === "result" ? sc.result : sc;
}

/** The result's `_meta` (none: {}). */
export const resultMeta = (result: ToolResultLike): Record<string, unknown> => result._meta ?? {};
