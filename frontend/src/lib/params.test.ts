import { describe, expect, it } from "vitest";
import { floatRange, formatValue, paramInput, parseValue, sameValue, snap } from "./params";
import type { SequenceParam } from "./types";

const param = (type: string, value: unknown): SequenceParam => ({ name: "x", type, default: value });

describe("paramInput", () => {
  it("picks the simplest input per type", () => {
    expect(paramInput(param("int", 64))).toBe("int");
    expect(paramInput(param("bool", false))).toBe("bool");
    expect(paramInput(param("list", [64, 64, 1]))).toBe("ints");
    expect(paramInput(param("ndarray", [0.22, 0.22]))).toBe("floats");
    expect(paramInput(param("list", null))).toBe("floats");
    expect(paramInput(param("ndarray", [[1, 2]]))).toBeNull();
    expect(paramInput(param("unknown", "np.pi"))).toBeNull();
  });
});

describe("parseValue and formatValue", () => {
  it("reads numbers, lists and text", () => {
    expect(parseValue("int", "128")).toEqual({ value: 128 });
    expect(parseValue("int", "1.5")).toEqual({ error: "int" });
    expect(parseValue("float", "1e-3")).toEqual({ value: 0.001 });
    expect(parseValue("float", "")).toEqual({ value: undefined });
    expect(parseValue("floats", "[0.2, 0.2 0.005]")).toEqual({ value: [0.2, 0.2, 0.005] });
    expect(parseValue("ints", "1, 2.5")).toEqual({ error: "ints" });
    expect(parseValue("str", " gre ")).toEqual({ value: " gre " });
    expect(formatValue([64, 64, 1])).toBe("64, 64, 1");
    expect(formatValue(null)).toBe("");
  });

  it("compares lists by their entries", () => {
    expect(sameValue([1, 2], [1, 2])).toBe(true);
    expect(sameValue(undefined, null)).toBe(true);
    expect(sameValue(0.1, 0.2)).toBe(false);
  });
});

describe("floatRange and snap", () => {
  it("guesses a range from the default and widens it for a typed value", () => {
    expect(floatRange(0.22)).toEqual({ min: 0, max: 0.5, step: 0.002 });
    expect(floatRange(0.005)).toEqual({ min: 0, max: 0.01, step: 0.00005 });
    expect(floatRange(90)).toEqual({ min: 0, max: 200, step: 1 });
    expect(floatRange(0)).toEqual({ min: 0, max: 1, step: 0.005 });
    expect(floatRange(null)).toEqual({ min: 0, max: 1, step: 0.005 });
    expect(floatRange(-3)).toEqual({ min: -10, max: 10, step: 0.1 });
    expect(floatRange(0.22, 3)).toEqual({ min: 0, max: 10, step: 0.05 });
    expect(floatRange(0.22, 0.4)).toEqual({ min: 0, max: 0.5, step: 0.002 });
    expect(floatRange(0.22, -0.1)).toEqual({ min: -0.5, max: 0.5, step: 0.005 });
  });

  it("snaps to the step without float noise", () => {
    expect(snap(0.1 + 0.2, 0.002)).toBe(0.3);
    expect(snap(0.0050003, 0.00005)).toBe(0.005);
    expect(snap(87.6, 1)).toBe(88);
  });
});
