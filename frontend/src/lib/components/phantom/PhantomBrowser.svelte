<script lang="ts">
  // The phantom browser: browse the BIfTI catalog or the phantoms in the gateway's
  // CAS and pick one. The CAS tab is the file list (file_list) fixed to the caller's
  // biftis (.zip); a phantom someone shared that is not among them does not show
  // there (see MRX-90).
  // Bound to a Selection: a session or local (MCP App without session, result back
  // to the chat). The phantom preview folds out at the top; folded (the
  // default) it is not rendered, so changing the phantom loads no maps here.
  // Collections and the phantoms of the collections opened show at once from the
  // browser's cache; the update button shows them loading in the background and loads
  // them again on a click.
  import { m } from "../../../paraglide/messages.js";
  import {
    Collapsible,
    Tabs,
    TreeView,
    createTreeViewCollection,
  } from "@skeletonlabs/skeleton-svelte";
  import { untrack } from "svelte";
  import { isCas, phantomPatch, phantomSource } from "../../phantom";
  import { DEFAULT_PHANTOM } from "../../state/patch";
  import type { Resource } from "../../state/resource.svelte";
  import type { Selection } from "../../state/selection";
  import type { CatalogPhantom, PhantomCollection, PhantomTree } from "../../types";
  import FileList from "../files/FileList.svelte";
  import RefreshButton from "../RefreshButton.svelte";
  import ToolFrame from "../ToolFrame.svelte";
  import NiftiViewer from "../viewer/NiftiViewer.svelte";
  import TissueMenu from "./TissueMenu.svelte";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";

  let { sel }: { sel: Selection } = $props();

  /** A catalog node: a collection (children once opened), a group or a phantom file. */
  interface Node {
    id: string;
    name: string;
    kind: "root" | "collection" | "group" | "phantom";
    collection: string;
    /** Phantom: its file name. Group: the file of its default phantom. */
    file?: string;
    description?: string;
    children?: Node[];
    childrenCount?: number;
  }

  const catalog = (children: Node[]) =>
    createTreeViewCollection<Node>({
      nodeToValue: (n) => n.id,
      nodeToString: (n) => n.name,
      rootNode: { id: "root", name: "", kind: "root", collection: "", children },
    });

  // The client stays the same for the life of a page or app (only the selection changes)
  // svelte-ignore state_referenced_locally
  const collectionsRes = sel.client.phantomCollections();
  /** The phantom lists of the collections opened (expanded, or holding the chosen phantom). */
  let opened = $state<Record<string, Resource<PhantomTree>>>({});
  const loaded = $derived(!!collectionsRes.data);
  const tree = $derived(
    catalog(
      (collectionsRes.data ?? []).map((c) => {
        const node = collectionNode(c);
        const list = opened[c.collection]?.data;
        return list ? { ...node, children: phantomNodes(c.collection, list) } : node;
      }),
    ),
  );
  let expanded = $state<string[]>([]);
  const loadError = $derived(
    collectionsRes.data ? (Object.values(opened).find((r) => !r.data && r.error)?.error ?? null) : collectionsRes.error,
  );
  /** Preview folded out: per view (device), not in the state. */
  let previewOpen = $state(false);

  const phantom = $derived(sel.state?.phantom ?? null);
  // The phantom chosen: for `phantom: null` the default one
  const current = $derived(sel.state ? (phantom ?? DEFAULT_PHANTOM) : null);
  const currentCas = $derived(current && isCas(current) ? current : null);
  const currentCatalog = $derived(current && !isCas(current) ? current : null);
  const selected = $derived(currentCatalog ? find(tree.rootNode.children ?? [], currentCatalog).map((n) => n.id) : []);
  let revealed: string | null = null;

  /** Open tab: per view, follows the kind of phantom chosen (here, by the AI, elsewhere). */
  let tab = $state<"catalog" | "cas">("catalog");
  let kindShown: string | null = null;

  // Whenever another phantom is chosen (here, by the AI, on another device), open the tree to it.
  $effect(() => {
    if (loaded && currentCatalog) void reveal(currentCatalog);
  });

  // ... and the tab of its kind, once per change of kind
  $effect(() => {
    if (!current) return;
    const kind = isCas(current) ? "cas" : "catalog";
    if (kind === kindShown) return;
    kindShown = kind;
    tab = kind;
  });

  /** The phantom list of a collection, from now on part of the tree. */
  function open(collection: string): Resource<PhantomTree> {
    const known = untrack(() => opened[collection]);
    if (known) return known;
    const r = sel.client.phantoms(collection);
    opened = { ...untrack(() => opened), [collection]: r };
    return r;
  }

  function onExpanded(ids: string[]) {
    expanded = ids;
    for (const id of ids) if (id.startsWith("c:")) open(id.slice(2));
  }

  async function reveal(choice: CatalogPhantom) {
    const id = `${choice.collection}/${choice.name}`;
    if (revealed === id) return;
    revealed = id;
    if (!collectionsRes.data?.some((c) => c.collection === choice.collection)) return;
    try {
      const nodes = phantomNodes(choice.collection, await open(choice.collection).value());
      const path = [`c:${choice.collection}`, ...(pathTo(nodes, choice.name) ?? [])];
      expanded = [...new Set([...untrack(() => expanded), ...path])];
    } catch {
      // Not revealed: the next run of the effect (state changed) tries again
      if (revealed === id) revealed = null;
    }
  }

  function collectionNode(c: PhantomCollection): Node {
    return {
      id: `c:${c.collection}`,
      name: c.collection,
      kind: "collection",
      collection: c.collection,
      description: c.description,
      childrenCount: c.phantom_count,
    };
  }

  function phantomNodes(collection: string, entries: PhantomTree, path = ""): Node[] {
    return entries.map((e) =>
      typeof e === "string"
        ? { id: `p:${collection}/${path}${e}`, name: e.replace(/\.json$/, ""), kind: "phantom", collection, file: e }
        : {
            id: `g:${collection}/${path}${e.group}`,
            name: e.group,
            kind: "group",
            collection,
            file: e.default,
            children: phantomNodes(collection, e.phantoms, `${path}${e.group}/`),
          },
    );
  }

  /** The phantom nodes for a choice (a file may appear in several groups). */
  function find(nodes: Node[], choice: CatalogPhantom): Node[] {
    return nodes.flatMap((n) =>
      n.kind === "phantom" && n.collection === choice.collection && n.file === choice.name
        ? [n]
        : find(n.children ?? [], choice),
    );
  }

  /** Ids of the groups leading to the first phantom with this file name. */
  function pathTo(nodes: Node[], file: string): string[] | null {
    for (const n of nodes) {
      if (n.kind === "phantom" && n.file === file) return [];
      const below = n.children ? pathTo(n.children, file) : null;
      if (below) return [n.id, ...below];
    }
    return null;
  }

  function choose(name: string | undefined, collection: string) {
    if (!name) return;
    if (currentCatalog === phantom && phantom?.collection === collection && phantom.name === name) return;
    // Another phantom has other tissues: back to all of them
    sel.patch({ phantom: phantomPatch({ collection, name }), tissues: null });
  }

