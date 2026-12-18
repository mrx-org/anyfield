<script lang="ts">
  // The sequence browser: a tab per sequence source of the session's sources.toml
  // (state `sources`, null: the default; list_sequence_sources) with its files,
  // sequence functions and protocols as a tree (lib/sequence.ts sequenceTree),
  // and a tab for the user's sequence files in the gateway's CAS (file_explorer fixed to
  // sequences). Picking a sequence or a protocol (or a .seq file) makes it the
  // sequence (state field `sequence`); a file is never picked. There is always one:
  // without, the first sequence of the first source is chosen. A sequence with
  // protocols is not chosen itself: its "Default" protocol, first below it, is the
  // sequence with its defaults. A click on a sequence or protocol chooses it; a file of the source has a button for its source code (an
  // edited copy is saved to the CAS and chosen), a sequence or protocol one for its
  // docstring. Hovering a sequence or protocol shows its docstring (Markdown, from the
  // listing) in a tooltip, a file its name. A chosen sequence keeps its source
  // pinned (the listing's `source`). Sources and files come
  // from the MRX gateway's sequence tools; a CAS .py/.ipynb picked without function
  // gets its function picked here; its docstring and parameters are the protocol
  // tool's. The chosen sequence's name and origin sit in a panel; "Sources" to its
  // right opens the sources.toml to edit and save (SourcesEditor). The icon button beside it reloads
  // the sources and the open source's files. Each source tab reloads its own files
  // from the button next to the search. Sources and files show at once from the
  // browser's cache; a click loads them again past the cache.
  // A chosen sequence's geometry (its own FoV and FoE, get_sequence_geometry) is computed
  // at once, so that the planners have it; its warnings show as toasts.
  // Bound to a Selection: a session or local (MCP App without session, result back
  // to the chat).
  import { m } from "../../../paraglide/messages.js";
  import {
    Tabs,
    TreeView,
    createTreeViewCollection,
  } from "@skeletonlabs/skeleton-svelte";
  import { onDestroy, untrack } from "svelte";
  import { SequenceGeometry } from "../../state/geometry.svelte";
  import {
    ancestorIds,
    branchIds,
    firstChoosable,
    isCasSequence,
    nodeChoice,
    NOTEBOOK_FUNC,
    sameSequence,
    seqNodeId,
    sequenceLabel,
    sequencePatch,
    sequenceSource,
    sequenceTree,
    sourcePath,
    type SeqNode,
  } from "../../sequence";
  import type { Resource } from "../../state/resource.svelte";
  import type { Selection } from "../../state/selection";
  import type { CasSequenceFunctions, SeqSource, SequenceChoice, SequenceFile, SequenceListing, SequenceSource, SequenceSources } from "../../types";
  import FileExplorer from "../files/FileExplorer.svelte";
  import Markdown from "../Markdown.svelte";
  import RefreshButton from "../RefreshButton.svelte";
  import Tip from "../Tip.svelte";
  import ToolFrame from "../ToolFrame.svelte";
  import SequenceCode from "./SequenceCode.svelte";
  import SequenceDetail from "./SequenceDetail.svelte";
  import SourcesEditor from "./SourcesEditor.svelte";
  import AudioLines from "@lucide/svelte/icons/audio-lines";
  import AudioWaveform from "@lucide/svelte/icons/audio-waveform";
  import Code from "@lucide/svelte/icons/code";
  import FileChartLine from "@lucide/svelte/icons/file-chart-line";
  import FileCode from "@lucide/svelte/icons/file-code";
  import FileCog from "@lucide/svelte/icons/file-cog";
  import FileX from "@lucide/svelte/icons/file-x";
  import Info from "@lucide/svelte/icons/info";
  import ListChecks from "@lucide/svelte/icons/list-checks";
  import NotebookText from "@lucide/svelte/icons/notebook-text";
  import Package from "@lucide/svelte/icons/package";

  let { sel }: { sel: Selection } = $props();

  /** Value of the CAS tab (no source name starts with "@"). */
  const CAS = "@cas";
  /** The session's sources.toml (null: the default sources). */
  const sourcesSha = $derived(sel.state?.sources?.sha256 ?? null);
  /** Its sources (set in an effect: a resource starts loading). */
  let sourcesRes = $state<Resource<SequenceSources> | null>(null);
  $effect(() => {
    if (sel.state) sourcesRes = sel.client.sequenceSources(sourcesSha);
  });
  const sources = $derived<SequenceSource[] | null>(sourcesRes?.data?.sources ?? null);
  const sourcesError = $derived(sourcesRes && !sourcesRes.data ? sourcesRes.error : null);
  /** The files of the shown source (set in an effect: a resource starts loading). */
  let filesRes = $state<Resource<SequenceListing> | null>(null);
  const files = $derived(filesRes?.data?.files ?? null);
  /** The shown source, pinned (what a chosen sequence keeps). */
  const pinned = $derived<SeqSource | null>(filesRes?.data?.source ?? null);
  const filesError = $derived(filesRes && !filesRes.data ? filesRes.error : null);
  /** Sources whose tree was unfolded once (on its first list). */
  const unfolded = new Set<string>();
  let query = $state("");
  let expanded = $state<string[]>([]);
  /** The functions of a CAS file chosen without one. */
  let casFunctions = $state<CasSequenceFunctions | null>(null);
  let funcsError = $state<string | null>(null);
  /** Open tab: a source or the CAS; follows the sequence chosen (here, by the AI, elsewhere). */
  let tab = $state<string>("");
  let shownFor: string | null = null;
  /** The sources editor (TOML) is open. */
  let sourcesOpen = $state(false);
  /** The sequence or protocol whose docstring is shown in a dialog. */
  let detail = $state<{ source: string; pinned: SeqSource; node: SeqNode } | null>(null);
  /** The file whose source code is open in the editor. */
  let code = $state<{ source: string; pinned: SeqSource; file: SequenceFile } | null>(null);
  /** Choosing the default sequence is under way. */
  let defaulting = false;

  const current = $derived<SequenceChoice | null>(sel.state?.sequence ?? null);
  const currentTab = $derived(current ? (isCasSequence(current) ? CAS : current.source) : null);

  // The first tab: the chosen sequence's, else the first source (none: the CAS)
  $effect(() => {
    if (tab) return;
    if (sources) tab = currentTab ?? sources[0]?.name ?? CAS;
    else if (sourcesError) tab = CAS;
  });

  // Whenever another sequence is chosen, open the tab it comes from (once per change)
  $effect(() => {
    const id = current ? `${currentTab}|${sequenceLabel(current)}` : null;
    if (!id || id === shownFor) return;
    shownFor = id;
    tab = currentTab!;
  });

  // A CAS .py/.ipynb without function: its functions, to pick one
  const needsFunc = $derived(!!current && isCasSequence(current) && current.type !== "seq" && !current.func);
  $effect(() => {
    const s = current;
    const pickFunc = needsFunc;
    casFunctions = null;
    funcsError = null;
    if (!s || !pickFunc || !isCasSequence(s)) return;
    let stale = false;
    sel.client.listCasSequenceFunctions(s.sha256).then(
      (f) => {
        if (!stale) casFunctions = f;
      },
      (e) => {
        if (!stale) funcsError = message(e);
      },
    );
    return () => {
      stale = true;
    };
  });

  function pickCasFunc(func: string) {
    if (current && isCasSequence(current)) sel.patch({ sequence: sequencePatch({ ...current, func }) });
  }

  // The files of the shown source; another source object (its path, ...) is another list
  $effect(() => {
    const source = tab && tab !== CAS ? sources?.find((x) => x.name === tab) : undefined;
    filesRes = source ? sel.client.sequences(source.source) : null;
  });

  // Unfold everything once: a source holds few files, and the leaves are what one picks
  $effect(() => {
    const source = tab;
    if (!files || !source || unfolded.has(source)) return;
    unfolded.add(source);
    const now = untrack(() => expanded);
    expanded = [...new Set([...now, ...branchIds(sequenceTree(source, files))])];
  });

  const nodes = $derived(tab && tab !== CAS && files ? sequenceTree(tab, files, query) : null);
  const tree = $derived(
    nodes
      ? createTreeViewCollection<SeqNode>({
          nodeToValue: (n) => n.id,
          nodeToString: (n) => n.name,
          isNodeDisabled: (n) => !!n.file?.error,
          rootNode: { id: "root", name: "", kind: "root", children: nodes },
        })
      : null,
  );
  // Always the chosen sequence or protocol: a click on a file only folds it
  const selected = $derived(current && !isCasSequence(current) ? [seqNodeId(current.source, current.name, current.func)] : []);

  // The chosen node stays visible, and a search shows its hits: unfold what holds them
  $effect(() => {
    if (!nodes) return;
    const open = [...(selected[0] ? ancestorIds(nodes, selected[0]) : []), ...(query.trim() ? branchIds(nodes) : [])];
    const now = untrack(() => expanded);
    if (open.some((id) => !now.includes(id))) expanded = [...new Set([...now, ...open])];
  });

  // svelte-ignore state_referenced_locally
  const geometry = new SequenceGeometry(sel.client);
  onDestroy(() => geometry.destroy());
  $effect(() => {
    const s = sel.state;
    // Only a new sequence (or phantom) asks again, not a moved FoV
    const fov = untrack(() => $state.snapshot(s?.fov));
    if (s?.sequence && fov) geometry.load({ sequence: $state.snapshot(s.sequence), fov, phantom: $state.snapshot(s.phantom) });
  });

  function choose(source: string, n: SeqNode) {
    // Files are not sequences; one the gateway could not read is not picked at all
    const choice = pinned && nodeChoice(source, pinned, n);
    if (!choice || sameSequence(choice, current)) return;
    sel.patch({ sequence: sequencePatch(choice) });
  }

  // Never without a sequence (a new session, removed by the AI): the first of the first source
  $effect(() => {
    if (!sel.state || current || !sources?.length || defaulting) return;
    defaulting = true;
    const source = sources[0].name;
    sel.client
      .sequences(sources[0].source)
      .value()
      .then((listed) => {
        const n = firstChoosable(sequenceTree(source, listed.files));
        const choice = n && nodeChoice(source, listed.source, n);
        if (choice && !sel.state?.sequence) sel.patch({ sequence: sequencePatch(choice) });
      })
      .catch(() => {})
      .finally(() => (defaulting = false));
  });

  /** After the sources were saved: their files loaded again, past the cache. */
  function reloadFiles(saved: SequenceSources) {
    for (const s of saved.sources) void sel.client.sequences(s.source).refresh();
  }

  /** A notebook's one sequence is the notebook. */
  const label = (n: SeqNode) => (n.isDefault ? m.seq_default_protocol() : n.func === NOTEBOOK_FUNC ? m.seq_notebook() : n.name);

  const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
