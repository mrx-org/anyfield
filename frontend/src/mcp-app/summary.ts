import { isCas } from "../lib/phantom";
import { isCasSequence } from "../lib/sequence";
import type { PhantomChoice, SequenceChoice, State, Vec3 } from "../lib/types";

const v = (x: Vec3) => `(${x.map((n) => Math.round(n * 10) / 10).join(", ")})`;

const describe = (p: PhantomChoice | null) =>
  !p
    ? "the default phantom (subj04-3T-1mm.json, collection endres-brainweb-002)"
    : isCas(p)
      ? `${p.name} (in the CAS, sha256 ${p.sha256})`
      : `${p.name} (collection ${p.collection})`;

/** What the phantom browser hands back to the chat. */
export function phantomSummary(s: State): string {
  const name = describe(s.phantom);
  return `Chosen phantom: ${name}.`;
}

/** What the NIfTI viewer hands back to the chat: the NIfTI of its `url`, else the phantom. */
export function niftiViewerSummary(s: State, options: Record<string, unknown> = {}): string {
  if (typeof options.url === "string") return `NIfTI viewer: ${options.title ?? "NIfTI"} (${options.url}).`;
  const name = describe(s.phantom);
  const tissues = s.tissues?.length ? `tissues ${s.tissues.join(", ")}` : "all tissues";
  return `NIfTI viewer, phantom ${name}: property ${s.view.property}, ${tissues}.`;
}

/** What the FOV planner hands back to the chat. */
export function fovSummary(s: State): string {
  const f = s.fov;
  const placed =
    f.mode === "absolute"
      ? `absolute box: center ${v(f.box.center_mm)} mm, rotation ${v(f.box.rotation_deg)}°, size ${v(f.box.size_mm)} mm`
      : `relative to the sequence's own: shift ${v(f.transform.position_mm)} mm, rotation ${v(f.transform.rotation_deg)}°, scale ${f.transform.scale}`;
  return `Planned FOV, ${placed}; reconstruction matrix ${s.matrix.join("×")}.`;
}

/** What the session editor hands back to the chat (only without a session). */
export function stateSummary(s: State): string {
  return `Edited state: ${JSON.stringify(s)}`;
}

const describeSequence = (q: SequenceChoice) => {
  const func = q.func ? `function ${q.func} in ` : "";
  const where = isCasSequence(q) ? `in the CAS, sha256 ${q.sha256}` : `source ${q.source}, pinned ${JSON.stringify(q.pinned)}`;
  return `${func}${q.name} (${q.type}, ${where})`;
};

/** What the sequence browser hands back to the chat. */
export function sequenceSummary(s: State): string {
  return s.sequence ? `Chosen sequence: ${describeSequence(s.sequence)}.` : "No sequence chosen.";
}

/** What the protocol hands back to the chat: the sequence and the values that differ from its defaults. */
export function protocolSummary(s: State): string {
  if (!s.sequence) return "Protocol: no sequence chosen.";
  const params = s.sequence.params ?? {};
  const set = Object.keys(params).length ? ` with ${JSON.stringify(params)}` : " with its defaults";
  return `Protocol of ${describeSequence(s.sequence)}${set}.`;
}

/** What the workspace hands back to the chat: its state, and the arrangement it shows
 * (the one it was opened with, then the user's changes). */
export function workspaceSummary(s: State, options: Record<string, unknown> = {}): string {
  const arrangement = "layout" in options ? options.layout : null;
  return `Workspace: ${JSON.stringify(s)} Arrangement: ${JSON.stringify(arrangement)}.`;
}

/** What the scanner configuration hands back to the chat: the active configuration
 * (without the token) and the saved ones. */
export function scannerConfigSummary(s: State): string {
  const { token, ...active } = s.scanner.config as unknown as { token?: string } & Record<string, unknown>;
  const shown = token ? { ...active, token: "***" } : active;
  return `Scanner configuration: active ${JSON.stringify(shown)}; saved: ${Object.keys(s.scanner.configs).join(", ") || "none"}.`;
}
