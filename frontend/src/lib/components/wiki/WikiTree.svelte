<script lang="ts">
  // The wiki's files as a tree with a filter (title or path). At first the top-level
  // folders are open; the folders around the open file and around the filter's hits open too.
  import { TreeView, createTreeViewCollection } from "@skeletonlabs/skeleton-svelte";
  import { untrack } from "svelte";
  import { m } from "../../../paraglide/messages.js";
  import type { WikiListing } from "../../types";
  import { folderIds, wikiTree, type WikiNode } from "../../wiki";
  import { parentFolders } from "../../wiki-paths";
  import WikiFileIcon from "./WikiFileIcon.svelte";
  import { icons } from "../../icons";

  let {
    listing,
    current,
    query = $bindable(),
    expanded = $bindable(),
    onopen,
  }: {
    listing: WikiListing;
    current: string | null;
    query: string;
    /** Open folders; null: not chosen yet. */
    expanded: string[] | null;
    onopen: (path: string) => void;
  } = $props();

  const nodes = $derived(wikiTree(listing, query));
  const tree = $derived(
    createTreeViewCollection<WikiNode>({
      nodeToValue: (n) => n.id,
      nodeToString: (n) => n.name,
      rootNode: { id: "", name: "", children: nodes },
    }),
  );

  $effect(() => {
    const more = [...(current ? parentFolders(current) : []), ...(query.trim() ? folderIds(nodes) : [])];
    untrack(() => {
      const now = expanded ?? nodes.filter((n) => n.children).map((n) => n.id);
      if (!expanded || more.some((id) => !now.includes(id))) expanded = [...new Set([...now, ...more])];
    });
  });
</script>

<input class="input mb-1 shrink-0 text-xs" type="search" placeholder={m.wiki_filter()} aria-label={m.wiki_filter()} bind:value={query} />
<div class="min-h-0 flex-1 overflow-y-auto">
  {#if !nodes.length}
    <p class="p-2 text-xs text-muted">{m.wiki_no_match()}</p>
  {/if}
  <TreeView
    collection={tree}
    expandedValue={expanded ?? []}
    onExpandedChange={(d) => (expanded = d.expandedValue)}
    selectedValue={current ? [current] : []}
    onSelectionChange={(d) => {
      const n = d.selectedNodes[0];
      if (n && !n.children) onopen(n.id);
    }}
  >
    <TreeView.Tree class="w-full text-xs">
      {#each nodes as node, index (node.id)}
        {@render treeNode(node, [index])}
      {/each}
    </TreeView.Tree>
  </TreeView>
</div>

{#snippet treeNode(node: WikiNode, indexPath: number[])}
  <TreeView.NodeProvider value={{ node, indexPath }}>
    {#if node.children}
      <TreeView.Branch>
        <TreeView.BranchControl class="py-1">
          <TreeView.BranchIndicator />
          <TreeView.BranchText class="flex min-w-0 flex-1 items-center gap-1.5">
            <icons.folder class="size-3.5 shrink-0 text-muted" aria-hidden="true" />
            <span class="truncate">{node.name}</span>
          </TreeView.BranchText>
        </TreeView.BranchControl>
        <TreeView.BranchContent>
          <TreeView.BranchIndentGuide />
          {#each node.children as child, i (child.id)}
            {@render treeNode(child, [...indexPath, i])}
          {/each}
        </TreeView.BranchContent>
      </TreeView.Branch>
    {:else}
      <!-- The open file is selected already: a click on it is no change of the selection -->
      <TreeView.Item class="cursor-pointer py-1 data-selected:preset-tonal-primary" onclick={() => node.id === current && onopen(node.id)}>
        <WikiFileIcon path={node.id} />
        <span class="min-w-0 flex-1 truncate" title={node.id}>{node.name}</span>
      </TreeView.Item>
    {/if}
  </TreeView.NodeProvider>
{/snippet}
