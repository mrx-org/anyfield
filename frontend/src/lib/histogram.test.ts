import { describe, expect, it } from "vitest";
import { boxRange, defaultView, logHistogram, valueRange, widen } from "./histogram";

describe("logHistogram", () => {
  it("counts values into their bins, log-scaled to 0..1", () => {
    const h = logHistogram([0, 0, 0, 0, 0, 0, 0, 0, 0, 0.5, 0.99], 0, 1, 4);
    expect(h[0]).toBe(1); // 9 values: the highest bin
    expect(h[1]).toBe(0);
    expect(h[2]).toBeCloseTo(Math.log10(2) / Math.log10(10));
    expect(h[3]).toBeCloseTo(Math.log10(2) / Math.log10(10));
  });

  it("puts values outside the range into the first or last bin", () => {
    const h = logHistogram([-5, 7, 1], 0, 1, 2);
    expect(h[0]).toBeCloseTo(Math.log10(2) / Math.log10(3));
    expect(h[1]).toBe(1); // 7 and the maximum itself
  });

  it("skips values that are not finite", () => {
    const h = logHistogram([NaN, Infinity, 0.1], 0, 1, 2);
    expect(Array.from(h)).toEqual([1, 0]);
  });

  it("is all zero without values", () => {
    expect(Array.from(logHistogram([], 0, 1, 3))).toEqual([0, 0, 0]);
  });

  it("applies the scale and samples large inputs", () => {
    const h = logHistogram(new Float32Array([1, 3, 1, 3]), 0, 10, 2, 2, (v) => v * 2);
    // every 2nd value: 1, 1 → 2, 2: all in the first bin
    expect(Array.from(h)).toEqual([1, 0]);
  });

  it("handles an empty range", () => {
    expect(Array.from(logHistogram([2, 2], 2, 2, 2))).toEqual([1, 0]);
  });
});

describe("valueRange", () => {
  it("spans every finite value, scaled", () => {
    expect(valueRange([3, NaN, -1, Infinity, 2])).toEqual([-1, 3]);
    expect(valueRange([1, 2], (v) => v * 10)).toEqual([10, 20]);
    expect(valueRange([NaN])).toBeNull();
  });
});

describe("defaultView", () => {
  const near = (a: number[], b: number[]) => a.forEach((x, i) => expect(x).toBeCloseTo(b[i], 12));
  it("starts at 0 for values not below 0", () => {
    const v = defaultView(0.5, 2);
    near(v.axis, [0, 2.2]);
    expect(v.window).toEqual([0, 2]);
  });
  it("spans both sides around 0", () => {
    const v = defaultView(-1, 2);
    near(v.axis, [-1.1, 2.2]);
    expect(v.window).toEqual([-1, 2]);
  });
  it("ends at 0 for values not above 0", () => {
    const v = defaultView(-2, -0.5);
    near(v.axis, [-2.2, 0]);
    expect(v.window).toEqual([-2, 0]);
  });
  it("has something to span when all values are 0", () => {
    expect(defaultView(0, 0)).toEqual({ axis: [0, 1], window: [0, 1] });
  });
});

describe("widen", () => {
  it("takes in a window outside the axis", () => {
    expect(widen([0, 1], [0.2, 0.5])).toEqual([0, 1]);
    expect(widen([0, 1], [-0.5, 3])).toEqual([-0.5, 3]);
  });
});

describe("boxRange", () => {
  const value = (x: number, y: number, z: number) => x + 10 * y + 100 * z;

  it("spans the box, both corners included, in any order", () => {
    expect(boxRange([2, 1, 0], [0, 0, 0], value)).toEqual([0, 12]);
  });

  it("skips values that are not finite", () => {
    expect(boxRange([0, 0, 0], [1, 0, 0], (x) => (x ? NaN : 1))).toBeNull();
  });

  it("is null without variation", () => {
    expect(boxRange([0, 0, 0], [3, 3, 0], () => 5)).toBeNull();
  });
});
