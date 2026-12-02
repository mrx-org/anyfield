import { describe, expect, it } from "vitest";
import { applyPatch, DEFAULT_STATE } from "./state/patch";
import {
  ancestorIds,
  branchIds,
  casSequence,
  docSummary,
  editedFunc,
  editedName,
  firstChoosable,
  formatDefault,
  nodeChoice,
  sameSequence,
  sequenceArgs,
  sequencePatch,
  sequenceTree,
  type SeqNode,
} from "./sequence";
import type { SequenceFile, SourceSequence } from "./types";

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

describe("editedName and editedFunc", () => {
  it("names the copy and keeps the function chosen in the file", () => {
    expect(editedName("a.py")).toBe("a.py");
    expect(editedName("mrseq.sequences.epi2d_se")).toBe("mrseq.sequences.epi2d_se.py");
    expect(editedFunc(["seq_a", "seq_b"], source, source.url)).toBe("seq_a");
    expect(editedFunc(["seq_b"], source, source.url)).toBe("seq_b");
    expect(editedFunc(["seq_a", "seq_b"], source, "u/other.py")).toBeNull();
    expect(editedFunc(["seq_a", "seq_b"], null, source.url)).toBeNull();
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

describe("sequenceTree", () => {
  const file = (name: string, functions: string[], protocols?: Record<string, string | null>): SequenceFile => ({
    name,
    type: "py",
    url: `u/${name}`,
    functions,
    ...(protocols ? { protocols } : {}),
  });
  /** Names per level, children in brackets. */
  const shape = (nodes: SeqNode[]): unknown[] =>
    nodes.map((n) => (n.children ? { [`${n.kind}:${n.name}`]: shape(n.children) } : `${n.kind}:${n.name}`));

  it("puts the sequences under their file, also a single one", () => {
    expect(shape(sequenceTree("s", [file("gre.py", ["seq_gre"])]))).toEqual([{ "file:gre.py": ["seq:seq_gre"] }]);
  });

  it("puts a file with several sequences on two levels", () => {
    expect(shape(sequenceTree("s", [file("two.py", ["seq_a", "seq_b"])]))).toEqual([
      { "file:two.py": ["seq:seq_a", "seq:seq_b"] },
    ]);
  });

  it("makes a sequence with protocols a group, its default protocol first", () => {
    const tse = file("tse.py", ["seq_TSE_2D", "prot_TSE_2D_FLAIR", "prot_TSE_2D_asym_ex"], {
      prot_TSE_2D_FLAIR: "seq_TSE_2D",
      prot_TSE_2D_asym_ex: "seq_TSE_2D",
    });
    const nodes = sequenceTree("s", [tse]);
    expect(shape(nodes)).toEqual([
      { "file:tse.py": [{ "group:seq_TSE_2D": ["prot:seq_TSE_2D", "prot:prot_TSE_2D_FLAIR", "prot:prot_TSE_2D_asym_ex"] }] },
    ]);
    const group = nodes[0].children![0];
    const [def, flair] = group.children!;
    expect(nodeChoice("s", group)).toBeNull();
    expect(def.isDefault && def.id).toBe("s|u/tse.py|seq_TSE_2D");
    expect(nodeChoice("s", def)?.func).toBe("seq_TSE_2D");
    expect(flair.func).toBe("prot_TSE_2D_FLAIR");
    expect(firstChoosable(nodes)).toBe(def);
  });

  it("uses three levels for several sequences with protocols", () => {
    const f = file("mix.py", ["seq_a", "prot_a_x", "seq_b"], { prot_a_x: "seq_a" });
    expect(shape(sequenceTree("s", [f]))).toEqual([{ "file:mix.py": [{ "group:seq_a": ["prot:seq_a", "prot:prot_a_x"] }, "seq:seq_b"] }]);
  });

  it("treats a protocol without sequence as a sequence", () => {
    const f = file("p.py", ["seq_a", "prot_lost"], { prot_lost: null });
    expect(shape(sequenceTree("s", [f]))).toEqual([{ "file:p.py": ["seq:seq_a", "seq:prot_lost"] }]);
  });

  it("keeps a notebook under its file and a .seq file as a choosable file", () => {
    const nb = file("nb.ipynb", ["__notebook__"]);
    const seq: SequenceFile = { name: "x.seq", type: "seq", url: "u/x.seq", functions: [] };
    const broken: SequenceFile = { name: "bad.py", type: "py", url: "u/bad.py", functions: [], error: "SyntaxError" };
    const nodes = sequenceTree("s", [nb, seq, broken]);
    expect(shape(nodes)).toEqual([{ "file:nb.ipynb": ["seq:__notebook__"] }, "file:x.seq", "file:bad.py"]);
    expect(nodeChoice("s", nodes[1])).toEqual({ source: "s", type: "seq", url: "u/x.seq", name: "x.seq", func: null });
    expect(nodeChoice("s", nodes[2])).toBeNull();
    expect(firstChoosable(nodes.slice(1))).toBe(nodes[1]);
  });

  it("filters by name but keeps the levels", () => {
    const f = file("tse.py", ["seq_TSE_2D", "prot_TSE_2D_FLAIR", "prot_TSE_2D_asym_ex"], {
      prot_TSE_2D_FLAIR: "seq_TSE_2D",
      prot_TSE_2D_asym_ex: "seq_TSE_2D",
    });
    expect(shape(sequenceTree("s", [f, file("gre.py", ["seq_gre"])], "flair"))).toEqual([
      { "file:tse.py": [{ "group:seq_TSE_2D": ["prot:prot_TSE_2D_FLAIR"] }] },
    ]);
  });

  it("finds the first sequence and what a node chooses", () => {
    const broken: SequenceFile = { name: "bad.py", type: "py", url: "u/bad.py", functions: [], error: "x" };
    const nodes = sequenceTree("s", [broken, file("mix.py", ["seq_a", "prot_a_x", "seq_b"], { prot_a_x: "seq_a" })]);
    const first = firstChoosable(nodes)!;
    expect(first.func).toBe("seq_a");
    expect(nodeChoice("s", first)).toEqual({ source: "s", type: "py", url: "u/mix.py", name: "mix.py", func: "seq_a" });
    expect(nodeChoice("s", nodes[0])).toBeNull();
    expect(nodeChoice("s", nodes[1])).toBeNull();
    expect(firstChoosable([])).toBeNull();
  });

  it("finds branches and the way to a node", () => {
    const f = file("mix.py", ["seq_a", "prot_a_x", "seq_b"], { prot_a_x: "seq_a" });
    const nodes = sequenceTree("s", [f]);
    expect(branchIds(nodes)).toEqual(["s|u/mix.py", "s|u/mix.py|seq_a|protocols"]);
    expect(ancestorIds(nodes, "s|u/mix.py|prot_a_x")).toEqual(["s|u/mix.py", "s|u/mix.py|seq_a|protocols"]);
    expect(ancestorIds(nodes, "s|u/mix.py|seq_a")).toEqual(["s|u/mix.py", "s|u/mix.py|seq_a|protocols"]);
    expect(ancestorIds(nodes, "s|u/mix.py|seq_b")).toEqual(["s|u/mix.py"]);
    expect(ancestorIds(nodes, "s|nowhere")).toEqual([]);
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
