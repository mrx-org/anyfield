// Scanner configurations (state field `scanner`) and measurements, for the scanner
// tools: which saved configuration is chosen, the patches that choose, save and
// delete one, the patch that takes a measurement's protocol over, and what of a
// measurement can be downloaded. Pure: no I/O. The backend's rules are in
// backend/src/anyfield/scanner.py and measurements.py.
import { diffPatch } from "./state/patch";
import type { FileRef, Foc, JobProgress, MeasuredProtocol, Measurement, Scanner, SimGrid, State, StatePatch } from "./types";

export type ScanMode = Scanner["config"]["mode"];
export type ScannerConfig = Scanner["config"];
export type ScannerSettings = Scanner["configs"][string];
export type MeasurementStatus = Measurement["status"];

/** Every mode, in the order the UI lists them. */
export const MODES: ScanMode[] = ["dry_run", "simulate", "mrzero", "seq_check", "measure"];
/** Modes that are shown but cannot be chosen yet. */
export const PLANNED: ReadonlySet<ScanMode> = new Set(["mrzero", "seq_check"]);
/** Modes the gateway's `measure` pipeline runs. */
export const RUNNABLE: ReadonlySet<ScanMode> = new Set(["dry_run", "simulate", "measure"]);
/** Where a scan job (mode measure) can be while it runs, in this order (the gateway's `measure_result`). */
export const JOB_STATUSES = ["queued", "downloading", "ready", "scheduled", "measuring", "converting", "uploading"] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];
/** The stages of a dry run's or a simulation's job (backend runner.py), in this order;
 * `starting`: run_measurement has not answered yet (only in the UI). */
export const JOB_STAGES = ["starting", "preparing", "building", "submitting", "simulating", "reconstructing"] as const;
export type JobStage = (typeof JOB_STAGES)[number];

/** Why a configuration cannot run: its mode is planned, or a scanner measurement has no
 * token. null: it can. */
export function runBlocker(config: ScannerConfig): "planned" | "no_token" | null {
  if (!RUNNABLE.has(config.mode)) return "planned";
  if (config.mode === "measure" && !config.token) return "no_token";
  return null;
}

/** The tool that shows a reconstruction (options `url`, `title`). */
export const RECO_TOOL = "nifti_viewer";

/** A configuration or its settings as a plain object (for merge patches). */
export const asRecord = (x: object): Record<string, unknown> => x as unknown as Record<string, unknown>;

/** A configuration's settings: without its name. */
export function settingsOf(config: ScannerConfig): ScannerSettings {
  const { name: _, ...settings } = config;
  return settings as ScannerSettings;
}

const canonical = (v: unknown): string =>
  JSON.stringify(v, (_, x) =>
    x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => a.localeCompare(b))) : x,
  );

/** Same settings (key order does not matter). */
export const sameSettings = (a: unknown, b: unknown): boolean => canonical(a) === canonical(b);

/** The name of the saved configuration that is chosen: `configs[config.name]` has the
 * active configuration's settings. null: the active one is an unsaved change. */
export function selectedConfig(scanner: Scanner): string | null {
  const saved = scanner.configs[scanner.config.name];
  return saved !== undefined && sameSettings(saved, settingsOf(scanner.config)) ? scanner.config.name : null;
}

/** The patch that makes `config` the active configuration (fields it lacks removed). */
export function configPatch(scanner: Scanner, config: ScannerConfig): StatePatch {
  return { scanner: { config: diffPatch(asRecord(scanner.config), asRecord(config)) } };
}

/** The patch that makes the saved configuration `name` the active one. */
export function choosePatch(scanner: Scanner, name: string): StatePatch {
  const saved = scanner.configs[name];
  return saved ? configPatch(scanner, { name, ...saved } as ScannerConfig) : {};
}

/** The patch that saves the active configuration under its name (overwriting one of that name). */
export function savePatch(scanner: Scanner): StatePatch {
  const name = scanner.config.name;
  const settings = settingsOf(scanner.config);
  const before = scanner.configs[name];
  return { scanner: { configs: { [name]: before ? diffPatch(asRecord(before), asRecord(settings)) : asRecord(settings) } } };
}

/** The patch that deletes the saved configuration `name` (the active one stays). */
export const deletePatch = (name: string): StatePatch => ({ scanner: { configs: { [name]: null } } });

