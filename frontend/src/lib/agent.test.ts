import { describe, expect, it } from "vitest";
import { applyEvent, briefing, type ChatItem, SseParser } from "./agent";

describe("SseParser", () => {
  it("parses events across chunks, JSON data, ids and comments", () => {
    const p = new SseParser();
    expect(p.push("event: assistant\nda")).toEqual([]);
    expect(p.push('ta: {"text":"Hi"}\nid: 3\n\n: keep-alive\n\n')).toEqual([
      { event: "assistant", data: { text: "Hi" }, id: "3" },
    ]);
    expect(p.lastId).toBe("3");
    expect(p.push("event: done\r\ndata: plain\r\n\r\n")).toEqual([{ event: "done", data: "plain", id: null }]);
  });

  it("joins multi-line data", () => {
    expect(new SseParser().push("data: a\ndata: b\n\n")).toEqual([{ event: "message", data: "a\nb", id: null }]);
  });
});

describe("applyEvent", () => {
  const ev = (event: string, data: unknown) => ({ event, data, id: null });

  it("appends assistant text to the last answer", () => {
    let items: ChatItem[] = [{ kind: "user", text: "?" }];
    items = applyEvent(items, ev("assistant", { text: "Hal" }));
    items = applyEvent(items, ev("assistant", { text: "lo" }));
    expect(items).toEqual([
      { kind: "user", text: "?" },
      { kind: "assistant", text: "Hallo" },
    ]);
  });

  it("updates a tool call in place and names MCP calls by their tool", () => {
    let items: ChatItem[] = [];
    items = applyEvent(items, ev("tool_call", { callId: "c1", name: "mcp", status: "running", args: { toolName: "get_state" } }));
    items = applyEvent(items, ev("assistant", { text: "…" }));
    items = applyEvent(items, ev("tool_call", { callId: "c1", name: "mcp", status: "completed", result: { ok: 1 } }));
    expect(items[0]).toEqual({ kind: "tool", id: "c1", name: "get_state", done: true, args: { toolName: "get_state" }, result: { ok: 1 } });
    expect(items).toHaveLength(2);
  });

  it("names a running MCP call by its tool", () => {
    const items = applyEvent([], ev("tool_call", { callId: "c", name: "mcp", status: "running", args: { toolName: "move_fov" } }));
    expect(items[0]).toMatchObject({ name: "move_fov", done: false });
  });

  it("adds errors and ignores other events", () => {
    const items = applyEvent(applyEvent([], ev("heartbeat", {})), ev("error", { message: "boom" }));
    expect(items).toEqual([{ kind: "error", text: "boom" }]);
  });
});

it("briefs the agent on its session", () => {
  const text = briefing("abc", "Move the FOV");
  expect(text).toContain('session_key="abc"');
  expect(text.endsWith("Move the FOV")).toBe(true);
});
