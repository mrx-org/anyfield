import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Activity } from "./activity.svelte";

describe("Activity", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const setup = () => new Activity(60_000, () => Date.now());

  it("polls while awake and stops after a minute without input", async () => {
    const a = setup();
    const fn = vi.fn();
    const stop = a.poll(fn, () => 500);
    expect(a.watching).toBe(true);
    await vi.advanceTimersByTimeAsync(59_000);
    expect(a.asleep).toBe(false);
    const before = fn.mock.calls.length;
    expect(before).toBeGreaterThan(100);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(a.asleep).toBe(true);
    const asleep = fn.mock.calls.length;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(fn.mock.calls.length).toBe(asleep);
    stop();
    expect(a.watching).toBe(false);
  });

  it("input keeps it awake; waking polls at once", async () => {
    const a = setup();
    const fn = vi.fn();
    a.poll(fn, () => 5_000, { immediate: false });
    await vi.advanceTimersByTimeAsync(50_000);
    a.touch();
    await vi.advanceTimersByTimeAsync(50_000);
    expect(a.asleep).toBe(false);
    await vi.advanceTimersByTimeAsync(11_000);
    expect(a.asleep).toBe(true);
    const n = fn.mock.calls.length;
    a.touch();
    expect(a.asleep).toBe(false);
    expect(fn.mock.calls.length).toBe(n + 1);
  });

  it("does not run a poll twice at once", async () => {
    const a = setup();
    let running = 0;
    let max = 0;
    const fn = async () => {
      max = Math.max(max, ++running);
      await new Promise((r) => setTimeout(r, 1_000));
      running--;
    };
    a.poll(fn, () => 100);
    await vi.advanceTimersByTimeAsync(61_500);
    a.touch();
    await vi.advanceTimersByTimeAsync(3_000);
    expect(max).toBe(1);
  });
});
