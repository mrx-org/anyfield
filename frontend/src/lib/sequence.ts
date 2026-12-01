// Helpers for the two kinds of sequence: one of a sequence source (a file at a URL
// or a module, and the function in it) or a file in the gateway's CAS.
import type { CasSequence, SequenceChoice, SequenceFile, StatePatch, UserFile } from "./types";

export const isCasSequence = (s: SequenceChoice): s is CasSequence => "sha256" in s;

/** The kind of a CAS sequence file from its name; null if it is none. */
export function casSeqType(name: string): CasSequence["type"] | null {
  const lower = name.toLowerCase();
  if (lower.endsWith(".seq")) return "seq";
  if (lower.endsWith(".py")) return "py";
  if (lower.endsWith(".ipynb")) return "ipynb";
  return null;
}

/** A CAS file as sequence (without function: a .py's is picked in the browser). */
export const casSequence = (f: Pick<UserFile, "sha256" | "name">): CasSequence | null => {
  const type = casSeqType(f.name);
  return type ? { sha256: f.sha256, type, name: f.name, func: null } : null;
};

/**
 * The state patch that makes `s` the sequence. A merge patch merges objects, so the
 * fields of the other kind are removed explicitly (null), and so is a function the
 * new one lacks.
 */
export const sequencePatch = (s: SequenceChoice): NonNullable<StatePatch["sequence"]> =>
  isCasSequence(s)
    ? { sha256: s.sha256, type: s.type, name: s.name, func: s.func ?? null, source: null, url: null }
    : { source: s.source, type: s.type, url: s.url, name: s.name, func: s.func ?? null, sha256: null };

/** The same sequence (file and function)? */
export function sameSequence(a: SequenceChoice | null | undefined, b: SequenceChoice | null | undefined): boolean {
  if (!a || !b) return !a && !b;
  const where = (s: SequenceChoice) => (isCasSequence(s) ? `cas:${s.sha256}` : `${s.source}|${s.url}`);
  return where(a) === where(b) && (a.func ?? null) === (b.func ?? null);
}

/** Where a sequence comes from, for display: its source, or "CAS · <hash>". */
export const sequenceSource = (s: SequenceChoice) => (isCasSequence(s) ? `CAS · ${s.sha256.slice(0, 12)}…` : s.source);

/** File and function, e.g. "gre_seq.py · seq_gre". */
export const sequenceLabel = (s: SequenceChoice) => (s.func ? `${s.name} · ${s.func}` : s.name);

/** How the sequence tools (select_sequence, get_sequence_params) name a sequence. */
export const sequenceArgs = (s: SequenceChoice): Record<string, string> => ({
  ...(isCasSequence(s) ? { sha256: s.sha256 } : { source: s.source }),
  name: s.name,
  ...(s.func ? { func: s.func } : {}),
});

/** The first paragraph of a docstring (the rest repeats the parameters). */
export const docSummary = (doc: string | null | undefined): string =>
  (doc ?? "").trim().split(/\n\s*\n/)[0].replace(/\s+/g, " ");

/** A parameter's default for display: JSON, but a number in short form. */
export const formatDefault = (v: unknown): string =>
  typeof v === "number" ? String(Number(v.toPrecision(6))) : typeof v === "string" ? v : JSON.stringify(v);

/** A notebook without sequence functions is one sequence; the gateway names it so. */
const NOTEBOOK_FUNC = "__notebook__";

/**
 * A node of a source's sequence tree. `seq` and `prot` can be chosen (`func` null: a
 * .seq file); `file` cannot: a file with several sequences, or one that cannot be read.
 */
export interface SeqNode {
  id: string;
  name: string;
  kind: "root" | "file" | "seq" | "prot";
  file?: SequenceFile;
  func?: string | null;
  children?: SeqNode[];
}

/** The tree value of a sequence of a source: file, and function if any. */
export const seqNodeId = (source: string, url: string, func?: string | null) =>
  func ? `${source}|${url}|${func}` : `${source}|${url}`;

/**
 * A source's files as a tree. A file with one sequence is one node "file / function";
 * with several, the file holds a node per function. A protocol hangs under the
 * sequence it calls, one without one is a sequence of its own. The search keeps the
 * shape (levels and names come from the whole file) and drops what does not match.
 */
export function sequenceTree(source: string, files: SequenceFile[], query = ""): SeqNode[] {
  const needle = query.trim().toLowerCase();
  const hit = (s: string) => !needle || s.toLowerCase().includes(needle);
  const nodes: SeqNode[] = [];
  for (const f of files) {
    const fileHit = hit(f.name);
    if (!f.functions.length) {
      const choosable = f.type === "seq" && !f.error;
      if (fileHit) nodes.push({ id: seqNodeId(source, f.url), name: f.name, kind: choosable ? "seq" : "file", file: f, func: null });
      continue;
    }
    const parentOf = f.protocols ?? {};
    const parent = (fn: string) => {
      const p = parentOf[fn];
      return p && p !== fn && f.functions.includes(p) && !parentOf[p] ? p : null;
    };
    const sequences = f.functions.filter((fn) => !parent(fn));
    const seqNode = (fn: string, name: string): SeqNode | null => {
      const all = f.functions.filter((p) => parent(p) === fn);
      const whole = fileHit || hit(fn);
      const shown = whole ? all : all.filter(hit);
      if (!whole && !shown.length) return null;
      return {
        id: seqNodeId(source, f.url, fn),
        name,
        kind: "seq",
        file: f,
        func: fn,
        children: shown.length
          ? shown.map((p) => ({ id: seqNodeId(source, f.url, p), name: p, kind: "prot" as const, file: f, func: p }))
          : undefined,
      };
    };
    if (sequences.length === 1) {
      const fn = sequences[0];
      const node = seqNode(fn, fn === NOTEBOOK_FUNC ? f.name : `${f.name} / ${fn}`);
      if (node) nodes.push(node);
      continue;
    }
    const children = sequences.map((fn) => seqNode(fn, fn)).filter((n): n is SeqNode => !!n);
    if (children.length) nodes.push({ id: seqNodeId(source, f.url), name: f.name, kind: "file", file: f, children });
  }
  return nodes;
}

/** The sequence a node stands for; null for a file (or one that cannot be read). */
export function nodeChoice(source: string, n: SeqNode): SequenceChoice | null {
  if ((n.kind !== "seq" && n.kind !== "prot") || !n.file || n.file.error) return null;
  return { source, type: n.file.type, url: n.file.url, name: n.file.name, func: n.func ?? null };
}

/** The first node that can be chosen, in the order shown. */
export function firstChoosable(nodes: SeqNode[]): SeqNode | null {
  for (const n of nodes) {
    if (n.kind === "seq" && !n.file?.error) return n;
    const below = n.children ? firstChoosable(n.children) : null;
    if (below) return below;
  }
  return null;
}

/** The values of all nodes with children (to unfold them). */
export function branchIds(nodes: SeqNode[]): string[] {
  return nodes.flatMap((n) => (n.children ? [n.id, ...branchIds(n.children)] : []));
}

/** The values of the nodes above `id`, outermost first; empty if it is not in the tree. */
export function ancestorIds(nodes: SeqNode[], id: string): string[] {
  for (const n of nodes) {
    if (n.id === id) return [];
    if (!n.children) continue;
    const below = ancestorIds(n.children, id);
    if (below.length || n.children.some((c) => c.id === id)) return [n.id, ...below];
  }
  return [];
}
