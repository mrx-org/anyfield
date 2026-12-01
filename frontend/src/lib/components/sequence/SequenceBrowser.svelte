<script lang="ts">
  // The sequence browser: a tab per sequence source (list_sequence_sources) with its
  // files, sequence functions and protocols as a tree (lib/sequence.ts sequenceTree),
  // and a tab for the user's sequence files in the gateway's CAS (file_list fixed to
  // sequences). Picking a sequence or a protocol (or a .seq file) makes it the
  // sequence (state field `sequence`); a file is never picked. Sources, files and
  // the chosen sequence's properties (docstring, parameters with defaults) come from
  // the MRX gateway's sequence tools; a CAS .py/.ipynb picked without function gets
  // its function picked here. "Sources" opens the sources as TOML text to edit.
  // Bound to a Selection: a session or local (MCP App without session, result back
  // to the chat).
  import { m } from "../../../paraglide/messages.js";
  import {
    Collapsible,
    Tabs,
    TreeView,
    createTreeViewCollection,
  } from "@skeletonlabs/skeleton-svelte";
  import { onMount, untrack } from "svelte";
  import {
    ancestorIds,
    branchIds,
    docSummary,
    formatDefault,
    isCasSequence,
    sameSequence,
    seqNodeId,
    sequenceLabel,
    sequencePatch,
    sequenceSource,
    sequenceTree,
    type SeqNode,
  } from "../../sequence";
  import type { Selection } from "../../state/selection";
  import type { CasSequenceFunctions, SequenceChoice, SequenceFile, SequenceParams, SequenceSource } from "../../types";
  import FileList from "../files/FileList.svelte";
  import ToolFrame from "../ToolFrame.svelte";
  import SourcesEditor from "./SourcesEditor.svelte";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import FileCog from "@lucide/svelte/icons/file-cog";
  import X from "@lucide/svelte/icons/x";

  let { sel }: { sel: Selection } = $props();

  /** Value of the CAS tab (no source name starts with "@"). */
  const CAS = "@cas";
  let sources = $state<SequenceSource[] | null>(null);
  let sourcesError = $state<string | null>(null);
  /** Files per source, loaded when its tab is first shown. */
  let files = $state<Record<string, SequenceFile[]>>({});
  let filesError = $state<Record<string, string>>({});
  let query = $state("");
  let expanded = $state<string[]>([]);
  /** Properties folded out: per view (device), not in the state. */
  let propsOpen = $state(true);
  /** Properties of the chosen sequence, or the functions of a CAS file chosen without one. */
  let seqProps = $state<SequenceParams | null>(null);
  let casFunctions = $state<CasSequenceFunctions | null>(null);
  let propsError = $state<string | null>(null);
  /** Open tab: a source or the CAS; follows the sequence chosen (here, by the AI, elsewhere). */
  let tab = $state<string>("");
  let shownFor: string | null = null;
  /** The sources editor (TOML) is open. */
  let sourcesOpen = $state(false);

  const current = $derived<SequenceChoice | null>(sel.state?.sequence ?? null);
  const currentTab = $derived(current ? (isCasSequence(current) ? CAS : current.source) : null);

  onMount(async () => {
    try {
      sources = await sel.client.listSequenceSources();
      if (!tab) tab = currentTab ?? sources[0]?.source ?? CAS;
    } catch (e) {
      sourcesError = message(e);
      tab = CAS;
    }
  });

  // Whenever another sequence is chosen, open the tab it comes from (once per change)
  $effect(() => {
    const id = current ? `${currentTab}|${sequenceLabel(current)}` : null;
    if (!id || id === shownFor) return;
    shownFor = id;
    tab = currentTab!;
  });

  // The chosen sequence's properties; a CAS .py/.ipynb without function: its functions
  const needsFunc = $derived(!!current && isCasSequence(current) && current.type !== "seq" && !current.func);
  $effect(() => {
    const s = current;
    const pickFunc = needsFunc;
    seqProps = null;
    casFunctions = null;
    propsError = null;
    if (!s) return;
    let stale = false;
    const fail = (e: unknown) => {
      if (!stale) propsError = message(e);
    };
    if (pickFunc && isCasSequence(s)) {
      sel.client.listCasSequenceFunctions(s.sha256).then((f) => {
        if (!stale) casFunctions = f;
      }, fail);
    } else {
      sel.client.getSequenceParams(s).then((p) => {
        if (!stale) seqProps = p;
      }, fail);
    }
    return () => {
      stale = true;
    };
  });

  function pickCasFunc(func: string) {
    if (current && isCasSequence(current)) sel.patch({ sequence: sequencePatch({ ...current, func }) });
  }

  // The files of the shown source, once
  $effect(() => {
    const source = tab;
    if (!source || source === CAS || files[source] || filesError[source]) return;
    sel.client.listSequences(source).then(
      (listed) => {
        files = { ...files, [source]: listed };
        // Unfold everything: a source holds few files, and the leaves are what one picks
        expanded = [...new Set([...expanded, ...branchIds(sequenceTree(source, listed))])];
      },
      (e) => (filesError = { ...filesError, [source]: message(e) }),
    );
  });

  const nodes = $derived(tab && tab !== CAS && files[tab] ? sequenceTree(tab, files[tab], query) : null);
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
  const selected = $derived(current && !isCasSequence(current) ? [seqNodeId(current.source, current.url, current.func)] : []);

  // The chosen node stays visible, and a search shows its hits: unfold what holds them
  $effect(() => {
    if (!nodes) return;
    const open = [...(selected[0] ? ancestorIds(nodes, selected[0]) : []), ...(query.trim() ? branchIds(nodes) : [])];
    const now = untrack(() => expanded);
    if (open.some((id) => !now.includes(id))) expanded = [...new Set([...now, ...open])];
  });

  function choose(source: string, n: SeqNode) {
    // Files are not sequences; one the gateway could not read is not picked at all
    if ((n.kind !== "seq" && n.kind !== "prot") || !n.file || n.file.error) return;
    const choice: SequenceChoice = { source, type: n.file.type, url: n.file.url, name: n.file.name, func: n.func ?? null };
    if (sameSequence(choice, current)) return;
    sel.patch({ sequence: sequencePatch(choice) });
  }

  const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  <section class="flex flex-col gap-2">
    <h2 class="text-xs font-semibold uppercase tracking-wide text-muted">{m.seq_heading()}</h2>
    {#if current}
      <div class="flex items-center gap-2">
        <div class="flex min-w-0 flex-1 flex-col">
          <span class="truncate font-medium" title={sequenceLabel(current)}>{current.func ?? current.name}</span>
          <span class="truncate text-xs text-muted" title={isCasSequence(current) ? current.sha256 : current.url}>
            {sequenceSource(current)} · {current.name}
          </span>
        </div>
        <button
          type="button"
          class="btn-icon btn-icon-sm hover:preset-tonal shrink-0"
          aria-label={m.seq_deselect()}
          title={m.seq_deselect()}
          onclick={() => sel.patch({ sequence: null })}
        >
          <X class="size-4" aria-hidden="true" />
        </button>
      </div>
    {:else if sel.state}
      <span class="text-xs text-muted">{m.seq_none()}</span>
    {/if}
    {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}

    {#if current && needsFunc}
      <!-- A CAS file picked without function: pick it here -->
      <div class="flex flex-col gap-1">
        <span class="text-xs text-muted">{m.seq_pick_func()}</span>
        {#if casFunctions}
          <div class="flex flex-wrap gap-1">
            {#each casFunctions.functions as fn (fn)}
              <button
                type="button"
                class="btn btn-sm preset-outlined-surface-300-700 text-xs"
                title={casFunctions.docs?.[fn]}
                onclick={() => pickCasFunc(fn)}>{fn}</button
              >
            {:else}
              <span class="text-xs text-muted">{m.seq_no_functions()}</span>
            {/each}
          </div>
        {:else if !propsError}
          <span class="text-xs text-muted">{m.seq_loading()}</span>
        {/if}
      </div>
    {:else if current}
      <Collapsible open={propsOpen} onOpenChange={(d) => (propsOpen = d.open)}>
        <Collapsible.Trigger class="btn btn-sm preset-outlined-surface-300-700 w-full justify-start text-xs">
          <ChevronRight class="size-4 transition-transform {propsOpen ? 'rotate-90' : ''}" aria-hidden="true" />
          {m.seq_properties()}
        </Collapsible.Trigger>
        <Collapsible.Content class="mt-2 flex flex-col gap-2">
          {#if propsOpen}
            {#if seqProps}
              {#if docSummary(seqProps.doc)}<p class="text-xs text-muted">{docSummary(seqProps.doc)}</p>{/if}
              {#if seqProps.params.length}
                <table class="table text-xs">
                  <thead>
                    <tr><th>{m.seq_param()}</th><th>{m.common_default()}</th></tr>
                  </thead>
                  <tbody>
                    {#each seqProps.params as p (p.name)}
                      <tr title={[p.type, p.doc].filter(Boolean).join(" · ")}>
                        <td class="font-mono">{p.name}</td>
                        {#if p.type === "unknown"}
                          <td class="font-mono text-muted italic" title={m.seq_unknown_default()}>
                            {formatDefault(p.default)}
                          </td>
                        {:else}
                          <td class="font-mono break-all">{formatDefault(p.default)}</td>
                        {/if}
                      </tr>
                    {/each}
                  </tbody>
                </table>
              {:else}
                <p class="text-xs text-muted">{m.seq_no_params()}</p>
              {/if}
            {:else if !propsError}
              <p class="text-xs text-muted">{m.seq_loading_params()}</p>
            {/if}
          {/if}
        </Collapsible.Content>
      </Collapsible>
    {/if}
    {#if propsError}<p class="text-xs text-error-500">{propsError}</p>{/if}
  </section>

  <div class="flex items-center gap-2">
    {#if sourcesError}<p class="min-w-0 flex-1 text-xs text-error-500">{sourcesError}</p>{/if}
    {#if !sources && !sourcesError}<p class="min-w-0 flex-1 text-xs text-muted">{m.seq_loading_sources()}</p>{/if}
    <button
      type="button"
      class="btn btn-sm preset-tonal ml-auto shrink-0 text-xs"
      title={m.seq_sources_title()}
      onclick={() => (sourcesOpen = true)}
    >
      <FileCog class="size-4" aria-hidden="true" />
      {m.seq_sources()}
    </button>
  </div>
  <SourcesEditor client={sel.client} bind:open={sourcesOpen} />

  {#if tab}
    <Tabs value={tab} onValueChange={(d) => (tab = d.value)}>
      <!-- One tab per source: narrow, the row scrolls sideways -->
      <Tabs.List class="overflow-x-auto text-xs whitespace-nowrap">
        {#each sources ?? [] as s (s.source)}
          <Tabs.Trigger value={s.source} title={s.description ?? s.origin}>{s.source}</Tabs.Trigger>
        {/each}
        <Tabs.Trigger value={CAS} title={m.seq_cas_title()}>CAS</Tabs.Trigger>
        <Tabs.Indicator />
      </Tabs.List>
      {#each sources ?? [] as s (s.source)}
        <Tabs.Content value={s.source}>
          {#if tab === s.source}
            <section class="flex flex-col gap-1">
              <span class="truncate text-xs text-muted" title={s.origin}>{s.description ?? s.origin}</span>
              <input class="input text-xs" type="search" placeholder={m.seq_search()} bind:value={query} />
              {#if filesError[s.source]}<p class="text-xs text-error-500">{filesError[s.source]}</p>{/if}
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
                    if (n) choose(s.source, n);
                  }}
                >
                  <TreeView.Tree class="w-full text-xs">
                    {#each tree.rootNode.children ?? [] as node, index (node.id)}
                      {@render treeNode(node, [index])}
                    {/each}
                  </TreeView.Tree>
                </TreeView>
              {:else if !filesError[s.source]}
                <p class="text-xs text-muted">{m.seq_loading()}</p>
              {/if}
            </section>
          {/if}
        </Tabs.Content>
      {/each}
      <Tabs.Content value={CAS}>
        <!-- The user's sequence files: file_list, fixed to sequences, a click picks the
             file (also without a session); it loads when the tab is first shown -->
        {#if tab === CAS}
          <ToolFrame name="file_list"><FileList {sel} mode="sequence" download={false} select /></ToolFrame>
        {/if}
      </Tabs.Content>
    </Tabs>
  {/if}
</div>

{#snippet treeNode(node: SeqNode, indexPath: number[])}
  {@const doc = (node.func && node.file?.docs?.[node.func]) || node.file?.url}
  <TreeView.NodeProvider value={{ node, indexPath }}>
    {#if node.children}
      <TreeView.Branch>
        <TreeView.BranchControl class="py-1 data-selected:preset-tonal-primary">
          <TreeView.BranchIndicator />
          <TreeView.BranchText class="min-w-0 flex-1" title={doc}>
            <span class="truncate {node.kind === 'file' ? 'text-muted' : ''}">{node.name}</span>
          </TreeView.BranchText>
        </TreeView.BranchControl>
        <TreeView.BranchContent>
          <TreeView.BranchIndentGuide />
          {#each node.children as child, childIndex (child.id)}
            {@render treeNode(child, [...indexPath, childIndex])}
          {/each}
        </TreeView.BranchContent>
      </TreeView.Branch>
    {:else if node.kind === "file" && node.file?.error}
      <TreeView.Item class="truncate py-1 text-muted" title={node.file.error}>
        {node.name} <span class="text-error-500">· {node.file.error}</span>
      </TreeView.Item>
    {:else}
      <TreeView.Item class="truncate py-1 data-selected:preset-tonal-primary" title={doc}>
        {node.name}
      </TreeView.Item>
    {/if}
  </TreeView.NodeProvider>
{/snippet}
