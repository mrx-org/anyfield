// Types of the backend's models are generated (`pnpm gen`, src/lib/generated/backend.ts);
// this file names them as the frontend uses them and adds the rest (gateway data, log).
import type * as gen from "./generated/backend";

export type {
  AbsoluteFov,
  AppliedProtocol,
  CasPhantom,
  EncodedFovView,
  FileRef,
  FocFoe,
  FocFov,
  FocUser,
  FoeView,
  Fov,
  FovChange,
  FovTransform,
  GridFull,
  GridSequence,
  GridUser,
  RelativeFov,
  SequenceGeometryView,
  SimulateConfig,
  History,
  HistoryState,
  JobProgress,
  MeasuredProtocol,
  Measurement,
  MeasurementList,
  MeasurementResult,
  ProjectSummary,
  RecentNifti,
  Scanner,
  SessionSummary,
  View,
} from "./generated/backend";

export type Vec3 = [number, number, number];

/** The user's FoV: relative to the sequence's own (a transform) or absolute (a box). */
export type FovChoice = gen.RelativeFov | gen.AbsoluteFov;
/** The Field of Crop of a simulation: the part of the phantom simulated. */
export type Foc = gen.SimulateSettings["foc"];
/** The simulation grid in the Field of Crop. */
export type SimGrid = gen.SimulateSettings["grid"];

/** A phantom of the BIfTI registry (the catalog). */
export type CatalogPhantom = gen.PhantomChoice;

export type PhantomChoice = gen.PhantomChoice | gen.CasPhantom;

/** Kind of a sequence file: Pulseq .seq, Python file, notebook or Python package module. */
export type SeqType = gen.SourceSequence["type"];

/** A sequence as the frontend picks it: `func` and `params` may be left out (none, defaults). */
type Choice<T extends { func: unknown; params: unknown }> = Omit<T, "func" | "params"> & Partial<Pick<T, "func" | "params">>;

/** A sequence of a sequence source: a file and, unless it is a .seq, the function in it. */
export type SourceSequence = Choice<gen.SourceSequence>;

/** A sequence file in the gateway's CAS. The hash is the permission. */
export type CasSequence = Choice<gen.CasSequence>;

export type SequenceChoice = SourceSequence | CasSequence;

/** A session's state: the user's choices only, no data. `phantom: null` is the default phantom. */
export type State = gen.State;
/** The user's AI chats in a session (chat panel; per user and session, like the layout). */
export type ChatEntry = gen.ChatEntry;
export type ChatList = gen.ChatList;
export type ChatTranscript = gen.ChatTranscript;

/** A session: a named pointer (`head`) into its project's history, with the state there. */
export type Session = Omit<gen.SessionView, "state"> & { state: State };

/** A source object: where sequences come from, as the gateway's sequence tools take it. */
export type SeqSource = gen.SeqSource;

/** A sequence source of a sources.toml (`list_sequence_sources`). */
export interface SequenceSource {
  /** Its name in the sources.toml. */
  name: string;
  description?: string;
  source: SeqSource;
}

/** The sources of a sources.toml in the CAS (`list_sequence_sources`). */
export interface SequenceSources {
  sha256: string;
  sources: SequenceSource[];
}

/** A sources.toml in the CAS as text (`get_sequence_sources`). */
export interface SequenceSourcesText {
  sha256: string;
  toml: string;
}

/** A file of a sequence source (`list_sequences`) with its sequence functions. */
export interface SequenceFile {
  /** The file in the source (a path in a folder, a module's file). */
  name: string;
  type: SeqType;
  /** Protocols included, in file order. */
  functions: string[];
  /** The protocols among `functions` (prot_*: other defaults, calling a sequence
   * function): the sequence function each one calls, null if none of the file. */
  protocols?: Record<string, string | null>;
  /** First paragraph of the docstring per function (functions without one are left out). */
  docs?: Record<string, string>;
  /** Set if the gateway could not read the file. */
  error?: string;
}

/** The files of a source and the source pinned (`list_sequences`). */
export interface SequenceListing {
  source: SeqSource;
  files: SequenceFile[];
}

/** The source text of a sequence file of a source (`get_sequence_code`). */
export interface SequenceCode {
  name: string;
  type: SequenceFile["type"];
  /** The file; a notebook's JSON. */
  text: string;
  /** A notebook's code cells as one Python script. */
  script?: string;
}

/** The sequence functions of a .py or .ipynb file in the CAS (`list_sequences` with sha256). */
export interface CasSequenceFunctions {
  functions: string[];
  /** First paragraph of the docstring per function. */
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
  /** The folder it is in: `tmp`, `my_files[/…]` or `projects/<id>`. */
  folder?: string;
  /** `<folder>/<sha256>`: what `edit_user_files` takes. */
  path?: string;
  /** Where it came from: `upload`, a tool's name, … */
  source?: string | null;
  /** In `tmp`: when it goes unless used again or moved to `my_files`. */
  expires?: string | null;
}

