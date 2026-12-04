import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ServerStatus, type StatusAnswer } from "./status.svelte";

function pending<T>() {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
}

describe("ServerStatus", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("says nothing about fast calls", async () => {
    const ask = vi.fn<() => Promise<StatusAnswer>>();
    const s = new ServerStatus(ask);
    await s.track(Promise.resolve(1));
    await vi.advanceTimersByTimeAsync(5000);
    expect(ask).not.toHaveBeenCalled();
    expect([s.anyfield, s.gateway]).toEqual(["ok", "ok"]);
  });

  it("shows the gateway starting while a call waits for it", async () => {
    const s = new ServerStatus(async () => ({ gateway: "starting" }));
    const call = pending<number>();
    void s.track(call.promise);
    await vi.advanceTimersByTimeAsync(1600);
    expect(s.gateway).toBe("starting");
    expect(s.anyfield).toBe("ok");
    call.resolve(1);
    await vi.advanceTimersByTimeAsync(0);
    expect(s.gateway).toBe("ok");
  });

  it("shows anyfield starting when even the status does not answer", async () => {
    const answer = pending<StatusAnswer>();
    const s = new ServerStatus(() => answer.promise);
    void s.track(new Promise(() => {}));
    await vi.advanceTimersByTimeAsync(1500 + 1600);
    expect(s.anyfield).toBe("starting");
    answer.resolve({ gateway: "running" });
    await vi.advanceTimersByTimeAsync(0);
    expect([s.anyfield, s.gateway]).toEqual(["ok", "ok"]);
  });
});
