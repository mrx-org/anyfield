// The session's log as the log viewer shows it: pure helpers.
import type { LogEntry } from "./types";

/** At most this many entries are kept in the view. */
export const MAX_ENTRIES = 2000;

/** `entries` with `incoming` (new ones, and changed ones that replace theirs by
 * `id`), oldest first, at most `max`. */
export function mergeEntries(entries: LogEntry[], incoming: LogEntry[], max = MAX_ENTRIES): LogEntry[] {
  if (!incoming.length) return entries;
  const byId = new Map(entries.map((e) => [e.id, e]));
  for (const e of incoming) byId.set(e.id, e);
  const out = [...byId.values()].sort((a, b) => a.time - b.time);
  return out.length > max ? out.slice(out.length - max) : out;
}

/** Whether an entry failed: a call with an error or an error event. */
export const isError = (e: LogEntry) => !!e.error || e.event === "error";

/** Whether an AI made it rather than anyfield's UI (the website or an anyfield MCP App). */
export const byAi = (e: LogEntry) => !/^anyfield-/.test(e.actor);

/** Calls the UI makes over and over (reading, not changing): hidden unless asked for. */
export const ROUTINE_TOOLS = new Set(["list_sessions", "get_layout"]);

/** Whether an entry is a routine call that went well (see `ROUTINE_TOOLS`). */
export const isRoutine = (e: LogEntry) => e.kind === "call" && !isError(e) && ROUTINE_TOOLS.has(e.tool ?? "");

/** How many MRX gateway calls an entry made (0: anyfield alone, or answered from its cache). */
export const gatewayCalls = (e: LogEntry) => (e.gateway?.length ?? 0) + (e.gateway_more ?? 0);

/** What the entry is about in a few words: the tool, or the event's message. */
export const title = (e: LogEntry) => (e.kind === "event" ? (e.message ?? e.event ?? "") : (e.tool ?? ""));

/** Whether an entry contains `text` (case-insensitive) in its tool, message, actor,
 * app, changed keys, arguments or error. */
export function matchesText(e: LogEntry, text: string): boolean {
  const t = text.trim().toLowerCase();
  if (!t) return true;
  const hay = [e.tool, e.message, e.event, e.actor, e.app, e.error, ...(e.change ?? []), JSON.stringify(e.args ?? {})];
  return hay.some((h) => h?.toLowerCase().includes(t));
}