/** A folder of the user (`list_user_files`); a project's `name` is the project's. */
export interface UserFolder {
  path: string;
  name: string;
}

/** One folder: its subfolders and its files (`list_user_files`), with `recursive`
 * everything below it. `next_cursor`: the next page, null on the last. */
export interface FolderListing {
  folder: string;
  folders: UserFolder[];
  files: UserFile[];
  next_cursor?: string | null;
}

/** Every file of the wiki (`list_wiki`), as the gateway's knowledge_list gives it. */
export interface WikiListing {
  notes: { path: string; title: string; status?: string }[];
  files: { path: string; size?: number }[];
}

/** The wiki's links (`get_wiki_graph`): from the linking file to the linked one. */
export interface WikiGraph {
  nodes: { path: string; title: string; kind: "note" | "file" }[];
  edges: { source: string; target: string }[];
}

/** A file of the wiki (`read_wiki`): a note or text file with its `content`, an image
 * with `images` (data: URLs), anything else with neither. */
export interface WikiFile {
  path: string;
  title?: string;
  status?: string;
  /** Without the YAML header. */
  content?: string;
  /** The YAML header. */
  properties?: Record<string, unknown>;
  links?: string[];
  backlinks?: string[];
  /** Each link as written in the text -> the path it leads to (null: no such note). */
  link_map?: Record<string, string | null>;
  images?: string[];
}

/** What `edit_user_files` does. */
export type FileAction = "move" | "copy" | "delete" | "rename" | "make_folder";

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

/** The workspace arrangement (per user and session, not part of the state); `root` null or missing: empty. */
export interface Layout {
  root?: LayoutNode | null;
}

/** Plane of a viewer: transversal, coronal, sagittal or a 3D rendering. Per viewer, not in the state. */
export type Plane = "tra" | "cor" | "sag" | "3d";

/** JSON Merge Patch (RFC 7386) of a State: objects merge, null removes, the rest replaces. */
export type StatePatch = {
  /** Merge patch: give `null` for the field of the other kind of phantom. */
  phantom?: { collection?: string | null; name?: string; sha256?: string | null } | null;
  /** null: all tissues. */
  tissues?: string[] | null;
  view?: Partial<gen.View>;
  /** Merge patch of the user's FoV; another mode needs `null` for the old one's fields (replacePatch). */
  fov?: Record<string, unknown>;
  matrix?: Vec3;
  /** The sequence sources: a sources.toml in the CAS; null: the default ones. */
  sources?: gen.SourcesFile | null;
  /** Merge patch: give `null` for the fields of the other kind of sequence. */
  sequence?: {
    source?: string | null;
    pinned?: SeqSource | null;
    sha256?: string | null;
    type?: SeqType;
    name?: string;
    func?: string | null;
    /** Per parameter: its value, or null back to the default. */
    params?: Record<string, unknown> | null;
  } | null;
  /** Merge patch: give `null` for the fields of another mode; a saved configuration
   * `null` deletes it (lib/measure.ts builds these). */
  scanner?: {
    config?: Record<string, unknown>;
    configs?: Record<string, Record<string, unknown> | null>;
  };
  /** What the NIfTI viewer showed (url null: the phantom), newest first (lib/state/niftis.ts builds these). */
  niftis?: gen.RecentNifti[];
};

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

/** A phantom as a bifti .zip with all its tissues, as it is (`get_phantom_zip`): data, never stored in the state. */
export interface PhantomZip {
  phantom: PhantomChoice;
  default: boolean;
  sha256: string;
  /** The .zip in the gateway's CAS, loads without login. */
  url: string;
  shape: Vec3 | null;
  spacing_mm: Vec3 | null;
  /** Integer factor the grid was coarsened by to fit the gateway's voxel limit (1: not at all). */
  coarsening: number;
  /** All its tissues. */
  tissues: string[] | null;
}

/** One volume a viewer shows (VolumeViewer): a NIfTI from a URL or built in memory. */
export interface ViewVolume {
  /** Stable id: another id loads anew, the same one stays. */
  id: string;
  /** Where the NIfTI is (e.g. the gateway's `/files/<hash>`, loads without login)... */
  url?: string;
  /** ... or its bytes (a NIfTI-1 file). */
  bytes?: ArrayBuffer;
  /** File name; NiiVue tells the format by its extension (`.nii`, `.nii.gz`). */
  name: string;
  /** For the histogram, e.g. "T1" and "s". */
  label: string;
  unit: string;
  /** A phantom whose grid was coarsened by this integer factor (shown as a hint); absent or 1: not. */
  coarsening?: number;
}

/** The planned scan grid to reslice the maps onto. */
export interface ScanGrid {
  fov: gen.Fov;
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
