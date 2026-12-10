// Helpers for the two kinds of sequence: one of a sequence source (a file of the
// source, pinned, and the function in it) or a file in the gateway's CAS.
import type { CasSequence, SeqSource, SequenceChoice, SequenceFile, StatePatch, UserFile } from "./types";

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
 * The state patch that makes `s` the sequence, with its defaults. A merge patch merges
 * objects, so the fields of the other kind are removed explicitly (null), and so are a
 * function the new one lacks and the parameter values of the one before.
 */
export const sequencePatch = (s: SequenceChoice): NonNullable<StatePatch["sequence"]> =>
  isCasSequence(s)
    ? { sha256: s.sha256, type: s.type, name: s.name, func: s.func ?? null, params: null, source: null, pinned: null }
    : { source: s.source, pinned: s.pinned, type: s.type, name: s.name, func: s.func ?? null, params: null, sha256: null };

/** The same sequence (file and function)? */
export function sameSequence(a: SequenceChoice | null | undefined, b: SequenceChoice | null | undefined): boolean {
  if (!a || !b) return !a && !b;
  const where = (s: SequenceChoice) => (isCasSequence(s) ? `cas:${s.sha256}` : `${s.source}|${sourceKey(s.pinned)}|${s.name}`);
  return where(a) === where(b) && (a.func ?? null) === (b.func ?? null);
}

/** A source object as a string, for comparing (its keys in a fixed order). */
export const sourceKey = (s: SeqSource) => JSON.stringify([s.type, s.path, s.dependencies ?? [], s.python ?? "3.12"]);

/** Where a source is, for display: its path (a URL, a module, a hash). */
export const sourcePath = (s: SequenceChoice) => (isCasSequence(s) ? s.sha256 : s.pinned.path);

/** The CAS name of an edited copy of a source file (the extension tells its kind). */
export const editedName = (name: string) => (casSeqType(name) ? name : `${name}.py`);

/**
 * The function to choose in an edited copy of the file `name` of the source `source`:
 * the one chosen before if it was from that file and is still there, else the only
 * one; null leaves it to the user.
 */
export function editedFunc(functions: string[], previous: SequenceChoice | null, source: string, name: string): string | null {
  const before = previous && !isCasSequence(previous) && previous.source === source && previous.name === name ? previous.func : null;
  if (before && functions.includes(before)) return before;
  return functions.length === 1 ? functions[0] : null;
}

/** Where a sequence comes from, for display: its source, or "CAS · <hash>". */
export const sequenceSource = (s: SequenceChoice) => (isCasSequence(s) ? `CAS · ${s.sha256.slice(0, 12)}…` : s.source);

/** File and function, e.g. "gre_seq.py · seq_gre". */
export const sequenceLabel = (s: SequenceChoice) => (s.func ? `${s.name} · ${s.func}` : s.name);

/** How the sequence tools (select_sequence, get_sequence_params) name a sequence. */
export const sequenceArgs = (s: SequenceChoice): Record<string, unknown> => ({
  ...(isCasSequence(s) ? { sha256: s.sha256 } : { source: s.source, pinned: s.pinned }),
  name: s.name,
  ...(s.func ? { func: s.func } : {}),
});

/** A parameter's default for display: JSON, but a number in short form. */
export const formatDefault = (v: unknown): string =>
  typeof v === "number" ? String(Number(v.toPrecision(6))) : typeof v === "string" ? v : JSON.stringify(v);

/** A notebook without sequence functions is one sequence; the gateway names it so. */
export const NOTEBOOK_FUNC = "__notebook__";

/**
 * A node of a source's sequence tree. `seq` (a sequence without protocols) and `prot`
 * can be chosen; `group` (a sequence with protocols) cannot: its `default` protocol
 * is the sequence itself. A `file` only if it is a .seq file (a sequence itself),
 * never one that cannot be read.
 */
export interface SeqNode {
  id: string;
  name: string;
  kind: "root" | "file" | "seq" | "group" | "prot";
  file?: SequenceFile;
  func?: string | null;
  /** The sequence itself under its protocols, with its defaults. */
  isDefault?: boolean;
  children?: SeqNode[];
}

/** The tree value of a sequence of a source: file, and function if any. */
export const seqNodeId = (source: string, file: string, func?: string | null) =>
  func ? `${source}|${file}|${func}` : `${source}|${file}`;

/**
 * A source's files as a tree: each file holds a node per sequence function (a .seq
 * file has none; sources have none today). A protocol hangs under the sequence it calls, which then is a
 * group with its default protocol (the sequence itself, its node value) first; a
 * protocol without sequence is a sequence of its own. The search keeps the shape
 * (levels and names come from the whole file) and drops what does not match.
 */
export function sequenceTree(source: string, files: SequenceFile[], query = ""): SeqNode[] {
  const needle = query.trim().toLowerCase();
  const hit = (s: string) => !needle || s.toLowerCase().includes(needle);
  const nodes: SeqNode[] = [];
  for (const f of files) {
    const fileHit = hit(f.name);
    if (!f.functions.length) {
      if (fileHit) nodes.push({ id: seqNodeId(source, f.name), name: f.name, kind: "file", file: f, func: null });
      continue;
    }
    const parentOf = f.protocols ?? {};
    const parent = (fn: string) => {
      const p = parentOf[fn];
      return p && p !== fn && f.functions.includes(p) && !parentOf[p] ? p : null;
    };
    const sequences = f.functions.filter((fn) => !parent(fn));
    const seqNode = (fn: string): SeqNode | null => {
      const all = f.functions.filter((p) => parent(p) === fn);
      const whole = fileHit || hit(fn);
      const id = seqNodeId(source, f.name, fn);
      if (!all.length) return whole ? { id, name: fn, kind: "seq", file: f, func: fn } : null;
      const prot = (p: string): SeqNode => ({ id: seqNodeId(source, f.name, p), name: p, kind: "prot", file: f, func: p });
      const shown = whole ? all : all.filter(hit);
      if (!whole && !shown.length) return null;
      const def: SeqNode[] = whole ? [{ id, name: fn, kind: "prot", file: f, func: fn, isDefault: true }] : [];
      return { id: `${id}|protocols`, name: fn, kind: "group", file: f, func: fn, children: [...def, ...shown.map(prot)] };
    };
    const children = sequences.map(seqNode).filter((n): n is SeqNode => !!n);
    if (children.length) nodes.push({ id: seqNodeId(source, f.name), name: f.name, kind: "file", file: f, children });
  }
  return nodes;
}

/** A .seq file: a sequence itself, without functions. */
const isSeqFile = (n: SeqNode) => n.kind === "file" && n.file?.type === "seq" && !n.file.functions.length;

/** The sequence a node of the source `source` (pinned: `pinned`) stands for; null for a file with functions (or one that cannot be read). */
export function nodeChoice(source: string, pinned: SeqSource, n: SeqNode): SequenceChoice | null {
  if (!n.file || n.file.error || (n.kind !== "seq" && n.kind !== "prot" && !isSeqFile(n))) return null;
  return { source, pinned, type: n.file.type, name: n.file.name, func: n.func ?? null };
}

/** The first sequence that can be chosen (a default protocol is one, other protocols not), in the order shown. */
export function firstChoosable(nodes: SeqNode[]): SeqNode | null {
  for (const n of nodes) {
    if ((n.kind === "seq" || n.isDefault || isSeqFile(n)) && !n.file?.error) return n;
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
