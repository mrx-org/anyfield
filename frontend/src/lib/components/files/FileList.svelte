<script lang="ts">
  // The user's files as a table: download, name, type, size, uploaded. Every column
  // sorts (click its header), a search field filters by name and type, a dropdown next
  // to it shows all files or only the bifti phantoms. Narrow, the table scrolls sideways.
  // Options (MCP tool open_file_list, or set by a parent): `mode` fixes the dropdown
  // (bifti: no type column), `download` the download buttons.
  // Clicking a name: `"name": <sha256>` to the chat (website: copied, with a notice);
  // with a session in bifti mode instead the file becomes the session's phantom, in
  // sequence mode its sequence (its button filled). `select` (phantom and sequence
  // browser) picks it also into a local selection.
  // Bump `reload` to load the list again (e.g. after an upload). Opened again, the list
  // this client loaded last shows at once while the server's (cached a few minutes)
  // comes in.
  import { m } from "../../../paraglide/messages.js";
  import ArrowDown from "@lucide/svelte/icons/arrow-down";
  import ArrowUp from "@lucide/svelte/icons/arrow-up";
  import Download from "@lucide/svelte/icons/download";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import { FILE_MODES, filterFiles, formatSize, formatTime, sortFiles, type FileMode, type SortKey } from "../../files";
  import { isCas, phantomPatch } from "../../phantom";
  import { casSequence, isCasSequence, sequencePatch } from "../../sequence";
  import type { Selection } from "../../state/selection";
  import type { UserFile } from "../../types";
  import FileName from "./FileName.svelte";

  let {
    sel,
    reload = 0,
    mode: fixedMode,
    download: showDownload = true,
    select,
  }: {
    sel: Selection;
    reload?: number;
    /** Fixed: the dropdown is disabled (bifti: no type column). */
    mode?: FileMode | null;
    /** Show the download buttons. */
    download?: boolean;
    /** A click in bifti or sequence mode picks the phantom or sequence, also without a
     * session (default: with one). */
    select?: boolean;
  } = $props();

  const ALL_COLUMNS: { key: SortKey; label: () => string }[] = [
    { key: "name", label: m.files_col_name },
    { key: "type", label: m.files_col_type },
    { key: "size", label: m.files_col_size },
    { key: "uploaded_at", label: m.files_col_uploaded },
  ];
  const columns = $derived(fixedMode === "bifti" ? ALL_COLUMNS.filter((c) => c.key !== "type") : ALL_COLUMNS);

  let files = $state<UserFile[] | null>(null);
  let loading = $state(false);
  let error = $state<string | null>(null);
  let query = $state("");
  let chosenMode = $state<FileMode>("all");
  const mode = $derived(fixedMode ?? chosenMode);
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

  const shown = $derived(sortFiles(filterFiles(files ?? [], query), sortKey, ascending));
  const chat = $derived(!!sel.client.transport.openLink);

  // The list of the mode (filtered by the server, list_user_files)
  async function load(refresh = false) {
    const m = mode;
    loading = true;
    error = null;
    try {
      const listed = await sel.client.listUserFiles(m, refresh);
      if (m === mode) files = listed;
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      loading = false;
    }
  }

  // On a new mode: the list loaded last for it at once, then the server's (cached
  // there); after an upload the gateway's
  $effect(() => {
    files = sel.client.userFiles(mode).data ?? null;
    void load(reload > 0);
  });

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
      error = e instanceof Error ? e.message : String(e);
    }
  }

</script>

<!-- min-w-0 down to the table-wrap: flex items are otherwise as wide as the table,
     and nothing scrolls -->
<div class="flex min-h-0 min-w-0 flex-col gap-2 text-sm text-text">
  <div class="flex items-center gap-2">
    <input class="input min-w-0 flex-1 text-xs" type="search" placeholder={m.files_search()} bind:value={query} />
    <select
      class="select w-auto shrink-0 text-xs"
      aria-label={m.files_mode()}
      value={mode}
      disabled={!!fixedMode}
      onchange={(e) => (chosenMode = e.currentTarget.value as FileMode)}
    >
      {#each FILE_MODES as mode (mode.key)}<option value={mode.key}>{mode.label()}</option>{/each}
    </select>
    <button
      type="button"
      class="btn-icon btn-icon-sm hover:preset-tonal shrink-0"
      aria-label={m.files_reload()}
      title={m.files_reload()}
      onclick={() => load(true)}
      disabled={loading}
    >
      <RefreshCw class="size-4 {loading ? 'animate-spin' : ''}" aria-hidden="true" />
    </button>
  </div>

  {#if error}<p class="text-xs text-error-500">{error}</p>{/if}

  {#if files && !files.length}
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
          </tr>
        </thead>
        <tbody>
          {#each shown as f (f.sha256)}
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
              <td class="px-2 py-1 whitespace-nowrap">{formatTime(f.uploaded_at)}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
    {#if !shown.length}
      <p class="p-2 text-xs text-muted">
        {query ? m.files_no_match() : mode === "bifti" ? m.files_no_biftis() : m.files_no_sequences()}
      </p>
    {/if}
  {:else if loading}
    <p class="p-2 text-xs text-muted">{m.files_loading()}</p>
  {/if}
</div>
