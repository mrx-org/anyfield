import { describe, expect, it } from "vitest";
import { applyPatch, DEFAULT_STATE } from "./state/patch";
import { casSequence, docSummary, formatDefault, sameSequence, sequenceArgs, sequencePatch } from "./sequence";
import type { SourceSequence } from "./types";

const source: SourceSequence = { source: "anyseq", type: "py", url: "https://x.invalid/a.py", name: "a.py", func: "seq_a" };

describe("sequencePatch", () => {
  it("switches between the kinds of sequence", () => {
    const withSource = applyPatch(DEFAULT_STATE, { sequence: sequencePatch(source) });
    expect(withSource.sequence).toEqual(source);
    const cas = casSequence({ sha256: "a".repeat(64), name: "my.seq" })!;
    const withCas = applyPatch(withSource, { sequence: sequencePatch(cas) });
    expect(withCas.sequence).toEqual({ sha256: "a".repeat(64), type: "seq", name: "my.seq" });
  });
});

describe("casSequence", () => {
  it("takes only sequence files", () => {
    expect(casSequence({ sha256: "b", name: "x.ipynb" })?.type).toBe("ipynb");
    expect(casSequence({ sha256: "b", name: "x.zip" })).toBeNull();
  });
});

describe("sameSequence", () => {
  it("compares file and function", () => {
    expect(sameSequence(source, { ...source })).toBe(true);
    expect(sameSequence(source, { ...source, func: "seq_b" })).toBe(false);
    expect(sameSequence(null, undefined)).toBe(true);
  });
});

describe("sequenceArgs", () => {
  it("names a sequence for the tools", () => {
    expect(sequenceArgs(source)).toEqual({ source: "anyseq", name: "a.py", func: "seq_a" });
    expect(sequenceArgs({ sha256: "c", type: "seq", name: "x.seq", func: null })).toEqual({ sha256: "c", name: "x.seq" });
  });
});

describe("docSummary and formatDefault", () => {
  it("keep a docstring's first paragraph and short numbers", () => {
    expect(docSummary("Create a GRE\n  sequence.\n\nParameters\n----")).toBe("Create a GRE sequence.");
    expect(docSummary(null)).toBe("");
    expect(formatDefault(0.30000000000000004)).toBe("0.3");
    expect(formatDefault([0.22, 0.22, 0.008])).toBe("[0.22,0.22,0.008]");
    expect(formatDefault("gre.seq")).toBe("gre.seq");
  });
});
