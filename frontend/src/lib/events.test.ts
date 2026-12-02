import { afterEach, describe, expect, it } from "vitest";
import { AnyfieldClient } from "./client/anyfield";
import { MockTransport } from "./client/mock";
import { newCallContext } from "./client/transport";
import { bindSession, describeError, report, resetEvents } from "./events";

class Recording extends MockTransport {
  readonly context = newCallContext("fov_viewer");
  async callTool(name: string, args: Record<string, unknown> = {}): Promise<unknown> {
    if (name === "log_event") {
      this.calls.push({ name, args });
      return {};
    }
    return super.callTool(name, args);
  }
}

afterEach(resetEvents);

describe("report", () => {
  it("sends nothing without a session", () => {
    const t = new Recording();
    bindSession(new AnyfieldClient(t), null);
    report("error", "x");
    expect(t.calls).toEqual([]);
    expect(t.context.session).toBeNull();
  });

  it("logs to the bound session and names it in every call", () => {
    const t = new Recording();
    bindSession(new AnyfieldClient(t), "mock-key");
    expect(t.context.session).toBe("mock-key");
    report("action", "plane cor", { plane: "cor" });
    expect(t.calls).toEqual([{ name: "log_event", args: { session_key: "mock-key", event: "action", message: "plane cor", detail: { plane: "cor" } } }]);
  });

  it("sends at most 30 a minute and ignores browser noise", () => {
    const t = new Recording();
    bindSession(new AnyfieldClient(t), "mock-key");
    report("error", "ResizeObserver loop completed with undelivered notifications.");
    for (let i = 0; i < 40; i++) report("info", `n${i}`, undefined, 1000 + i);
    expect(t.calls.length).toBe(30);
    report("info", "later", undefined, 1000 + 61_000);
    expect(t.calls.length).toBe(31);
  });
});

it("describes errors with their stack", () => {
  const d = describeError(new TypeError("bad"));
  expect(d.message).toBe("bad");
  expect(d.detail?.stack).toContain("TypeError");
  expect(describeError("plain")).toEqual({ message: "plain" });
});
