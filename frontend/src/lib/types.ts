export type Vec3 = [number, number, number];

export interface Fov {
  center_mm: Vec3;
  /** Rotation about x, then y, then z (degrees). */
  rotation_deg: Vec3;
  size_mm: Vec3;
}

/** A phantom of the BIfTI registry (the catalog). */
export interface CatalogPhantom {
  collection: string;
  /** Phantom file name, e.g. "subj04-3T-1mm.json". */
  name: string;
}

/** A phantom in the gateway's CAS: a bifti .zip. The hash is the permission. */
export interface CasPhantom {
  sha256: string;
  /** File name, for display only. */
  name: string;
}

export type PhantomChoice = CatalogPhantom | CasPhantom;

/** Kind of a sequence file: Pulseq .seq, Python file, notebook or Python package module. */
export type SeqType = "seq" | "py" | "ipynb" | "module";

/** A sequence of a sequence source: a file and, unless it is a .seq, the function in it. */
export interface SourceSequence {
  source: string;
  type: SeqType;
  /** Where the file lives: its URL, for a module its dotted path. */
  url: string;
  name: string;
  func?: string | null;
  /** Parameter values that differ from the function's defaults; missing: all defaults. */
  params?: Record<string, unknown>;
}

/** A sequence file in the gateway's CAS. The hash is the permission. */
export interface CasSequence {
  sha256: string;
  type: SeqType;
  name: string;
  func?: string | null;
  params?: Record<string, unknown>;
}

export type SequenceChoice = SourceSequence | CasSequence;

/** A sequence source (`list_sequence_sources`): a folder, a single file or a Python package. */
export interface SequenceSource {
  source: string;
  type: "folder" | "file" | "module";
  /** URL or module path. */
  origin: string;
  description?: string;
}

/** A file of a sequence source (`list_sequences`) with its sequence functions. */
export interface SequenceFile {
  name: string;
  type: SeqType;
  url: string;
  /** None for a .seq file (it is a sequence itself). Protocols included, in file order. */
  functions: string[];
  /** The protocols among `functions` (prot_*: other defaults, calling a sequence
   * function): the sequence function each one calls, null if none of the file. */
  protocols?: Record<string, string | null>;
  /** Docstring per function, as Markdown (functions without one are left out). */
  docs?: Record<string, string>;
  /** Set if the gateway could not read the file. */
  error?: string;
}

/** The sequence functions of a .py or .ipynb file in the CAS (`list_sequences` with sha256). */
/** The source text of a sequence file of a source (`get_sequence_code`). */
export interface SequenceCode {
  name: string;
  type: SequenceFile["type"];
  url: string;
  /** The file; a notebook's JSON. */
  text: string;
  /** A notebook's code cells as one Python script. */
  script?: string;
}

export interface CasSequenceFunctions {
  functions: string[];
  /** Docstring per function, as Markdown. */
  docs?: Record<string, string>;
}

/** A parameter of a sequence function. Type "unknown": the default is no plain value. */
export interface SequenceParam {
  name: string;
  type: string;
  default: unknown;
  /** Markdown (inline): from the docstring, or the comment after the parameter. */
  doc?: string | null;
  /** The type the docstring gives it, as written ("tuple of float"); only text. */
  doc_type?: string;
}

/** The properties of a sequence (`get_sequence_params`); a .seq file has none. */
export interface SequenceParams {
  sequence: SequenceChoice;
  /** The function's docstring as Markdown; null for a .seq file. */
  doc: string | null;
  /** Its first paragraph, on one line. */
  summary: string | null;
  params: SequenceParam[];
}

/** A file of the user in the gateway's storage (`list_user_files`). */
export interface UserFile {
  sha256: string;
  name: string;
  type: string | null;
  size: number | null;
  uploaded_at: string | null;
  /** Download link (no login needed: the hash is the permission). */
  url: string;
}

/** A tab of the workspace: one tool (its name without `open_`) with its display options. */
export interface Panel {
  id: string;
  tool: string;
  options?: Record<string, unknown>;
}

/** An area of the workspace with tabs; `active`: index of the tab in front. */
export interface Stack {
  tabs: Panel[];
  active?: number;
}

/** Areas side by side (row) or one above the other (column); sizes are fractions. */
export interface Split {
  split: "row" | "column";
  children: LayoutNode[];
  sizes?: number[];
}

export type LayoutNode = Split | Stack;

/** The workspace (state field `layout`); `root` null or missing: empty. */
export interface Layout {
  root?: LayoutNode | null;
}

/** Plane of a viewer: transversal, coronal, sagittal or a 3D rendering. Per viewer, not in the state. */
export type Plane = "tra" | "cor" | "sag" | "3d";

/** How the viewers show the phantom (each viewer picks its plane itself). */
export interface View {
  property: string;
}

/** A session's state: the user's choices only, no data. `phantom: null` is the default phantom. */
export interface State {
  phantom: PhantomChoice | null;
  /** The phantom's tissues that are viewed (and later simulated); null or missing: all. */
  tissues?: string[] | null;
  view: View;
  fov: Fov;
  /** Resolution (x, y, z) of the planned scan. */
  matrix: Vec3;
  /** Chosen sequence; null or missing: none yet. */
  sequence?: SequenceChoice | null;
  /** Tools of the workspace and their arrangement; null or missing: the default. */
  layout?: Layout | null;
}

