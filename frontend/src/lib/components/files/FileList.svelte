<script lang="ts">
  // The user's files as a table: download, name, type, size, uploaded. Every column
  // sorts (click its header). On top, centred, a segmented control picks the section
  // (tmp, projects, my_files: a top folder each) or the search, next to it the update
  // button. Below, centred, the breadcrumb of the open folder, or with the search its
  // field and a dropdown: all files, only the bifti phantoms or only the sequences
  // (the search's filter; a folder shows all). Narrow, the table scrolls sideways.
  // Options (MCP tool open_file_list, or set by a parent): `mode` fixes the filter,
  // for the folders too, and there is no dropdown (bifti: no type column), `download` the download buttons.
  // Clicking a name: `"name": <sha256>` to the chat (website: copied, with a notice);
  // with a session in bifti mode instead the file becomes the session's phantom, in
  // sequence mode its sequence (its button filled). `select` (phantom and sequence
  // browser) picks it also into a local selection.
  // Sections: tmp (uploads and tool results, gone a day after their last use), projects
  // (anyfield's, one folder per project) and my_files (the user's own); a breadcrumb
  // leads back. The search finds files in every folder. `manage` (default:
  // unless `select`) adds the actions each folder allows: tmp keep (into my_files) and
  // delete; my_files new folder, rename, move, delete; projects copy into my_files.
  // Bump `reload` to load the list again (e.g. after an upload). The list shows at
  // once from the browser's cache; the update button loads it again. An action shows
  // at once (applyEdit on the list shown), runs, then the list loads again in the
  // background (the update button turns until it is in).
  import { m } from "../../../paraglide/messages.js";
  import ArrowDown from "@lucide/svelte/icons/arrow-down";
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import Copy from "@lucide/svelte/icons/copy";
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
  import { SegmentedControl } from "@skeletonlabs/skeleton-svelte";
  import { askConfirm, askText } from "../../dialog.svelte";
  import { toaster } from "../../toast";
  import {
    applyEdit,
    FILE_MODES,
    folderRoot,
    formatSize,
    formatTime,
    sortFiles,
    type FileEdit,
    type FileMode,
    type Section,
    type SortKey,
  } from "../../files";
  import { isCas, phantomPatch } from "../../phantom";
  import { tick, untrack } from "svelte";
  import { casSequence, isCasSequence, sequencePatch } from "../../sequence";
  import type { Resource } from "../../state/resource.svelte";
  import type { Selection } from "../../state/selection";
  import type { FileAction, FolderListing, UserFile, UserFolder } from "../../types";
  import RefreshButton from "../RefreshButton.svelte";
  import FileName from "./FileName.svelte";

  let {
    sel,
    reload = 0,
    mode: fixedMode,
    download: showDownload = true,
    select,
    manage,
    folder: startFolder = "",
  }: {
    sel: Selection;
    reload?: number;
    /** Fixed: folders and search show only these, no dropdown (bifti: no type column). */
    mode?: FileMode | null;
    /** Show the download buttons. */
    download?: boolean;
    /** A click in bifti or sequence mode picks the phantom or sequence, also without a
     * session (default: with one). */
    select?: boolean;
    /** Show the actions of each folder (default: unless `select`). */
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
  /** What a click on a name does: pick it as the mode's state field, or hand it to the chat. */
  const click = $derived(
    mode !== "all" && (select ?? !!sel.sessionKey) ? (mode === "bifti" ? "phantom" : "sequence") : "chat",
  );
  const phantomSha = $derived(sel.state?.phantom && isCas(sel.state.phantom) ? sel.state.phantom.sha256 : null);
  const sequenceSha = $derived(
    sel.state?.sequence && isCasSequence(sel.state.sequence) ? sel.state.sequence.sha256 : null,
  );
  /** The file the state has picked in this mode (its button filled). */
  const picked = $derived(click === "phantom" ? phantomSha : click === "sequence" ? sequenceSha : null);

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

  // After an upload
  $effect(() => {
    if (reload > 0) untrack(reloadAll);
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

  /** Runs an action of `edit_user_files`: the list shown changes at once, the lists load
   * again once it is done (the server has the last word); errors as a notice. */
  async function edit(action: FileAction, items: string[], to?: string, name?: string) {
    const change: FileEdit = { action, items, to, name };
    const shown = current;
    const inSearch = searchOpen;
    const done = sel.client.editUserFiles(action, items, to, name);
    try {
      await (shown ? shown.optimistic((l) => applyEdit(l, change, inSearch), done) : done);
    } catch (e) {
      toaster.error({ title: m.files_edit_failed(), description: e instanceof Error ? e.message : String(e) });
    } finally {
      for (const r of [searchRes, folderRes]) if (r && r !== shown) void r.refresh(true);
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
  async function remove(item: string, name: string) {
    if (await askConfirm({ title: m.files_delete_title({ name }), message: m.files_delete_hint(), confirm: m.files_delete(), danger: true }))
      await edit("delete", [item]);
  }
  async function makeFolder() {
    const name = await askText({ title: m.files_new_folder(), input: "", placeholder: m.files_new_folder_name(), confirm: m.common_ok() });
    if (name?.trim()) await edit("make_folder", [`${folder}/${name.trim()}`]);
  }

  function sortBy(key: SortKey) {
    if (sortKey === key) ascending = !ascending;
    else {
      sortKey = key;
      // Names A→Z, everything else largest/newest first
      ascending = key === "name" || key === "type";
    }
  }

  async function download(f: UserFile) {
    try {
      await sel.client.transport.openLink?.(f.url);
    } catch (e) {
      toaster.error({ title: m.files_download_failed(), description: e instanceof Error ? e.message : String(e) });
    }
  }

</script>

<!-- min-w-0 down to the table-wrap: flex items are otherwise as wide as the table,
     and nothing scrolls -->
<div class="flex min-h-0 min-w-0 flex-col gap-2 text-sm text-text">
  <!-- The section or the search, and the update button, centred -->
  <div class="flex items-center justify-center gap-2">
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
    <RefreshButton resources={[current]} icon />
  </div>

  <!-- Where the list is (each folder from the section down to the open one), or the
       search field with its filter; centred, a new folder at the right -->
  <div class="grid grid-cols-[1fr_auto_1fr] items-center gap-2">
    <span></span>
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
      </nav>
    {/if}
    <div class="justify-self-end">
      {#if managing && !searchOpen && root === "my_files"}
        <button type="button" class="btn-icon btn-icon-sm preset-tonal" aria-label={m.files_new_folder()} title={m.files_new_folder()} onclick={makeFolder}>
          <FolderPlus class="size-4" aria-hidden="true" />
        </button>
      {/if}
    </div>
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
    <div class="table-wrap max-h-[28rem] min-h-0 min-w-0">
      <table class="table text-xs">
        <thead>
          <tr>
            {#if showDownload}<th class="sticky top-0 z-10 w-0 bg-bg px-2 py-1 text-left"><span class="sr-only">{m.files_download()}</span></th>{/if}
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
            {#if managing}<th class="sticky top-0 z-10 w-0 bg-bg px-2 py-1"><span class="sr-only">{m.files_actions()}</span></th>{/if}
          </tr>
        </thead>
        <tbody>
          {#each folders as d (d.path)}
            {@render folderRow(d)}
          {/each}
          {#each shown as f (f.path ?? f.sha256)}
            <tr>
              {#if showDownload}
                            <td class="px-2 py-1">
                  {#if chat}
                    <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" aria-label={m.files_download_name({ name: f.name })} title={m.files_download()} onclick={() => download(f)}>
                      <Download class="size-4" aria-hidden="true" />
                    </button>
                  {:else}
                    <a class="btn-icon btn-icon-sm hover:preset-tonal" href={f.url} download={f.name} aria-label={m.files_download_name({ name: f.name })} title={m.files_download()}>
                      <Download class="size-4" aria-hidden="true" />
                    </a>
                  {/if}
                </td>
              {/if}
              <td class="max-w-64 px-2 py-1">
                {#if click !== "chat"}
                  <button
                    type="button"
                    class="btn btn-sm max-w-full justify-start {f.sha256 === picked ? 'preset-filled-primary-500' : 'preset-tonal'}"
                    title={click === "phantom" ? m.files_pick_phantom() : m.files_pick_sequence()}
                    aria-pressed={f.sha256 === picked}
                    onclick={() => pick(f)}><span class="truncate">{f.name}</span></button
                  >
                {:else}
                  <FileName client={sel.client} name={f.name} sha256={f.sha256} />
                {/if}
              </td>
              {#if fixedMode !== "bifti"}<td class="px-2 py-1 whitespace-nowrap text-muted">{f.type ?? "–"}</td>{/if}
              <td class="px-2 py-1 whitespace-nowrap">{formatSize(f.size)}</td>
              <td class="px-2 py-1 whitespace-nowrap">
                {formatTime(f.uploaded_at)}
                {#if f.expires}<span class="block text-muted" title={m.files_expires_hint()}>{m.files_expires({ time: formatTime(f.expires) })}</span>{/if}
              </td>
              {#if managing}<td class="px-2 py-1 whitespace-nowrap">{@render fileActions(f)}</td>{/if}
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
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

{#snippet iconButton(label: string, onclick: () => void, Icon: typeof Pin)}
  <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" aria-label={label} title={label} {onclick}>
    <Icon class="size-4" aria-hidden="true" />
  </button>
{/snippet}

{#snippet fileActions(f: UserFile)}
  {@const where = folderRoot(f.folder ?? "")}
  {#if where === "tmp"}
    {@render iconButton(m.files_keep(), () => keep(f), Pin)}
    {@render iconButton(m.files_delete(), () => remove(f.path!, f.name), Trash)}
  {:else if where === "my_files"}
    {@render iconButton(m.files_rename(), () => rename(f.path!, f.name), Pencil)}
    {@render iconButton(m.files_move(), () => move(f), FolderInput)}
    {@render iconButton(m.files_delete(), () => remove(f.path!, f.name), Trash)}
  {:else if where === "projects"}
    {@render iconButton(m.files_copy_to_my_files(), () => copy(f), Copy)}
  {/if}
{/snippet}

{#snippet folderRow(d: UserFolder)}
  <tr>
    {#if showDownload}<td></td>{/if}
    <td class="max-w-64 px-2 py-1" colspan={columns.length}>
      <button type="button" class="btn btn-sm max-w-full justify-start hover:preset-tonal" onclick={() => open(d.path)}>
        <Folder class="size-4 shrink-0" aria-hidden="true" /><span class="truncate">{rootLabel(d.path) ?? d.name}</span>
      </button>
    </td>
    {#if managing}
      <td class="px-2 py-1 whitespace-nowrap">
        {#if folderRoot(d.path) === "my_files" && d.path !== "my_files"}
          {@render iconButton(m.files_rename(), () => rename(d.path, d.name), Pencil)}
          {@render iconButton(m.files_delete(), () => remove(d.path, d.name), Trash)}
        {/if}
      </td>
    {/if}
  </tr>
{/snippet}
