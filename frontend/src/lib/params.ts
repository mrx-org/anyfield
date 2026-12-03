// Parameter inputs of the protocol tool: which input a parameter gets (from its type
// and default, get_sequence_params), reading a value from it and showing one. A list
// is shown as numbers separated by commas; it holds integers if its default does
// (JSON tells 1.0 from 1 only in the source text).
import type { SequenceParam } from "./types";

export type ParamInput = "int" | "float" | "bool" | "str" | "ints" | "floats";

const isNumberList = (v: unknown): v is number[] => Array.isArray(v) && v.every((x) => typeof x === "number");

/** The input for a parameter; null: it can only stay at its default (no plain value, a nested list). */
export function paramInput(p: SequenceParam): ParamInput | null {
  switch (p.type) {
    case "int":
    case "float":
    case "bool":
    case "str":
      return p.type;
    case "list":
    case "ndarray":
      if (p.default == null) return "floats";
      if (!isNumberList(p.default)) return null;
      return p.default.every(Number.isInteger) ? "ints" : "floats";
    default:
      return null;
  }
}

/** A value as the input's text. */
export function formatValue(v: unknown): string {
  if (v == null) return "";
  if (isNumberList(v)) return v.join(", ");
  return String(v);
}

/**
 * The value an input's text stands for: `{ value }` (undefined: empty, back to the
 * default) or `{ error }` (the input) for text that is none.
 */
export function parseValue(input: ParamInput, text: string): { value: unknown } | { error: ParamInput } {
  const t = text.trim();
  if (input === "str") return { value: text };
  if (!t) return { value: undefined };
  const number = (s: string, int: boolean) => {
    const n = Number(s);
    return Number.isFinite(n) && (!int || Number.isInteger(n)) ? n : null;
  };
  switch (input) {
    case "int":
    case "float": {
      const n = number(t, input === "int");
      return n === null ? { error: input } : { value: n };
    }
    case "ints":
    case "floats": {
      const parts = t.replace(/^\[|\]$/g, "").split(/[\s,;]+/).filter(Boolean);
      const ns = parts.map((s) => number(s, input === "ints"));
      return ns.some((n) => n === null) ? { error: input } : { value: ns };
    }
    default:
      return { error: input };
  }
}

/** Equal values (a list by its entries). */
export const sameValue = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** The candidates 1, 2, 5, 10 × 10ⁿ around `x`, without float noise (5 × 1e-5 ≠ 0.00005). */
function nice(x: number, factors: number[]): number[] {
  const e = 10 ** Math.floor(Math.log10(x));
  return factors.map((f) => Number((f * e).toPrecision(12)));
}

/** The smallest of 1, 2, 5 × 10ⁿ that is at least `x` (> 0). */
function niceAbove(x: number): number {
  return nice(x, [1, 2, 5, 10]).find((n) => n >= x * (1 - 1e-12))!;
}

/** The largest of 1, 2, 5 × 10ⁿ that is at most `x` (> 0). */
function niceBelow(x: number): number {
  return nice(x, [5, 2, 1]).find((n) => n <= x * (1 + 1e-12))!;
}

/**
 * A slider range for a float from its default: 0 to a round number at least twice
 * the default (from minus that for a negative one; 0 to 1 for 0), in about 200
 * steps. A value outside (typed in) widens it so that it fits.
 */
export function floatRange(def: number | null | undefined, value?: number | null): { min: number; max: number; step: number } {
  const range = (reach: number, negative: boolean) => {
    const max = reach ? niceAbove(2 * reach) : 1;
    const min = negative ? -max : 0;
    return { min, max, step: niceBelow((max - min) / 200) };
  };
  const d = def ?? 0;
  const r = range(Math.abs(d), d < 0);
  if (value == null || !Number.isFinite(value) || (value >= r.min && value <= r.max)) return r;
  return range(Math.max(Math.abs(d), Math.abs(value)), d < 0 || value < 0);
}

/** `v` on the grid of `step`, without float noise (0.30000000000000004). */
export function snap(v: number, step: number): number {
  const decimals = Math.max(0, -Math.floor(Math.log10(step)));
  return Number((Math.round(v / step) * step).toFixed(decimals));
}