/** JSON Merge Patch (RFC 7386) of a State: objects merge, null removes, the rest replaces. */
export type StatePatch = {
  /** Merge patch: give `null` for the field of the other kind of phantom. */
  phantom?: { collection?: string | null; name?: string; sha256?: string | null } | null;
  /** null: all tissues. */
  tissues?: string[] | null;
  view?: Partial<View>;
  fov?: Partial<Fov>;
  matrix?: Vec3;
  /** Merge patch: give `null` for the fields of the other kind of sequence. */
  sequence?: {
    source?: string | null;
    url?: string | null;
    sha256?: string | null;
    type?: SeqType;
    name?: string;
    func?: string | null;
    /** Per parameter: its value, or null back to the default. */
    params?: Record<string, unknown> | null;
  } | null;
  /** Merge patch: `layoutPatch` nulls the fields of the other kind of root node. */
  layout?: { root?: Record<string, unknown> | null } | null;
};

/** A session: a named pointer (`head`) into its project's history, with the state there. */
export interface Session {
  key: string;
  name: string;
  /** Its marker colour in the history. */
  color: string;
  project: { id: string; name?: string };
  /** Hash of the state it is at. */
  head: string;
  rev: number;
  updated_at: number;
  state: State;
  web_url: string;
}

export interface PhantomProperty {
  key: string;
  label: string;
  unit: string;
  /** 2nd and 98th percentile inside the phantom, for windowing. */
  range: [number, number] | null;
  /** NIfTI (gzip) at the gateway, loads without login. */
  url: string;
}

/** Display maps of a phantom (`get_phantom_maps`, from the MRX gateway): data, never stored in the state. */
export interface PhantomMaps {
  /** The phantom shown; for `phantom: null` in the state the default one. */
  phantom: PhantomChoice;
  /** True if `phantom` is the default (the state has `phantom: null`). */
  default: boolean;
  shape: Vec3;
  spacing_mm: Vec3;
  /** Voxel-to-world affine (upper 3 rows) of the maps. */
  affine: [number[], number[], number[]];
  /** Integer factor the grid was coarsened by (1: not at all). */
  coarsening: number;
  /** The tissues combined into these maps. */
  tissues?: string[] | null;
  properties: PhantomProperty[];
}

/** The planned scan grid to reslice the maps onto. */
export interface ScanGrid {
  fov: Fov;
  matrix: Vec3;
}

/** A collection of the BIfTI registry (from the gateway's `bifti_list_collections`). */
export interface PhantomCollection {
  collection: string;
  description: string;
  phantom_count: number;
}

/** A registry phantoms list: file names and nested groups. */
export type PhantomTree = Array<string | { group: string; default?: string; phantoms: PhantomTree }>;

/** A session as its project lists it. */
export interface SessionSummary {
  key: string;
  name: string;
  color: string;
  updated_at: number;
  web_url: string;
}

/** A project with its sessions (`list_projects`, `list_sessions`). */
export interface ProjectSummary {
  id: string;
  name: string;
  updated_at: number;
  sessions: SessionSummary[];
}

/** A state in a project's history: what changed (keys), by whom, when. */
export interface HistoryState {
  hash: string;
  parent: string | null;
  change: string[];
  actor: string;
  time: number;
}

/** The history of a session's project (`get_history`), newest first. */
export interface History {
  project: { id: string; name: string };
  session: string;
  head: string;
  states: HistoryState[];
  total: number;
  leaves: string[];
  sessions: { key: string; name: string; color: string; head: string }[];
}

export interface FovChange {
  rev: number;
  fov: Fov;
  summary: string;
}

/** A gateway call made for a tool call, in the log. */
export interface LogGatewayCall {
  tool: string;
  args: Record<string, unknown>;
  ms: number;
  error?: string;
}

/** An entry of a session's log (`get_session_log`): a tool call or an event the UI reported. */
export interface LogEntry {
  id: string;
  kind: "call" | "event";
  /** Seconds since the epoch; `end` of the last one when `count` > 1. */
  time: number;
  end?: number;
  session: string;
  actor: string;
  /** The anyfield app or tool that called, and its page or app instance. */
  app?: string;
  instance?: string;
  /** The same call repeated within seconds. */
  count?: number;
  // A call
  tool?: string;
  args?: Record<string, unknown>;
  ms?: number;
  rev?: number;
  change?: string[];
  node?: string;
  new_session?: string;
  gateway?: LogGatewayCall[];
  gateway_more?: number;
  error?: string;
  stack?: string;
  // An event
  event?: LogEvent;
  message?: string;
  detail?: unknown;
}

export type LogEvent = "error" | "warning" | "info" | "action";

/** An answer of `get_session_log`: oldest first; `cursor` for what comes next, `older` to page back. */
export interface SessionLog {
  entries: LogEntry[];
  cursor: string | null;
  older: number | null;
}

export interface SessionLogQuery {
  cursor?: string;
  before?: number;
  limit?: number;
  all_sessions?: boolean;
  errors_only?: boolean;
}