</script>

<div class="flex h-full flex-col gap-2 overflow-y-auto p-3 text-sm text-text">
  <div class="flex items-center gap-2">
    <div class="card min-w-0 flex-1 px-3 py-1.5">
      {#if current}
        <p class="truncate font-medium" title={sequenceLabel(current)}>{current.func ?? current.name}</p>
        <p class="truncate text-xs text-muted" title={sourcePath(current)}>
          {sequenceSource(current)} · {current.name}
        </p>
      {:else if sel.state}
        <p class="text-xs text-muted">{m.seq_none()}</p>
      {/if}
    </div>
    <RefreshButton icon resources={[sourcesRes, filesRes]} />
    <button
      type="button"
      class="btn btn-sm preset-tonal shrink-0 text-xs"
      title={m.seq_sources_title()}
      onclick={() => (sourcesOpen = true)}
    >
      <FileCog class="size-4" aria-hidden="true" />
      {m.seq_sources()}
    </button>
  </div>
  {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
  {#if sourcesError}<p class="text-xs text-error-500">{sourcesError}</p>{/if}
  {#if !sources && !sourcesError}<p class="text-xs text-muted">{m.seq_loading_sources()}</p>{/if}

  {#if (current && needsFunc) || funcsError}
    <section class="flex flex-col gap-2">
      {#if current && needsFunc}
        <!-- A CAS file picked without function: pick it here -->
        <div class="flex flex-col gap-1">
          <span class="text-xs text-muted">{m.seq_pick_func()}</span>
          {#if casFunctions}
            <div class="flex flex-wrap gap-1">
              {#each casFunctions.functions as fn (fn)}
                <Tip>
                  <button type="button" class="btn btn-sm preset-outlined-surface-300-700 text-xs" onclick={() => pickCasFunc(fn)}
                    >{fn}</button
                  >
                  {#snippet content()}{@render docTip(casFunctions?.docs?.[fn])}{/snippet}
                </Tip>
              {:else}
                <span class="text-xs text-muted">{m.seq_no_functions()}</span>
              {/each}
            </div>
          {:else if !funcsError}
            <span class="text-xs text-muted">{m.seq_loading()}</span>
          {/if}
        </div>
      {/if}
      {#if funcsError}<p class="text-xs text-error-500">{funcsError}</p>{/if}
    </section>
  {/if}

  <SourcesEditor {sel} bind:open={sourcesOpen} onsaved={reloadFiles} />
  <SequenceDetail client={sel.client} source={detail?.source ?? ""} pinned={detail?.pinned ?? null} node={detail?.node ?? null} onclose={() => (detail = null)} />
  <SequenceCode {sel} source={code?.source ?? ""} pinned={code?.pinned ?? null} file={code?.file ?? null} onclose={() => (code = null)} />

  {#if tab}
    <Tabs value={tab} onValueChange={(d) => (tab = d.value)}>
      <!-- One tab per source: narrow, the row scrolls sideways -->
      <Tabs.List class="overflow-x-auto text-xs whitespace-nowrap">
        {#each sources ?? [] as s (s.name)}
          <Tabs.Trigger value={s.name} title={s.description || s.source.path}>{s.name}</Tabs.Trigger>
        {/each}
        <Tabs.Trigger value={CAS} title={m.seq_cas_title()}>CAS</Tabs.Trigger>
        <Tabs.Indicator />
      </Tabs.List>
      {#each sources ?? [] as s (s.name)}
        <Tabs.Content value={s.name}>
          {#if tab === s.name}
            <section class="flex flex-col gap-1">
              <span class="truncate text-xs text-muted" title={pinned?.path ?? s.source.path}>{s.description || s.source.path}</span>
              <div class="flex items-center gap-2">
                <input class="input min-w-0 flex-1 text-xs" type="search" placeholder={m.seq_search()} bind:value={query} />
                <RefreshButton resources={[filesRes]} />
              </div>
              {#if filesError}<p class="text-xs text-error-500">{filesError}</p>{/if}
              {#if tree}
                {#if !tree.rootNode.children?.length}
                  <p class="p-2 text-xs text-muted">{query ? m.seq_no_match() : m.seq_empty()}</p>
                {/if}
                <TreeView
                  collection={tree}
                  expandedValue={expanded}
                  onExpandedChange={(d) => (expanded = d.expandedValue)}
                  selectedValue={selected}
                  onSelectionChange={(d) => {
                    const n = d.selectedNodes[0];
                    if (n) choose(s.name, n);
                  }}
                >
                  <TreeView.Tree class="w-full text-xs">
                    {#each tree.rootNode.children ?? [] as node, index (node.id)}
                      {@render treeNode(s.name, node, [index])}
                    {/each}
                  </TreeView.Tree>
                </TreeView>
              {:else if !filesError}
                <p class="text-xs text-muted">{m.seq_loading()}</p>
              {/if}
            </section>
          {/if}
        </Tabs.Content>
      {/each}
      <Tabs.Content value={CAS}>
        <!-- The user's sequence files: file_explorer, fixed to sequences, a click picks the
             file (also without a session); it loads when the tab is first shown -->
        {#if tab === CAS}
          <ToolFrame name="file_explorer"><FileExplorer {sel} mode="sequence" download={false} select /></ToolFrame>
        {/if}
      </Tabs.Content>
    </Tabs>
  {/if}
</div>

{#snippet treeNode(source: string, node: SeqNode, indexPath: number[])}
  <TreeView.NodeProvider value={{ node, indexPath }}>
    {#if node.children}
      <TreeView.Branch>
        <TreeView.BranchControl class="py-1 data-selected:preset-tonal-primary">
          <TreeView.BranchIndicator />
          <TreeView.BranchText class="min-w-0 flex-1">
            <Tip class="flex min-w-0 flex-1 items-center gap-[inherit]">
              {@render icon(node)}
              <span class="truncate">{label(node)}</span>
              {#snippet content()}{@render nodeTip(node)}{/snippet}
            </Tip>
          </TreeView.BranchText>
          {@render actions(source, node, indexPath)}
        </TreeView.BranchControl>
        <TreeView.BranchContent>
          <TreeView.BranchIndentGuide />
          {#each node.children as child, childIndex (child.id)}
            {@render treeNode(source, child, [...indexPath, childIndex])}
          {/each}
        </TreeView.BranchContent>
      </TreeView.Branch>
    {:else if node.kind === "file" && node.file?.error}
      <TreeView.Item class="py-1 text-muted">
        <Tip class="flex min-w-0 flex-1 items-center gap-[inherit]">
          {@render icon(node)}
          <span class="min-w-0 flex-1 truncate">{label(node)} <span class="text-error-500">· {node.file.error}</span></span>
          {#snippet content()}{@render nodeTip(node)}{/snippet}
        </Tip>
        {@render actions(source, node, indexPath)}
      </TreeView.Item>
    {:else}
      <TreeView.Item class="py-1 data-selected:preset-tonal-primary">
        <Tip class="flex min-w-0 flex-1 items-center gap-[inherit]">
          {@render icon(node)}
          <span class="min-w-0 flex-1 truncate">{label(node)}</span>
          {#snippet content()}{@render nodeTip(node)}{/snippet}
        </Tip>
        {@render actions(source, node, indexPath)}
      </TreeView.Item>
    {/if}
  </TreeView.NodeProvider>
{/snippet}

<!-- The tooltip of a tree row: a file's URL (or why it cannot be read), a sequence's
     or protocol's docstring -->
{#snippet nodeTip(node: SeqNode)}
  {#if node.kind === "file"}
    <span class="break-all" class:text-error-500={!!node.file?.error}>{node.file?.error ?? node.file?.name}</span>
  {:else}
    {@render docTip(node.func ? node.file?.docs?.[node.func] : undefined)}
  {/if}
{/snippet}

{#snippet docTip(doc: string | undefined)}
  {#if doc}
    <Markdown source={doc} openLink={sel.client.openLink} />
  {:else}
    <span class="text-muted">{m.seq_no_doc()}</span>
  {/if}
{/snippet}

<!-- Files by their kind, sequences (with protocols: another) and protocols as in the tools that show them -->
{#snippet icon(node: SeqNode)}
  {@const cls = "size-3.5 shrink-0 text-muted"}
  {#if node.kind === "seq"}
    <AudioWaveform class={cls} aria-hidden="true" />
  {:else if node.kind === "group"}
    <AudioLines class={cls} aria-hidden="true" />
  {:else if node.kind === "prot"}
    <ListChecks class={cls} aria-hidden="true" />
  {:else if node.file?.error}
    <FileX class={cls} aria-hidden="true" />
  {:else if node.file?.type === "ipynb"}
    <NotebookText class={cls} aria-hidden="true" />
  {:else if node.file?.type === "seq"}
    <FileChartLine class={cls} aria-hidden="true" />
  {:else if node.file?.type === "module"}
    <Package class={cls} aria-hidden="true" />
  {:else}
    <FileCode class={cls} aria-hidden="true" />
  {/if}
{/snippet}

<!-- Inline, inside the row: a click must not also reach the row (fold, choose).
     The source code belongs to a file of the source, the docstring to a function. -->
{#snippet actions(source: string, node: SeqNode, indexPath: number[])}
  <span class="ml-auto flex shrink-0 items-center gap-0.5">
    {#if node.kind === "file" && node.file && pinned && indexPath.length === 1}
      {@const file = node.file}
      {@const at = pinned}
      <button
        type="button"
        class="btn-icon size-6 p-0 text-muted hover:preset-tonal"
        aria-label={m.seq_code()}
        title={m.seq_code()}
        onclick={(e) => {
          e.stopPropagation();
          code = { source, pinned: at, file };
        }}
        onkeydown={(e) => e.stopPropagation()}
      >
        <Code class="size-3.5" aria-hidden="true" />
      </button>
    {/if}
    {#if (node.kind === "seq" || node.kind === "prot") && pinned}
      {@const at = pinned}
      <button
        type="button"
        class="btn-icon size-6 p-0 text-muted hover:preset-tonal"
        aria-label={m.seq_info()}
        title={m.seq_info()}
        onclick={(e) => {
          e.stopPropagation();
          detail = { source, pinned: at, node };
        }}
        onkeydown={(e) => e.stopPropagation()}
      >
        <Info class="size-3.5" aria-hidden="true" />
      </button>
    {/if}
  </span>
{/snippet}
