import { describe, expect, it } from "vitest";
import { minimalChange } from "./textdiff";

const apply = (s: string, c: ReturnType<typeof minimalChange>) => s.slice(0, c.from) + c.insert + s.slice(c.to);

describe("minimalChange", () => {
  it("replaces only what differs", () => {
    expect(minimalChange('{"a": 1, "b": 2}', '{"a": 1, "b": 3}')).toEqual({ from: 14, to: 15, insert: "3" });
    expect(minimalChange("abc", "abc")).toEqual({ from: 3, to: 3, insert: "" });
    expect(minimalChange("aa", "aaa")).toEqual({ from: 2, to: 2, insert: "a" });
  });

  it("always gives the new text", () => {
    for (const [a, b] of [["", "x"], ["x", ""], ["abcabc", "abc"], ["line1\nline2", "line0\nline1\nline2"]]) {
      expect(apply(a, minimalChange(a, b))).toBe(b);
    }
  });
});
