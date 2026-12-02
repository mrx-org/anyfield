// Events for the session's log that no tool call shows (see `log_event`): errors in
// the browser (an uncaught exception, a view that failed to load) and a few things
// the user does only locally (e.g. the plane of a viewer). A page or an MCP App
// shows one session at a time: its shell binds it here (`bindSession`), and then
// also every tool call names it (`CallContext.session`). Without a session nothing
// is reported. Reporting never throws and sends at most `MAX_PER_MINUTE` events.
import type { AnyfieldClient } from "./client/anyfield";
import type { LogEvent } from "./types";

const MAX_PER_MINUTE = 30;
const MAX_STACK = 1500;
// Browser noise that says nothing about anyfield
const IGNORED = [/ResizeObserver loop/];

let bound: { client: AnyfieldClient; key: string } | null = null;
let sent: number[] = [];

/** The session this page or app shows (null: none); called by the shells. */
export function bindSession(client: AnyfieldClient, key: string | null): void {
  bound = key ? { client, key } : null;
  if (client.transport.context) client.transport.context.session = key;
}

/** Add an event to the bound session's log (nothing without one). */
export function report(event: LogEvent, message: string, detail?: unknown, now = Date.now()): void {
  if (!bound || IGNORED.some((r) => r.test(message))) return;
  sent = sent.filter((t) => t > now - 60_000);
  if (sent.length >= MAX_PER_MINUTE) return;
  sent.push(now);
  bound.client.logEvent(bound.key, event, message.slice(0, 500), detail).catch(() => {});
}

/** Errors as an event's message and detail. */
export function describeError(e: unknown): { message: string; detail?: { stack: string } } {
  if (e instanceof Error) return { message: e.message || e.name, ...(e.stack ? { detail: { stack: e.stack.slice(0, MAX_STACK) } } : {}) };
  return { message: String(e) };
}

let installed = false;

/** Report what the page does not catch (once per page). */
export function reportUncaughtErrors(): void {
  if (installed || typeof window === "undefined") return;
  installed = true;
  window.addEventListener("error", (e) => {
    const { message, detail } = describeError(e.error ?? e.message);
    report("error", message || "Uncaught error", { ...detail, source: e.filename, line: e.lineno });
  });
  window.addEventListener("unhandledrejection", (e) => {
    const { message, detail } = describeError(e.reason);
    report("error", message, detail);
  });
}

/** Tests: forget the binding and the rate limit. */
export function resetEvents(): void {
  bound = null;
  sent = [];
}
