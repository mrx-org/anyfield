<script lang="ts">
  // The user's files as a table: download, name, type, size, uploaded. Every column
  // sorts (click its header). On top, centred, a segmented control picks the section
  // (tmp, projects, my_files: a top folder each) or the search, next to it the update
  // button. Below, centred, the breadcrumb of the open folder, or with the search its
  // field and a dropdown: all files, only the bifti phantoms or only the sequences
  // (the search's filter; a folder shows all). Narrow, the table scrolls sideways.
  // Options (MCP tool open_file_explorer, or set by a parent): `mode` fixes the filter,
  // for the folders too, and there is no dropdown (bifti: no type column), `download`
  // offers the download.
  // A row is clicked as a whole (its name is the button for the keyboard; the row
  // shows on hover): a folder opens; a file with a session in bifti mode becomes the
  // session's phantom, in sequence mode its sequence (its row marked; `select`, phantom
  // and sequence browser: also into a local selection). In a chat without a session a
  // file is marked (again: unmarked) and the model learns which (model context, no
  // message: posting one makes the host warn). Else a NIfTI opens in the NIfTI
  // viewer, any other file says it cannot be opened. In the search each hit shows the
  // symbol of the section it is in.
  // Sections: tmp (uploads and tool results, gone a day after their last use), projects
  // (anyfield's, one folder per project) and my_files (the user's own); a breadcrumb
  // leads back. The search finds files in every folder. `manage` (default:
  // unless `select`) adds the actions each folder allows: tmp keep (into my_files) and
  // delete; my_files new folder (a crumb to type its name in, then open), rename,
  // move, delete; projects copy into my_files.
  // Delete asks nothing: in my_files it moves into tmp (the bin, gone a day later
  // unless kept again), in tmp it deletes for good.
  // A row's actions are in its context menu (right click, or the context menu key on
  // its name), in this order as far as the folder allows: copy hash, rename, keep,
  // copy to my_files, move, download, delete; none in the table itself.
  // Upload (`manage`): the button left of the segmented control, or files dropped
  // anywhere on the explorer. They go into the open folder in my_files, else into tmp
  // (where the gateway puts every upload; into my_files they are moved after). A
  // notice per file says where it goes and how far it is. In a chat the model learns
  // each upload (lib/chat-files).
  // The list shows at once from the browser's cache; the update button loads it
  // again. An action shows at once (applyEdit on the list shown), runs, then the list loads again in the
  // background (the update button turns until it is in).
  import { m } from "../../../paraglide/messages.js";
  import ArrowDown from "@lucide/svelte/icons/arrow-down";
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import Check from "@lucide/svelte/icons/check";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import Copy from "@lucide/svelte/icons/copy";
  import Hash from "@lucide/svelte/icons/hash";
  import Download from "@lucide/svelte/icons/download";
  import Folder from "@lucide/svelte/icons/folder";
  import FolderInput from "@lucide/svelte/icons/folder-input";
  import FileStack from "@lucide/svelte/icons/files";
  import FolderOpen from "@lucide/svelte/icons/folder-open";
  import FolderPlus from "@lucide/svelte/icons/folder-plus";
  import Pencil from "@lucide/svelte/icons/pencil";
  import Pin from "@lucide/svelte/icons/pin";
  import RotateCwFadingClock from "@lucide/svelte/icons/rotate-cw-fading-clock";
  import Search from "@lucide/svelte/icons/search";
  import Trash from "@lucide/svelte/icons/trash";
  import Upload from "@lucide/svelte/icons/upload";
  import X from "@lucide/svelte/icons/x";
  import { Menu, Portal, SegmentedControl } from "@skeletonlabs/skeleton-svelte";
  import { chatFiles } from "../../chat-files.svelte";
  import { askText } from "../../dialog.svelte";
  import { formatNumber } from "../../i18n.svelte";
  import { progressToast, toaster } from "../../toast";
  import {
    applyEdit,
    copyHash,
    FILE_MODES,
    folderRoot,
    formatSize,
    formatTime,
    isNifti,
    sortFiles,
    type FileEdit,
    type FileMode,
    type Section,
    type SortKey,
  } from "../../files";
  import { isCas, phantomPatch } from "../../phantom";
  import { tick, untrack } from "svelte";
  import type { HTMLAttributes } from "svelte/elements";
  import { RECO_TOOL } from "../../measure";
  import { casSequence, isCasSequence, sequencePatch } from "../../sequence";
  import { recentPatch } from "../../state/niftis";
  import type { Resource } from "../../state/resource.svelte";
  import type { Selection } from "../../state/selection";
  import type { FileAction, FolderListing, UserFile, UserFolder } from "../../types";
  import RefreshButton from "../RefreshButton.svelte";

  let {
    sel,
    mode: fixedMode,
    download: showDownload = true,
    select,
    manage,
    folder: startFolder = "",
  }: {
    sel: Selection;
    /** Fixed: folders and search show only these, no dropdown (bifti: no type column). */
    mode?: FileMode | null;
    /** Offer the download (context menu). */
    download?: boolean;
    /** A click in bifti or sequence mode picks the phantom or sequence, also without a
     * session (default: with one). */
    select?: boolean;
    /** Offer the actions of each folder (default: unless `select`). */
    manage?: boolean;
    /** The folder to open first (default: tmp). */
    folder?: string;
  } = $props();
  const managing = $derived(manage ?? !select);

  const ALL_COLUMNS: { key: SortKey; label: () => string }[] = [
    { key: "name", label: m.files_col_name },
    { key: "type", label: m.files_col_type },
    { key: "size", label: m.files_col_size },
    { key: "uploaded_at", label: m.files_col_uploaded },
  ];
  const columns = $derived(fixedMode === "bifti" ? ALL_COLUMNS.filter((c) => c.key !== "type") : ALL_COLUMNS);

  /** The search across every folder (set in an effect: a resource starts loading). */
  let searchRes = $state<Resource<FolderListing> | null>(null);
  /** The open folder (set in an effect, as `searchRes`). */
  let folderRes = $state<Resource<FolderListing> | null>(null);
  let folder = $state(untrack(() => startFolder || "tmp"));
  /** The search is chosen (in the segmented control) instead of a section. */
  let searchOpen = $state(false);
  let searchField = $state<HTMLInputElement | null>(null);
  let query = $state("");
  /** What the server searches for: the query once typing pauses. */
  let searched = $state("");
  $effect(() => {
    const q = query.trim();
    const timer = setTimeout(() => (searched = q), q ? 300 : 0);
    return () => clearTimeout(timer);
  });
  /** Searching: the files of every folder that match; else the open folder's. With
   * the search chosen and nothing typed yet: nothing. */
  const searching = $derived(searchOpen && !!searched);
  const listing = $derived(folderRes?.data ?? null);
  const shownListing = $derived(searchOpen ? (searched ? (searchRes?.data ?? null) : null) : listing);
  const files = $derived(shownListing?.files ?? null);
  const folders = $derived([...(shownListing?.folders ?? [])].sort((a, b) => a.name.localeCompare(b.name)));
  const current = $derived(searchOpen ? searchRes : folderRes);
  const error = $derived(current && !current.data ? current.error : null);
  /** Names of folders seen (a project's folder is named by its id). */
  let names = $state<Record<string, string>>({});
  $effect(() => {
    const seen = listing?.folders;
    if (seen?.length) untrack(() => (names = { ...names, ...Object.fromEntries(seen.map((f) => [f.path, f.name])) }));
  });
  const crumbs = $derived(
    folder
      ? folder.split("/").map((part, i, all) => {
          const path = all.slice(0, i + 1).join("/");
          return { path, name: rootLabel(path) ?? names[path] ?? part };
        })
      : [],
  );
  const root = $derived(folderRoot(folder) as Section);
  const SEGMENTS: { value: Section | "search"; icon: typeof Search; label: () => string }[] = [
    { value: "tmp", icon: RotateCwFadingClock, label: () => "tmp" },
    { value: "projects", icon: FileStack, label: () => "projects" },
    { value: "my_files", icon: FolderOpen, label: () => "my_files" },
    { value: "search", icon: Search, label: m.files_search },
  ];
  const segment = $derived(searchOpen ? "search" : root);
  /** A search hit's section, as the segmented control shows it. */
  const sectionOf = (path: string) => SEGMENTS.find((x) => x.value === folderRoot(path));
  const HINTS: Record<Section | "search", () => string> = {
    tmp: m.files_hint_tmp,
    projects: m.files_hint_projects,
    my_files: m.files_hint_my_files,
    search: m.files_hint_search,
  };
  const empty = $derived(!!files && !files.length && !folders.length);
  /** The search's filter (the dropdown next to its field); a folder shows all files. */
  let chosenMode = $state<FileMode>("all");
  const mode = $derived(fixedMode ?? (searchOpen ? chosenMode : "all"));
  /** What a click on a file's row does: pick it as the mode's state field, mark it for
   * the model (a chat without a session), or open it. */
  const click = $derived(
    mode !== "all" && (select ?? !!sel.sessionKey)
      ? mode === "bifti"
        ? "phantom"
        : "sequence"
      : chatFiles.marks(sel)
        ? "mark"
        : "open",
  );
  const phantomSha = $derived(sel.state?.phantom && isCas(sel.state.phantom) ? sel.state.phantom.sha256 : null);
  const sequenceSha = $derived(
    sel.state?.sequence && isCasSequence(sel.state.sequence) ? sel.state.sequence.sha256 : null,
  );
  /** The file picked in this mode (its row marked). */
  const picked = $derived(click === "phantom" ? phantomSha : click === "sequence" ? sequenceSha : click === "mark" ? chatFiles.marked : null);

  function pick(f: UserFile) {
    if (f.sha256 === picked) return;
    if (click === "phantom") {
      // Another phantom has other tissues: back to all of them
      sel.patch({ phantom: phantomPatch({ sha256: f.sha256, name: f.name }), tissues: null });
    } else {
      const seq = casSequence(f);
      if (seq) sel.patch({ sequence: sequencePatch(seq) });
    }
  }
  /** A click on a file's row: pick it (phantom, sequence), mark it, or open it. */
  function activate(f: UserFile) {
    if (click === "mark") mark(f);
    else if (click === "open") openFile(f);
    else pick(f);
  }

  /** Marks the file for the model (again: unmarks it; lib/chat-files). */
  const mark = (f: UserFile) => chatFiles.toggle(sel, f);

  /** A NIfTI in the NIfTI viewer (in front of the NIfTIs opened, a viewer to the
   * front); other files cannot be opened. */
  function openFile(f: UserFile) {
    if (!isNifti(f) || !sel.client.openTool) {
      toaster.info({ title: m.files_open_unsupported(), description: f.name });
      return;
    }
    const patch = sel.state ? recentPatch(sel.state, { url: f.url, title: f.name }) : null;
    if (patch) sel.patch(patch);
    sel.client.openTool(RECO_TOOL, { url: f.url, title: f.name }).catch((e) =>
      toaster.error({ title: m.files_open_failed(), description: e instanceof Error ? e.message : String(e) }),
    );
  }

  /** What a click on a file's row does, as its button's title. */
  const rowTitle = (f: UserFile) =>
    click === "phantom"
      ? m.files_pick_phantom()
      : click === "sequence"
        ? m.files_pick_sequence()
        : click === "mark"
          ? m.files_mark()
          : isNifti(f)
            ? m.files_open_nifti()
            : undefined;

  let sortKey = $state<SortKey>("uploaded_at");
  let ascending = $state(false);

  const shown = $derived(sortFiles(files ?? [], sortKey, ascending));
  const chat = $derived(!!sel.client.transport.openLink);

  // The lists of the mode (filtered by the server)
  $effect(() => {
    searchRes = searchOpen && searched ? sel.client.userFiles("", mode, { query: searched }) : null;
  });
  $effect(() => {
    folderRes = sel.client.userFiles(folder, fixedMode ?? "all");
  });

  function reloadAll() {
    void searchRes?.refresh(true);
    void folderRes?.refresh(true);
  }

  /** The top folders keep their names as in storage (tmp, my_files, projects), in every language. */
  function rootLabel(path: string): string | null {
    return path === "tmp" || path === "my_files" || path === "projects" ? path : null;
  }

  function open(path: string) {
    newFolder = null;
    folder = path;
    searchOpen = false;
    query = searched = "";
  }

  /** A section (its top folder) or the search, from the segmented control. */
  async function choose(value: string) {
    if (value !== "search") return open(value);
    searchOpen = true;
    await tick();
    searchField?.focus();
  }

  /** The lists of the edits under way (the update button turns for them too). */
  let editing = $state<Resource<FolderListing>[]>([]);

  /** Runs an action of `edit_user_files`: the list shown changes at once, the lists load
   * again once it is done (the server has the last word); errors as a notice. */
  async function edit(action: FileAction, items: string[], to?: string, name?: string) {
    const change: FileEdit = { action, items, to, name };
    const shown = current;
    const inSearch = searchOpen;
    const done = sel.client.editUserFiles(action, items, to, name);
    // The update button turns for it even when another folder is open by then
    if (shown) editing = [...editing, shown];
    try {
      await (shown ? shown.optimistic((l) => applyEdit(l, change, inSearch), done) : done);
    } catch (e) {
      toaster.error({ title: m.files_edit_failed(), description: e instanceof Error ? e.message : String(e) });
    } finally {
      for (const r of [searchRes, folderRes]) if (r && r !== shown) void r.refresh(true);
      const i = shown ? editing.indexOf(shown) : -1;
      if (i >= 0) editing = [...editing.slice(0, i), ...editing.slice(i + 1)];
    }
  }

  /** Where a file goes: a folder in my_files, asked (default: the open one, if in my_files). */
  const askTarget = (title: string) =>
    askText({ title, message: m.files_target_hint(), input: root === "my_files" ? folder : "my_files", confirm: m.common_ok() });

  async function keep(f: UserFile) {
    if (f.path) await edit("move", [f.path], "my_files");
  }
  async function move(f: UserFile) {
    const to = f.path && (await askTarget(m.files_move_title({ name: f.name })));
    if (to) await edit("move", [f.path!], to.trim());
  }
  async function copy(f: UserFile) {
    const to = f.path && (await askTarget(m.files_copy_title({ name: f.name })));
    if (to) await edit("copy", [f.path!], to.trim());
  }
  async function rename(item: string, old: string) {
    const name = await askText({ title: m.files_rename_title({ name: old }), input: old, confirm: m.files_rename() });
    if (name && name.trim() !== old) await edit("rename", [item], undefined, name.trim());
  }
  /** Without asking: from my_files into tmp (the bin, gone a day later unless kept
   * again), from tmp for good. */
  async function remove(item: string) {
    await (folderRoot(item) === "my_files" ? edit("move", [item], "tmp") : edit("delete", [item]));
  }
  /** The name of the folder being made, inline as the last crumb; null: none. */
  let newFolder = $state<string | null>(null);

  /** The new folder's name typed: made at once in the list, then open (it lists empty
   * until the gateway has it); an empty name cancels. */
  function makeFolder() {
    const name = newFolder?.trim();
    newFolder = null;
    if (!name) return;
    const path = `${folder}/${name}`;
    void edit("make_folder", [path]);
    open(path);
  }

  function sortBy(key: SortKey) {
    if (sortKey === key) ascending = !ascending;
    else {
      sortKey = key;
      // Names A→Z, everything else largest/newest first
      ascending = key === "name" || key === "type";
    }
  }

  /** In a chat through the host (the sandbox blocks downloads), else as a link. */
  async function download(f: UserFile) {
    if (!chat) {
      const a = document.createElement("a");
      a.href = f.url;
      a.download = f.name;
      a.click();
      return;
    }
    try {
      await sel.client.transport.openLink?.(f.url);
    } catch (e) {
      toaster.error({ title: m.files_download_failed(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  // --- Upload ----------------------------------------------------------------------

  /** Where an upload goes: the open folder in my_files, else tmp. */
  const uploadTo = $derived(!searchOpen && root === "my_files" ? folder : "tmp");
  let picker = $state<HTMLInputElement | null>(null);
  /** Files are dragged over the explorer. */
  let dragging = $state(false);

  function uploadAll(list: ArrayLike<File> | null | undefined) {
    const to = uploadTo;
    for (const file of Array.from(list ?? [])) void upload(file, to);
  }

  /** One file to the gateway (into tmp), then into `to` if that is elsewhere; its
   * notice shows where it goes and how far it is. */
  async function upload(file: File, to: string) {
    const name = file.name;
    const percent = (p: number) => m.files_upload_progress({ percent: formatNumber(p * 100, 0) });
    const notice = progressToast(m.files_uploading({ name, folder: to }), percent(0));
    try {
      const sha256 = await sel.client.uploadFile(file, (p) => notice.update(percent(p)));
      if (to !== "tmp") await sel.client.editUserFiles("move", [`tmp/${sha256}`], to);
      notice.done("success", m.files_uploaded({ name, folder: to }));
      chatFiles.uploaded(sel, { name, sha256 });
    } catch (e) {
      notice.done("error", m.files_upload_failed({ name, folder: to }), e instanceof Error ? e.message : String(e));
    } finally {
      reloadAll();
    }
  }

  const draggingFiles = (e: DragEvent) => managing && !!e.dataTransfer?.types.includes("Files");
  function dragOver(e: DragEvent) {
    if (!draggingFiles(e)) return;
    e.preventDefault();
    e.dataTransfer!.dropEffect = "copy";
    dragging = true;
  }
  function dragLeave(e: DragEvent) {
    // Into a child is no leaving
    if (!(e.currentTarget as Node).contains(e.relatedTarget as Node | null)) dragging = false;
  }
  function drop(e: DragEvent) {
    if (!draggingFiles(e)) return;
    e.preventDefault();
    dragging = false;
    uploadAll(e.dataTransfer!.files);
  }

  // --- The context menu of a row --------------------------------------------------

  type Entry = { value: string; label: string; icon: typeof Trash; run: () => void; danger?: boolean };
  /** The row right-clicked: its actions. */
  let entries = $state<Entry[]>([]);

  function fileEntries(f: UserFile): Entry[] {
    const where = folderRoot(f.folder ?? "");
    const can = (ok: boolean, e: Entry) => (ok ? [e] : []);
    const mine = managing && !!f.path;
    return [
      { value: "hash", label: m.files_copy_hash(), icon: Hash, run: () => void copyHash(f.sha256) },
      ...can(mine && where === "my_files", { value: "rename", label: m.files_rename(), icon: Pencil, run: () => void rename(f.path!, f.name) }),
      ...can(mine && where === "tmp", { value: "keep", label: m.files_keep(), icon: Pin, run: () => void keep(f) }),
      ...can(mine && where === "projects", { value: "copy", label: m.files_copy_to_my_files(), icon: Copy, run: () => void copy(f) }),
      ...can(mine && where === "my_files", { value: "move", label: m.files_move(), icon: FolderInput, run: () => void move(f) }),
      ...can(showDownload, { value: "download", label: m.files_download(), icon: Download, run: () => void download(f) }),
      ...can(mine && (where === "tmp" || where === "my_files"), {
        value: "delete",
        label: m.files_delete(),
        icon: Trash,
        run: () => void remove(f.path!),
        danger: true,
      }),
    ];
  }

  function folderEntries(d: UserFolder): Entry[] {
    if (!managing || folderRoot(d.path) !== "my_files" || d.path === "my_files") return [];
    return [
      { value: "rename", label: m.files_rename(), icon: Pencil, run: () => void rename(d.path, d.name) },
      { value: "delete", label: m.files_delete(), icon: Trash, run: () => void remove(d.path), danger: true },
    ];
  }

  /** Before the menu opens (capture): the row's actions; outside a row, or a row with
   * none, the browser's own menu instead. */
  function onContext(e: MouseEvent) {
    const row = (e.target as Element | null)?.closest<HTMLElement>("tr[data-row]");
    const key = row?.dataset.row;
    const f = key ? shown.find((x) => (x.path ?? x.sha256) === key) : undefined;
    const d = key && !f ? folders.find((x) => x.path === key) : undefined;
    entries = f ? fileEntries(f) : d ? folderEntries(d) : [];
    if (!entries.length) e.stopPropagation();
  }
</script>

<!-- min-w-0 down to the table-wrap: flex items are otherwise as wide as the table,
     and nothing scrolls -->
<!-- The whole explorer takes dropped files (it fills its panel) -->
<div
  class="relative flex min-h-full min-w-0 flex-col gap-2 text-sm text-text"
  role="region"
  aria-label={m.tool_file_explorer()}
  ondragenter={dragOver}
  ondragover={dragOver}
  ondragleave={dragLeave}
  ondrop={drop}
>
  {#if dragging}
    <div
      class="pointer-events-none absolute inset-0 z-30 flex flex-col items-center justify-center gap-2 rounded border-2 border-dashed border-accent bg-bg/85 p-4 text-center"
    >
      <Upload class="size-6" aria-hidden="true" />
      <span>{m.files_drop_here({ folder: uploadTo })}</span>
    </div>
  {/if}
  <!-- Upload, the section or the search, and the update button, centred -->
  <div class="flex items-center justify-center gap-2">
    {#if managing}
      <button
        type="button"
        class="btn btn-sm btn-icon preset-tonal shrink-0 px-2"
        aria-label={m.files_upload()}
        title={m.files_upload()}
        onclick={() => picker?.click()}
      >
        <Upload class="size-4" aria-hidden="true" />
      </button>
      <input
        bind:this={picker}
        class="hidden"
        type="file"
        multiple
        onchange={(e) => {
          uploadAll(e.currentTarget.files);
          e.currentTarget.value = "";
        }}
      />
    {/if}
    <SegmentedControl value={segment} onValueChange={(d) => d.value && choose(d.value)}>
      <SegmentedControl.Control class="gap-1 p-1" aria-label={m.files_folders()}>
        <SegmentedControl.Indicator />
        {#each SEGMENTS as s (s.value)}
          <SegmentedControl.Item value={s.value} class="btn-sm px-2" title={s.label()}>
            <SegmentedControl.ItemText>
              <s.icon class="size-4" aria-hidden="true" /><span class="sr-only">{s.label()}</span>
            </SegmentedControl.ItemText>
            <SegmentedControl.ItemHiddenInput />
          </SegmentedControl.Item>
        {/each}
      </SegmentedControl.Control>
    </SegmentedControl>
    <RefreshButton resources={[current, ...editing]} icon />
  </div>

  <!-- Where the list is (each folder from the section down to the open one, then the
       new folder button: it adds a crumb to type the name in), or the search field
       with its filter; centred -->
  <div class="flex min-w-0 items-center justify-center gap-2">
    {#if searchOpen}
      <div class="flex min-w-0 items-center gap-2">
        <input
          bind:this={searchField}
          class="input w-64 min-w-0 text-xs"
          type="search"
          placeholder={m.files_search()}
          aria-label={m.files_search()}
          bind:value={query}
        />
        {#if !fixedMode}
          <select
            class="select w-auto shrink-0 text-xs"
            aria-label={m.files_mode()}
            value={chosenMode}
            onchange={(e) => (chosenMode = e.currentTarget.value as FileMode)}
          >
            {#each FILE_MODES as mode (mode.key)}<option value={mode.key}>{mode.label()}</option>{/each}
          </select>
        {/if}
      </div>
    {:else}
      <nav class="flex min-w-0 flex-wrap items-center justify-center gap-0.5 text-xs" aria-label={m.files_folders()}>
        {#each crumbs as c, i (c.path)}
          {#if i > 0}<ChevronRight class="size-3 text-muted" aria-hidden="true" />{/if}
          <button
            type="button"
            class="btn btn-sm max-w-40 px-1 hover:preset-tonal {c.path === folder ? 'font-semibold' : ''}"
            aria-current={c.path === folder ? "location" : undefined}
            onclick={() => open(c.path)}><span class="truncate">{c.name}</span></button
          >
        {/each}
        {#if newFolder !== null}
          <ChevronRight class="size-3 text-muted" aria-hidden="true" />
          <input
            {@attach (el) => el.focus()}
            class="input h-7 w-36 px-1 py-0 text-xs"
            placeholder={m.files_new_folder_name()}
            aria-label={m.files_new_folder_name()}
            bind:value={newFolder}
            onkeydown={(e) => {
              if (e.key === "Enter" && !e.isComposing) {
                e.preventDefault();
                makeFolder();
              } else if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                newFolder = null;
              }
            }}
          />
          <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" aria-label={m.common_ok()} title={m.common_ok()} onclick={makeFolder}>
            <Check class="size-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            class="btn-icon btn-icon-sm hover:preset-tonal"
            aria-label={m.common_cancel()}
            title={m.common_cancel()}
            onclick={() => (newFolder = null)}
          >
            <X class="size-4" aria-hidden="true" />
          </button>
        {:else if managing && root === "my_files"}
          <button
            type="button"
            class="btn-icon btn-icon-sm ml-1 hover:preset-tonal"
            aria-label={m.files_new_folder()}
            title={m.files_new_folder()}
            onclick={() => (newFolder = "")}
          >
            <FolderPlus class="size-4" aria-hidden="true" />
          </button>
        {/if}
      </nav>
    {/if}
  </div>

  {#if error}<p class="text-xs text-error-500">{error}</p>{/if}

  {#if empty && !searching && folder.includes("/")}
    <p class="p-2 text-xs text-muted">{m.files_folder_empty()}</p>
  {:else if empty && !searching}
    <p class="p-2 text-xs text-muted">{m.files_none()}</p>
  {:else if files}
    <!-- Skeleton's table; table-wrap scrolls it, sideways when it is too wide and down
         past a fixed height (rem, not vh: an MCP App's iframe grows with its content,
         so vh would grow with it and the list would get endless again) -->
    <Menu onSelect={(e) => entries.find((x) => x.value === e.value)?.run()}>
    <Menu.ContextTrigger>
      {#snippet element(attributes)}
    <!-- Skeleton types the trigger's attributes for its default <button> -->
    <div {...attributes as HTMLAttributes<HTMLDivElement>} class="table-wrap max-h-[28rem] min-h-0 min-w-0" oncontextmenucapture={onContext}>
      <table class="table text-xs">
        <thead>
          <tr>
            {#each columns as c (c.key)}
              <th class="sticky top-0 z-10 bg-bg px-2 py-1 text-left whitespace-nowrap">
                <button type="button" class="inline-flex items-center gap-0.5 hover:text-text" onclick={() => sortBy(c.key)}>
                  {c.label()}
                  {#if sortKey === c.key}
                    {#if ascending}<ArrowUp class="size-3" aria-label={m.files_ascending()} />{:else}<ArrowDown class="size-3" aria-label={m.files_descending()} />{/if}
                  {/if}
                </button>
              </th>
            {/each}
          </tr>
        </thead>
        <tbody>
          {#each folders as d (d.path)}
            {@render folderRow(d)}
          {/each}
          {#each shown as f (f.path ?? f.sha256)}
            <!-- The whole row is clicked; its name is the button for the keyboard (a
                 click on it reaches the row) -->
            <tr
              data-row={f.path ?? f.sha256}
              class="cursor-pointer {f.sha256 === picked ? 'preset-tonal-primary' : 'hover:preset-tonal'}"
              onclick={() => activate(f)}
            >
              <td class="max-w-64 px-2 py-1">
                <span class="flex min-w-0 items-center gap-2">
                  {#if searchOpen}{@render where(f.folder ?? "")}{/if}
                  <button
                    type="button"
                    class="min-w-0 cursor-pointer truncate text-left"
                    title={rowTitle(f)}
                    aria-pressed={click !== "open" ? f.sha256 === picked : undefined}>{f.name}</button
                  >
                </span>
              </td>
              {#if fixedMode !== "bifti"}<td class="px-2 py-1 whitespace-nowrap text-muted">{f.type ?? "–"}</td>{/if}
              <td class="px-2 py-1 whitespace-nowrap">{formatSize(f.size)}</td>
              <td class="px-2 py-1 whitespace-nowrap">
                {formatTime(f.uploaded_at)}
                {#if f.expires}<span class="block text-muted" title={m.files_expires_hint()}>{m.files_expires({ time: formatTime(f.expires) })}</span>{/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
      {/snippet}
    </Menu.ContextTrigger>
    <Portal>
      <Menu.Positioner>
        <Menu.Content>
          {#each entries as e (e.value)}
            <Menu.Item value={e.value} class="justify-start gap-2 {e.danger ? 'text-error-500' : ''}">
              <e.icon class="size-4 shrink-0" aria-hidden="true" />
              <Menu.ItemText class="text-xs">{e.label}</Menu.ItemText>
            </Menu.Item>
          {/each}
        </Menu.Content>
      </Menu.Positioner>
    </Portal>
    </Menu>
    {#if !shown.length && !folders.length}
      <p class="p-2 text-xs text-muted">
        {searched ? m.files_no_match() : mode === "bifti" ? m.files_no_biftis() : m.files_no_sequences()}
      </p>
    {/if}
  {:else if current?.refreshing}
    <p class="p-2 text-xs text-muted">{m.files_loading()}</p>
  {/if}

  <!-- What the chosen section (or the search) is, at the bottom -->
  <p class="mt-auto text-center text-xs text-muted">{HINTS[segment]()}</p>
</div>

{#snippet where(path: string)}
  <!-- Where a search found it: the symbol of its section -->
  {@const section = sectionOf(path)}
  {#if section}
    <span class="shrink-0 text-muted" title={path}>
      <section.icon class="size-4" aria-hidden="true" /><span class="sr-only">{section.label()}</span>
    </span>
  {/if}
{/snippet}

{#snippet folderRow(d: UserFolder)}
  <tr data-row={d.path} class="cursor-pointer hover:preset-tonal" onclick={() => open(d.path)}>
    <td class="max-w-64 px-2 py-1" colspan={columns.length}>
      <button type="button" class="flex max-w-full cursor-pointer items-center gap-2 text-left">
        {#if searchOpen}{@render where(d.path)}{/if}
        <Folder class="size-4 shrink-0" aria-hidden="true" /><span class="truncate">{rootLabel(d.path) ?? d.name}</span>
      </button>
    </td>
  </tr>
{/snippet}
