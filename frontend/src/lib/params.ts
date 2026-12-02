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