</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  {#if sel.state}
    <Collapsible open={previewOpen} onOpenChange={(d) => (previewOpen = d.open)}>
      <Collapsible.Trigger class="btn btn-sm preset-outlined-surface-300-700 w-full justify-start text-xs">
        <ChevronRight class="size-4 transition-transform {previewOpen ? 'rotate-90' : ''}" aria-hidden="true" />
        {m.common_preview()}
      </Collapsible.Trigger>
      <Collapsible.Content class="mt-2">
        <!-- Only rendered while open: folded, the preview loads nothing -->
        {#if previewOpen}<ToolFrame name="nifti_viewer"><NiftiViewer {sel} embedded /></ToolFrame>{/if}
      </Collapsible.Content>
    </Collapsible>
  {/if}
  <section class="flex flex-col gap-2">
    <h2 class="text-xs font-semibold uppercase tracking-wide text-muted">{m.phantom_heading()}</h2>
    {#if sel.state}
      <div class="flex items-baseline gap-2">
        <span class="truncate font-medium" title={current?.name}>
          {current?.name.replace(/\.(json|zip)$/, "")}{#if !phantom}<span
              class="ml-1 text-xs font-normal text-muted">({m.common_default()})</span>{/if}
        </span>
      </div>
      {#if current}<span class="-mt-1 truncate text-xs text-muted" title={currentCas?.sha256}>{phantomSource(current)}</span>{/if}
      <TissueMenu {sel} />
    {/if}
    {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
  </section>

  <Tabs value={tab} onValueChange={(d) => (tab = d.value as "catalog" | "cas")}>
    <Tabs.List class="text-xs">
      <Tabs.Trigger value="catalog">{m.phantom_catalog()}</Tabs.Trigger>
      <Tabs.Trigger value="cas">CAS</Tabs.Trigger>
      <Tabs.Indicator />
    </Tabs.List>
  <Tabs.Content value="catalog">
  <section class="flex flex-col gap-1">
    <div class="flex items-center gap-2">
      {#if loadError}<p class="min-w-0 flex-1 text-xs text-error-500">{loadError}</p>{/if}
      {#if !loaded && !loadError}<p class="min-w-0 flex-1 text-xs text-muted">{m.phantom_loading_catalog()}</p>{/if}
      <span class="ml-auto"></span>
      <RefreshButton resources={[collectionsRes, ...Object.values(opened)]} />
    </div>
    <TreeView
      collection={tree}
      expandedValue={expanded}
      onExpandedChange={(d) => onExpanded(d.expandedValue)}
      selectedValue={selected}
      onSelectionChange={(d) => {
        const n = d.selectedNodes[0];
        if (n?.kind === "phantom") choose(n.file, n.collection);
      }}
    >
      <TreeView.Tree class="w-full text-xs">
        {#each tree.rootNode.children ?? [] as node, index (node.id)}
          {@render treeNode(node, [index])}
        {/each}
      </TreeView.Tree>
    </TreeView>
  </section>
  </Tabs.Content>
  <Tabs.Content value="cas">
    <!-- The user's bifti phantoms: file_list, fixed to biftis, a click picks the phantom
         (also without a session); it loads when the tab is first shown -->
    {#if tab === "cas"}
      <ToolFrame name="file_list"><FileList {sel} mode="bifti" download={false} select /></ToolFrame>
    {/if}
  </Tabs.Content>
  </Tabs>
</div>

{#snippet treeNode(node: Node, indexPath: number[])}
  <TreeView.NodeProvider value={{ node, indexPath }}>
    {#if node.children || node.childrenCount}
      <TreeView.Branch>
        <TreeView.BranchControl class="py-1">
          {#if node.kind === "collection" && !node.children && opened[node.collection]?.refreshing}
            <!-- Same size as the chevron (size-4), so the row keeps its height while loading -->
            <LoaderCircle class="size-4 shrink-0 animate-spin" aria-hidden="true" />
          {:else}
            <TreeView.BranchIndicator />
          {/if}
          <TreeView.BranchText class="min-w-0 flex-1" title={node.description ?? node.name}>
            <span class="truncate {node.kind === 'collection' ? 'font-medium' : 'text-muted'}">{node.name}</span>
            {#if node.kind === "collection"}
              <span class="ml-auto shrink-0 text-muted">{node.childrenCount}</span>
            {/if}
          </TreeView.BranchText>
          {#if node.kind === "group" && node.file}
            <button
              class="btn btn-sm ml-auto px-1 py-0 text-[10px] text-muted hover:text-accent"
              title={m.phantom_group_default({ file: node.file })}
              onclick={(e) => {
                e.stopPropagation();
                choose(node.file, node.collection);
              }}
              onkeydown={(e) => e.stopPropagation()}
            >{m.common_default()}</button>
          {/if}
        </TreeView.BranchControl>
        <TreeView.BranchContent>
          <TreeView.BranchIndentGuide />
          {#each node.children ?? [] as child, childIndex (child.id)}
            {@render treeNode(child, [...indexPath, childIndex])}
          {/each}
        </TreeView.BranchContent>
      </TreeView.Branch>
    {:else}
      <TreeView.Item class="truncate py-1 data-selected:preset-tonal-primary" title={node.file}>
        {node.name}
      </TreeView.Item>
    {/if}
  </TreeView.NodeProvider>
{/snippet}
