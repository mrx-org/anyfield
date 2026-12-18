import type { CatalogPhantom, State, StatePatch } from "../types";

/** The fields every mode of the state's unions told apart by `mode` has besides it. */
const MODE_COMMON = ["name"];

/** RFC 7386 JSON Merge Patch: objects merge, null removes, the rest replaces. As on the
 * server, a patch with another `mode` (fov, scanner configuration, its foc and grid)
 * drops the old mode's fields (but `MODE_COMMON`) instead of merging into them. */
export function mergePatch<T>(target: T, patch: unknown): T {
  if (!isObject(patch)) return patch as T;
  const out: Record<string, unknown> = !isObject(target)
    ? {}
    : "mode" in patch && target.mode !== patch.mode
      ? Object.fromEntries(Object.entries(target).filter(([k]) => MODE_COMMON.includes(k)))
      : { ...target };
  for (const [k, v] of Object.entries(patch)) {
    if (v === null) delete out[k];
    else if (v !== undefined) out[k] = mergePatch(out[k], v);
  }
  return out as T;
}

/**
 * One merge patch with the effect of `first`, then `second`. Unlike `mergePatch`
 * it keeps the `null`s: they still have to remove fields on the server.
 */
export function composePatch<T>(first: T, second: unknown): T {
  if (!isObject(second)) return second as T;
  const out: Record<string, unknown> = isObject(first) ? { ...first } : {};
  for (const [k, v] of Object.entries(second)) {
    if (v === null) out[k] = null;
    else if (v !== undefined) {
      // After a removal (null) the object goes as it is. It then merges onto the server's
      // field instead of replacing it, so it must null what it removes (phantomPatch does).
      const before = out[k];
      out[k] = before === null && typeof v === "object" && !Array.isArray(v) ? v : composePatch(before, v);
    }
  }
  return out as T;
}

/** A state with a patch applied; a removed phantom is the default (null). */
export function applyPatch(state: State, patch: StatePatch): State {
  const next = mergePatch(state, patch);
  return {
    ...next,
    phantom: next.phantom ?? null,
    tissues: next.tissues ?? null,
    sources: next.sources ?? null,
    sequence: next.sequence ?? null,
    scanner: next.scanner ?? DEFAULT_STATE.scanner,
    measurements: next.measurements ?? [],
  };
}

export const DEFAULT_STATE: State = {
  phantom: null,
  tissues: null,
  view: { property: "density" },
  fov: { mode: "relative", transform: { position_mm: [0, 0, 0], rotation_deg: [0, 0, 0], scale: 1 } },
  matrix: [128, 128, 1],
  sources: null,
  sequence: null,
  scanner: {
    config: { name: "Simulation", mode: "simulate", foc: { mode: "foe", foe_fraction: 0.95 }, grid: { mode: "full" } },
    configs: {
      "Dry-Run": { mode: "dry_run" },
      Simulation: { mode: "simulate", foc: { mode: "foe", foe_fraction: 0.95 }, grid: { mode: "full" } },
    },
  },
  measurements: [],
  niftis: [],
};

/** What `phantom: null` stands for (the backend's `DEFAULT_PHANTOM`). */
export const DEFAULT_PHANTOM: CatalogPhantom = { collection: "endres-brainweb-002", name: "subj04-3T-1mm.json" };

const isObject = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === "object" && !Array.isArray(v);

/** The merge patch that replaces a value of the state's unions told apart by `mode`
 * (fov, a scanner configuration's foc and grid) with another, also of another mode:
 * it nulls the fields of the old one that the new one lacks. */
export const replacePatch = (from: object, to: object): Record<string, unknown> =>
  diffPatch(from as Record<string, unknown>, to as Record<string, unknown>);

/**
 * The merge patch that turns `from` into `to`: changed values (arrays whole), `null`
 * for fields `to` lacks (removed: back to their default), nothing for equal ones.
 * Both must be objects.
 */
export function diffPatch(from: Record<string, unknown>, to: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of Object.keys(from)) if (!(k in to) && from[k] !== null) out[k] = null;
  for (const [k, v] of Object.entries(to)) {
    const before = from[k];
    if (isObject(before) && isObject(v)) {
      const d = diffPatch(before, v);
      if (Object.keys(d).length) out[k] = d;
    } else if (JSON.stringify(before) !== JSON.stringify(v)) {
      // An object over something else goes whole; null over a value removes it
      out[k] = v;
    }
  }
  return out;
}