/** The settings a mode starts with. */
export const newSettings = (mode: ScanMode): ScannerSettings =>
  (mode === "measure"
    ? { mode, scanner: "", token: "" }
    : mode === "simulate"
      ? { mode, foc: structuredClone(DEFAULT_FOC.foe), grid: structuredClone(DEFAULT_GRID.full) }
      : { mode }) as ScannerSettings;

/** What each Field of Crop mode starts with (as the server's defaults). */
export const DEFAULT_FOC: { [K in Foc["mode"]]: Extract<Foc, { mode: K }> } = {
  foe: { mode: "foe", foe_fraction: 0.95 },
  fov: { mode: "fov", factor: [1, 1, 1] },
  user: { mode: "user", box: { center_mm: [0, 0, 0], rotation_deg: [0, 0, 0], size_mm: [200, 200, 100] } },
};

/** What each simulation grid mode starts with (as the server's defaults). */
export const DEFAULT_GRID: { [K in SimGrid["mode"]]: Extract<SimGrid, { mode: K }> } = {
  full: { mode: "full" },
  user: { mode: "user", matrix: [64, 64, 8] },
  sequence: { mode: "sequence" },
};

/** Why `name` (trimmed) cannot be added as a new saved configuration: it is empty, or
 * one of that name exists. null: it can. */
export function addBlocker(scanner: Scanner, name: string): "empty" | "exists" | null {
  const trimmed = name.trim();
  if (!trimmed) return "empty";
  return trimmed in scanner.configs ? "exists" : null;
}

/** The patch that saves the active configuration's settings under the new name `name`
 * (trimmed) and makes that the active one. Check `addBlocker` first. */
export function addPatch(scanner: Scanner, name: string): StatePatch {
  const trimmed = name.trim();
  return { scanner: { config: { name: trimmed }, configs: { [trimmed]: asRecord(settingsOf(scanner.config)) } } };
}

const PROTOCOL_FIELDS = ["phantom", "tissues", "fov", "matrix", "sequence"] as const;

/** The patch that puts a measurement's protocol (apply_measurement_protocol) onto
 * `state`: its choices and its configuration in place of the state's. */
export function protocolPatch(state: State, protocol: MeasuredProtocol): StatePatch {
  const from: Record<string, unknown> = { scanner: { config: state.scanner.config } };
  const to: Record<string, unknown> = { scanner: { config: protocol.config } };
  for (const k of PROTOCOL_FIELDS) {
    from[k] = state[k];
    to[k] = protocol[k];
  }
  return diffPatch(from, to) as StatePatch;
}

export type DownloadKind = "seq" | "py" | "npy" | "nii";

/** What of a measurement can be downloaded, in this order: the protocol (.py), its
 * sequence (.seq), the raw signal (.npy) and the image's magnitude (.nii.gz). Only what
 * is there. */
export function downloads(m: Measurement): { kind: DownloadKind; file: FileRef }[] {
  const roles: [DownloadKind, string][] = [
    ["py", "protocol"],
    ["seq", "seq"],
    ["npy", "signal"],
    ["nii", "reco_magnitude"],
  ];
  return roles.flatMap(([kind, role]) => (m.files[role]?.url ? [{ kind, file: m.files[role] }] : []));
}

/** Measurements in the order the UI lists them: newest first. */
export const newestFirst = (ms: Measurement[]): Measurement[] => [...ms].sort((a, b) => b.started_at - a.started_at);

/** What the scanner tells the chat about its measurements (without a session); with
 * where the scan jobs of running ones are (`progress` by id, list_measurements). */
export function measurementsSummary(ms: Measurement[], progress: Record<string, JobProgress> = {}): string {
  if (!ms.length) return "No measurements yet.";
  const line = (m: Measurement) => {
    const files = Object.entries(m.files)
      .map(([role, f]) => `${role} ${f.file_name} (${f.url})`)
      .join(", ");
    const job = m.status === "running" ? progress[m.id] : undefined;
    const where = job ? `${m.job ? "scan job: " : ""}${job.status}${job.message ? `, ${job.message}` : ""}` : "";
    const status = job ? `${m.status} (${where})` : m.pending.length ? `${m.status} (coming: ${m.pending.join(", ")})` : m.status;
    const detail = m.error ? `: ${m.error}` : files ? `: ${files}` : "";
    return `- ${m.id} (${m.config}, ${m.mode}) ${status}${detail}`;
  };
  return `Measurements of the scanner app, newest first:\n${newestFirst(ms).map(line).join("\n")}`;
}
