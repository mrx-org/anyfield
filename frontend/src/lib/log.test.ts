import { describe, expect, it } from "vitest";
import { byAi, gatewayCalls, gotoNode, isError, matchesText, mergeEntries } from "./log";
import type { LogEntry } from "./types";

const e = (id: string, time: number, more: Partial<LogEntry> = {}): LogEntry => ({
  id,
  kind: "call",
  time,
  session: "k",
  actor: "anyfield-web",
  tool: "set_fov",
  ...more,
});

describe("gatewayCalls", () => {
  it("counts the listed gateway calls and those left out", () => {
    expect(gatewayCalls(e("a", 1))).toBe(0);
    const call = { tool: "bifti_list_phantoms", args: {}, ms: 5 };
    expect(gatewayCalls(e("b", 1, { gateway: [call, call], gateway_more: 3 }))).toBe(5);
  });
});

describe("gotoNode", () => {
  it("offers the state a call led to, but not for patch_state", () => {
    expect(gotoNode(e("a", 1, { node: "abc1234" }))).toBe("abc1234");
    expect(gotoNode(e("b", 1, { tool: "patch_state", node: "abc1234" }))).toBeUndefined();
    expect(gotoNode(e("c", 1))).toBeUndefined();
  });
});

describe("mergeEntries", () => {
  it("adds new entries in time order and replaces changed ones by id", () => {
    const old = [e("a", 1), e("b", 3)];
    const out = mergeEntries(old, [e("c", 2), e("b", 3, { count: 4 })]);
    expect(out.map((x) => x.id)).toEqual(["a", "c", "b"]);
    expect(out[2].count).toBe(4);
  });

  it("keeps the newest when there are too many", () => {
    const out = mergeEntries([e("a", 1), e("b", 2)], [e("c", 3)], 2);
    expect(out.map((x) => x.id)).toEqual(["b", "c"]);
  });
});

describe("filters", () => {
  it("finds text in tool, keys, arguments and errors", () => {
    const x = e("a", 1, { change: ["fov.center_mm"], args: { delta_mm: [0, 0, 7] }, error: "Out of range" });
    expect(matchesText(x, "CENTER")).toBe(true);
    expect(matchesText(x, "7]")).toBe(true);
    expect(matchesText(x, "range")).toBe(true);
    expect(matchesText(x, "phantom")).toBe(false);
    expect(matchesText(x, "  ")).toBe(true);
  });

  it("tells errors and the AI apart", () => {
    expect(isError(e("a", 1, { error: "x" }))).toBe(true);
    expect(isError(e("a", 1, { kind: "event", event: "error" }))).toBe(true);
    expect(isError(e("a", 1))).toBe(false);
    expect(byAi(e("a", 1, { actor: "claude-ai (alice)" }))).toBe(true);
    expect(byAi(e("a", 1, { actor: "anyfield-fov-viewer" }))).toBe(false);
  });
});
