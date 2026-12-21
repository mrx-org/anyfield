import { phantomArgs, phantomKey } from "../phantom";
import { isCasSequence, sequenceArgs } from "../sequence";
import type { FileMode } from "../files";
import { isImage } from "../wiki-paths";
import type { AppliedProtocol, CasSequenceFunctions, ChatList, EncodedFovView, FovChoice, SequenceGeometryView, ChatTranscript, MeasurementList, MeasurementResult, State, FovChange, History, Layout, LogEntry, LogEvent, PhantomChoice, PhantomCollection, PhantomMaps, PhantomTree, PhantomZip, ProjectSummary, ScanGrid, SeqSource, SequenceChoice, SequenceCode, SequenceListing, SequenceParams, SequenceSources, SequenceSourcesText, Session, SessionLog, SessionLogQuery, StatePatch, Vec3, FileAction, FolderListing, WikiFile, WikiGraph, WikiListing } from "../types";
import type { UserSettings } from "../settings.svelte";
import { DAY, MINUTE, Resource, type Loaded, type Policy } from "../state/resource.svelte";
import { ServerStatus, type StatusAnswer } from "../state/status.svelte";
import { browserCache, type CacheStore } from "./cache";
import type { Transport } from "./transport";

/** What of a state a measurement without a session needs (not the layout or earlier measurements). */
const measuredPart = (s: State | undefined) =>
  s ? { phantom: s.phantom, tissues: s.tissues, fov: s.fov, matrix: s.matrix, sequence: s.sequence, scanner: s.scanner } : {};

export type SessionPoll = Session | { rev: number; unchanged: true };

/** Catalogs (sources, collections): shown from the cache, loaded again after a day. */
const CATALOG: Policy = { maxAge: DAY, persist: true };
/** Pinned to a commit or a hash: never loaded again by itself. */
const PINNED: Policy = { maxAge: Infinity, persist: true };
/** The user's files: they change with an upload (which reloads them). */
/** The user's own data that changes anytime: shown at once, loaded again on every open. */
const USER_LIVE: Policy = { maxAge: 0, persist: true };
/** The wiki: people edit it, so what is shown at once is loaded again soon. */
const WIKI: Policy = { maxAge: 10 * MINUTE, persist: true };
/** Only for this page (the maps' URLs point into the gateway's CAS, which evicts). */
const PAGE: Policy = { maxAge: Infinity, persist: false };

const FRESHNESS = "anyfield/freshness";
const REFRESH = "anyfield/refresh";
/** Files per page of `list_user_files` (the gateway's most). */
const PAGE_SIZE = 1000;
/** Cache keys of what belongs to the user (dropped on logout). */
const USER = "u:";

/**
 * Typed wrappers for the anyfield MCP tools. Gateway data (catalogs, sequence
 * parameters, the user's files) are `Resource`s: shown at once from what this
 * browser kept (`cache`), loaded again in the background; components show their
 * state with `RefreshButton`. `status`: whether anyfield or the gateway is starting.
 */
export class AnyfieldClient {
  readonly status: ServerStatus;
  private resources = new Map<string, Resource<unknown>>();

  constructor(
    readonly transport: Transport,
    private cache: CacheStore = browserCache(),
  ) {
    this.status = new ServerStatus(() => this.transport.callTool("get_server_status") as Promise<StatusAnswer>);
  }

  /** Opens a link outside the page where the transport can (an MCP App's host: its
   * sandbox cannot navigate); undefined where a plain link does (a new tab). */
  get openLink(): ((url: string) => Promise<void>) | undefined {
    const transport = this.transport;
    return transport.openLink ? (url) => transport.openLink!(url) : undefined;
  }

  /** Download a text file: through the host in an MCP App, else as a link in the page. */
  async downloadText(name: string, mimeType: string, text: string): Promise<void> {
    if (this.transport.downloadText) return this.transport.downloadText(name, mimeType, text);
    const url = URL.createObjectURL(new Blob([text], { type: mimeType }));
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  /** Shows another tool (see `Transport.openTool`); undefined where that is not possible. */
  get openTool(): ((tool: string, options?: Record<string, unknown>) => Promise<void>) | undefined {
    const transport = this.transport;
    return transport.openTool ? (tool, options) => transport.openTool!(tool, options) : undefined;
  }

  private call<T>(name: string, args: Record<string, unknown> = {}): Promise<T> {
    return this.status.track(this.transport.callTool(name, args) as Promise<T>);
  }

  /** A call with the server's freshness (`refresh`: past its cache too). */
  private async fetch<T>(name: string, args: Record<string, unknown>, refresh: boolean): Promise<Loaded<T>> {
    if (!this.transport.callToolMeta) return { value: await this.call<T>(name, args) };
    const answer = await this.status.track(this.transport.callToolMeta(name, args, refresh ? { [REFRESH]: true } : {}));
    const f = answer.meta[FRESHNESS] as { fetched_at?: number; stale?: boolean } | undefined;
    return {
      value: answer.value as T,
      ...(typeof f?.fetched_at === "number" ? { fetchedAt: f.fetched_at * 1000 } : {}),
      ...(f?.stale ? { stale: true } : {}),
    };
  }

  /** The resource of a tool call, one per key (`key`: default the call), started. */
  resource<T>(
    name: string,
    args: Record<string, unknown>,
    policy: Policy,
    opts: { key?: string; map?: (raw: unknown) => T; load?: (refresh: boolean) => Promise<Loaded<unknown>> } = {},
  ): Resource<T> {
    const key = opts.key ?? `${name}:${JSON.stringify(args)}`;
    let r = this.resources.get(key) as Resource<T> | undefined;
    if (!r) {
      const load = opts.load ?? ((refresh: boolean) => this.fetch<unknown>(name, args, refresh));
      const map = opts.map ?? ((raw: unknown) => raw as T);
      r = new Resource<T>(async (refresh) => {
        const got = await load(refresh);
        return { ...got, value: map(got.value) };
      }, this.cache, key, policy);
      this.resources.set(key, r as Resource<unknown>);
    }
    return r.ensure();
  }

  /** Forget what belongs to the user (logout). */
  forgetUser() {
    this.cache.drop(USER);
    for (const [k, r] of this.resources) if (k.startsWith(USER)) r.reset();
  }

  // Projects (need a login)
  /** The user's projects: shown at once from the cache, always loaded again (only
   * with a token: without one the call starts the login). */
  projects = () => this.resource<ProjectSummary[]>("list_projects", {}, USER_LIVE, { key: `${USER}list_projects` });
  createProject = (name?: string) => this.call<Session>("create_project", name ? { name } : {});
  renameProject = (id: string, name: string) => this.call<ProjectSummary>("rename_project", { project_id: id, name });
  deleteProject = (id: string) => this.call<string>("delete_project", { project_id: id });

  // The user's settings (stored with a login; `saved` false without one)
  getUserSettings = () => this.call<{ saved: boolean } & UserSettings>("get_user_settings");
  setUserSettings = (args: Record<string, unknown>) =>
    this.call<{ saved: boolean; warning?: string } & UserSettings>("set_user_settings", args);

  // Sessions of a project and its history (session key only)
  listSessions = (key: string) => this.call<ProjectSummary>("list_sessions", { session_key: key });
  /** Branch off: a new session at `at` (default: where `key` is). */
  createSession = (key: string, name?: string, at?: string) =>
    this.call<Session>("create_session", { session_key: key, ...(name ? { name } : {}), ...(at ? { at } : {}) });
  renameSession = (key: string, name: string) => this.call<Session>("rename_session", { session_key: key, name });
  deleteSession = (key: string) => this.call<{ deleted: string; next: Session | null }>("delete_session", { session_key: key });
  getHistory = (key: string, limit?: number) =>
    this.call<History>("get_history", { session_key: key, ...(limit ? { limit } : {}) });
  undo = (key: string) => this.call<Session>("undo", { session_key: key });
  redo = (key: string) => this.call<Session>("redo", { session_key: key });
  gotoState = (key: string, state: string) => this.call<Session>("goto_state", { session_key: key, state });

  // The session's log of tool calls and events (session key only)
  getSessionLog = (key: string, query: SessionLogQuery = {}) =>
    this.call<SessionLog>("get_session_log", { session_key: key, ...query });
  logEvent = (key: string, event: LogEvent, message: string, detail?: unknown) =>
    this.call<LogEntry>("log_event", { session_key: key, event, message, ...(detail !== undefined ? { detail } : {}) });

  /** Feedback to the anyfield team; with a session the server adds a snapshot of it. */
  sendFeedback = (text: string, mood: number | null, key: string | null, context?: unknown) =>
    this.call<{ id: string; received: true }>("send_feedback", {
      text,
      ...(mood ? { mood } : {}),
      ...(key ? { session_key: key } : {}),
      ...(context !== undefined ? { context } : {}),
    });

  // Session state (session key only)
  getState = (key: string, knownRev?: number) =>
    this.call<SessionPoll>("get_state", { session_key: key, ...(knownRev !== undefined ? { known_rev: knownRev } : {}) });
  /** With `expectedRev`: only if the session is still at that revision (else an error). */
  patchState = (key: string, patch: StatePatch, expectedRev?: number) =>
    this.call<Session>("patch_state", { session_key: key, patch, ...(expectedRev !== undefined ? { expected_rev: expectedRev } : {}) });
  /** This user's arrangement for the session. `layout` null: the default. */
  getLayout = (key: string) =>
    this.call<{ layout: Layout | null }>("get_layout", { session_key: key });
  /** Replace it. `null`: back to the default. */
  setLayout = (key: string, layout: Layout | null) =>
    this.call<{ layout: Layout | null }>("set_layout", { session_key: key, layout });
  // The user's AI chats in a session (chat panel): per user and session, like the layout
  listChats = (key: string) => this.call<ChatList>("list_chats", { session_key: key });
  saveChat = (key: string, agentId: string, items: unknown[], title: string, url: string | null = null) =>
    this.call<ChatList>("save_chat", { session_key: key, agent_id: agentId, items, title, ...(url ? { url } : {}) });
  getChat = (key: string, agentId: string) => this.call<ChatTranscript>("get_chat", { session_key: key, agent_id: agentId });
  deleteChat = (key: string, agentId: string) => this.call<ChatList>("delete_chat", { session_key: key, agent_id: agentId });
  moveFov = (key: string, delta_mm: Vec3) => this.call<FovChange>("move_fov", { session_key: key, delta_mm });
  /** Where a sequence measures and acts: its own (base) FoV, resolution and FoE, and the
   * FoE as loaded with the user's FoV (`fov`); the phantom's box is the FoE's roi. */
  sequenceGeometry = (sequence: State["sequence"], fov: FovChoice | null, phantom: State["phantom"]) =>
    this.call<SequenceGeometryView>("get_sequence_geometry", {
      ...(sequence ? { sequence } : {}),
      ...(fov ? { fov } : {}),
      ...(phantom ? { phantom } : {}),
    });
  /** INTERIM, slow (simulates the trajectory): the FoV the sequence encodes as loaded
   * with the user's FoV. Goes when the gateway has a tool for it. */
  estimateSequenceFov = (sequence: State["sequence"], fov: FovChoice) =>
    this.call<EncodedFovView>("estimate_sequence_fov", { ...(sequence ? { sequence } : {}), fov });

  // Measurements (the gateway's `measure` pipeline)
  /** Run the active configuration: with a session on its state, else on `state`. */
  runMeasurement = (key: string | null, state?: State) =>
    this.call<MeasurementResult>("run_measurement", key ? { session_key: key } : { state: measuredPart(state) });
  /** Newest first: with a session those in its state, else those this app started. */
  listMeasurements = (key: string | null) =>
    this.call<MeasurementList>("list_measurements", key ? { session_key: key } : {});
  cancelMeasurement = (id: string) => this.call<MeasurementResult>("cancel_measurement", { measurement_id: id });
  /** A measurement's protocol; with a session also put onto its state (a new change). */
  applyMeasurementProtocol = (id: string, key: string | null) =>
    this.call<AppliedProtocol>("apply_measurement_protocol", { measurement_id: id, ...(key ? { session_key: key } : {}) });

  // The user's files in the gateway's storage
  /** A folder of the user's files (`""`: the top, with tmp, my_files and projects),
   * every page of it; `recursive` with a `query` searches everything below it. */
  userFiles = (folder: string, mode: FileMode = "all", search?: { query: string }) => {
    const args = { folder, mode, ...(search ? { recursive: true, query: search.query } : {}) };
    return this.resource<FolderListing>("list_user_files", args, USER_LIVE, {
      key: `${USER}list_user_files:${JSON.stringify(args)}`,
      load: async (refresh) => {
        const first = await this.fetch<FolderListing>("list_user_files", { ...args, limit: PAGE_SIZE }, refresh);
        const all = { ...first.value, files: [...first.value.files] };
        // The pages after the first: a folder rarely has that many files
        for (let cursor = first.value.next_cursor; cursor; ) {
          const next = await this.call<FolderListing>("list_user_files", { ...args, limit: PAGE_SIZE, cursor });
          all.files.push(...next.files);
          cursor = next.next_cursor;
        }
        return { ...first, value: { ...all, next_cursor: null } };
      },
    });
  };
  /** Sort the user's files (see `FileAction`); the gateway refuses what a folder does
   * not allow, with a message that says why. */
  editUserFiles = (action: FileAction, items: string[], to?: string, name?: string) =>
    this.call<Record<string, unknown>>("edit_user_files", {
      action,
      items,
      ...(to ? { to } : {}),
      ...(name ? { name } : {}),
    });
  createFileUploadUrl = (fileName: string) =>
    this.call<{ url: string; expires_in: number | null }>("create_file_upload_url", { file_name: fileName });

  /** Upload a file straight to the gateway (not through MCP); resolves with its sha256. */
  async uploadFile(file: File, onprogress?: (fraction: number) => void): Promise<string> {
    const { url } = await this.createFileUploadUrl(file.name);
    // XHR, not fetch: only XHR reports upload progress. POST, not PUT: the gateway's
    // CORS allows no PUT from a browser.
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", url);
      if (file.type) xhr.setRequestHeader("Content-Type", file.type);
      xhr.upload.onprogress = (e) => e.lengthComputable && onprogress?.(e.loaded / e.total);
      xhr.onload = () =>
        xhr.status >= 200 && xhr.status < 300
          ? resolve(xhr.responseText.trim())
          : reject(new Error(`Upload failed (${xhr.status}): ${xhr.responseText || xhr.statusText}`));
      xhr.onerror = () => reject(new Error("Upload failed (network)."));
      xhr.send(file);
    });
  }

  // The wiki (the gateway's knowledge base)
  wikiFiles = () => this.resource<WikiListing>("list_wiki", {}, WIKI);
  wikiGraph = () => this.resource<WikiGraph>("get_wiki_graph", {}, WIKI);
  /** A note with its links, or an image (large: kept for this page only). */
  wikiFile = (path: string) => this.resource<WikiFile>("read_wiki", { path }, isImage(path) ? PAGE : WIKI);
  /** An image of the wiki as a data: URL. */
  wikiImage = async (path: string): Promise<string> => {
    const url = (await this.wikiFile(path).value()).images?.[0];
    if (!url) throw new Error(`No image: ${path}`);
    return url;
  };

  // Phantoms (BIfTI catalog from the gateway)
  phantomCollections = () => this.resource<PhantomCollection[]>("list_phantom_collections", {}, CATALOG);
  phantoms = (collection: string) => this.resource<PhantomTree>("list_phantoms", { collection }, CATALOG);

  // Sequences (sources, files and parameters from the gateway)
  /** The sources of a sources.toml in the CAS (null: the default sources); what a hash names never changes. */
  sequenceSources = (sha256: string | null) =>
    this.resource<SequenceSources>("list_sequence_sources", sha256 ? { sources: sha256 } : {}, sha256 ? PINNED : CATALOG);
  /** A sources.toml in the CAS as text (null: the default one, stored in the CAS). */
  sequenceSourcesText = (sha256: string | null) =>
    this.resource<SequenceSourcesText>("get_sequence_sources", sha256 ? { sources: sha256 } : {}, sha256 ? PINNED : CATALOG).value();
  /** Store a sources.toml in the CAS and check it; its hash and sources (to choose with a patch of `sources`). */
  saveSequenceSources = (toml: string) => this.call<SequenceSources>("save_sequence_sources", { toml });
  /** The files of a source and the source pinned. A source of a branch moves: loaded again after a day. */
  sequences = (source: SeqSource) => this.resource<SequenceListing>("list_sequences", { pinned: source }, CATALOG);
  /** The source text of a file of a source (the source pinned: the key). */
  getSequenceCode = (source: string, pinned: SeqSource, name: string) =>
    this.resource<SequenceCode>("get_sequence_code", { source, name, pinned }, PINNED, {
      key: `get_sequence_code:${JSON.stringify([pinned, name])}`,
    }).value();
  /** The functions of a .py or .ipynb file in the CAS. */
  listCasSequenceFunctions = (sha256: string) =>
    this.resource<CasSequenceFunctions>("list_sequences", { sha256 }, PINNED).value();

  /** Docstring (Markdown) and parameters of a sequence (read from a pinned source or a hash). */
  getSequenceParams = (s: SequenceChoice): Promise<SequenceParams> =>
    this.resource<SequenceParams>("get_sequence_params", { ...sequenceArgs(s), doc_format: "markdown" }, PINNED, {
      key: `get_sequence_params:${JSON.stringify([isCasSequence(s) ? s.sha256 : s.pinned, s.name, s.func ?? null, "markdown"])}`,
    }).value();

  /** The tissue names of a phantom (null: the default). */
  listTissues = (phantom: PhantomChoice | null): Promise<string[]> =>
    this.resource<string[]>("list_phantom_tissues", phantom ? phantomArgs(phantom) : {}, PINNED, {
      key: `list_phantom_tissues:${phantom ? phantomKey(phantom) : ""}`,
      map: (r) => (r as { tissues: string[] }).tissues,
    }).value();

  /**
   * Maps of a phantom (null: the default), from the gateway. With `grid` resliced
   * onto the planned scan grid. Maps on the phantom's own grid are cached per
   * phantom; computing new ones can take a minute.
   */
  getPhantomMaps(phantom: PhantomChoice | null, grid?: ScanGrid, tissues?: string[] | null): Promise<PhantomMaps> {
    const args = {
      ...(phantom ? phantomArgs(phantom) : {}),
      ...(grid ? { fov: grid.fov, matrix: grid.matrix } : {}),
      ...(tissues?.length ? { tissues } : {}),
    };
    if (grid) return this.call<PhantomMaps>("get_phantom_maps", args);
    const id = `${phantom ? phantomKey(phantom) : ""}|${tissues?.length ? [...tissues].sort().join(",") : ""}`;
    return this.resource<PhantomMaps>("get_phantom_maps", args, PAGE, { key: `get_phantom_maps:${id}` }).value();
  }

  /**
   * A phantom (null: the default) as a bifti .zip with all its tissues on a coarser
   * grid, for combining them here (`volume/composer.ts`). Cached per phantom for this page.
   */
  getPhantomZip(phantom: PhantomChoice | null): Promise<PhantomZip> {
    return this.resource<PhantomZip>("get_phantom_zip", phantom ? phantomArgs(phantom) : {}, PAGE, {
      key: `get_phantom_zip:${phantom ? phantomKey(phantom) : ""}`,
    }).value();
  }
}
