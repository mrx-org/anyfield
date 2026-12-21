<script lang="ts">
  // The wiki: the Anyfield knowledge base (the MRX gateway's knowledge_* tools), to read.
  // Three views to switch between: the files as a tree, a note (WikiNote) and the graph
  // of all links (WikiGraph). A click on a file in the tree or the graph, and on a link
  // in a note, opens it in the reading view; back and forward go through what was read,
  // each at the height it was left. `path` (Note.md or Note.md#Heading) opens on a note.
  // What is read is this view's own, not in a session's state; in a chat without a
  // session the model learns which note the user reads.
  // All views fill the same room and scroll inside it: in an MCP App, which is as tall
  // as its content, a long note would else make the chat as long. There they are given a
  // height; a workspace panel has its own.
  import { SegmentedControl } from "@skeletonlabs/skeleton-svelte";
  import { untrack } from "svelte";
  import { m } from "../../../paraglide/messages.js";
  import { icons } from "../../icons";
  import type { Resource } from "../../state/resource.svelte";
  import type { Selection } from "../../state/selection";
  import type { WikiFile, WikiGraph as Graph, WikiListing } from "../../types";
  import { START_NOTE, wikiPlace, type WikiPlace } from "../../wiki-paths";
  import RefreshButton from "../RefreshButton.svelte";
  import WikiGraph from "./WikiGraph.svelte";
  import WikiNote from "./WikiNote.svelte";
  import WikiTree from "./WikiTree.svelte";

  let { sel, path }: { sel: Selection; path?: string } = $props();

  type View = "tree" | "read" | "graph";
  const VIEWS = [
    { value: "tree", label: m.wiki_tree, icon: icons.wiki_tree },
    { value: "read", label: m.wiki_read, icon: icons.wiki_read },
    { value: "graph", label: m.wiki_graph, icon: icons.wiki_graph },
  ] as const;

  /** A place that was opened, and how far down it was scrolled when left. */
  type Visit = WikiPlace & { scroll: number | null };
  let visits = $state.raw<Visit[]>([]);
  let at = $state(-1);
  const visit = $derived<Visit | undefined>(visits[at]);
  let view = $state<View>("tree");
  /** Kept while another view shows. */
  let query = $state("");
  let expanded = $state<string[] | null>(null);
  let headerOpen = $state(false);
  let images = $state(false);

  // Resources start loading, so they are set in effects
  let files = $state<Resource<WikiListing> | null>(null);
  let graph = $state<Resource<Graph> | null>(null);
  let file = $state<Resource<WikiFile> | null>(null);
  $effect(() => {
    if (view === "tree") files = sel.client.wikiFiles();
    if (view === "graph") graph = sel.client.wikiGraph();
  });
  $effect(() => {
    file = visit ? sel.client.wikiFile(visit.path) : null;
  });
  /** The open file as the wiki names it (an AI may open a note by its bare name). */
  const current = $derived(file?.data?.path ?? visit?.path ?? null);
  const shown = $derived(view === "tree" ? files : view === "graph" ? graph : file);

  function open(to: string, heading: string | null = null) {
    visits = [...visits.slice(0, at + 1), { path: to || current || START_NOTE, heading, scroll: null }];
    at = visits.length - 1;
    view = "read";
  }

  function go(step: number) {
    if (!visits[at + step]) return;
    at += step;
    view = "read";
  }

  function choose(v: View) {
    if (v === "read" && !visit) open(START_NOTE);
    else view = v;
  }

  // The option, also when it changes (the AI opens another note)
  $effect(() => {
    if (!path) return;
    const place = wikiPlace(path);
    untrack(() => open(place.path, place.heading));
  });

  $effect(() => {
    const { setChatContext } = sel.client.transport;
    if (sel.sessionKey || !setChatContext || view !== "read" || !file?.data) return;
    const text = `The user reads "${file.data.path}" in the Anyfield wiki (knowledge_read of the MRX gateway gives its text).`;
    setChatContext.call(sel.client.transport, text).catch(() => {});
  });
</script>

<div class="flex h-full flex-col gap-2 p-3 text-sm text-text">
  <div class="flex items-center gap-2">
    <SegmentedControl value={view} onValueChange={(d) => d.value && choose(d.value as View)}>
      <SegmentedControl.Control class="gap-1 p-1" aria-label={m.wiki_view()}>
        <SegmentedControl.Indicator />
        {#each VIEWS as v (v.value)}
          <SegmentedControl.Item value={v.value} class="btn-sm px-2" title={v.label()}>
            <SegmentedControl.ItemText class="flex items-center gap-1.5 text-xs">
              <v.icon class="size-4" aria-hidden="true" /><span>{v.label()}</span>
            </SegmentedControl.ItemText>
            <SegmentedControl.ItemHiddenInput />
          </SegmentedControl.Item>
        {/each}
      </SegmentedControl.Control>
    </SegmentedControl>
    {#if visits.length > 1}
      <div class="flex">
        <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" title={m.wiki_back()} aria-label={m.wiki_back()} disabled={at <= 0} onclick={() => go(-1)}>
          <icons.wiki_back class="size-4" aria-hidden="true" />
        </button>
        <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" title={m.wiki_forward()} aria-label={m.wiki_forward()} disabled={at >= visits.length - 1} onclick={() => go(1)}>
          <icons.wiki_forward class="size-4" aria-hidden="true" />
        </button>
      </div>
    {/if}
    <RefreshButton icon resources={[shown]} />
  </div>

  <div class="relative min-h-64 flex-1 [.anyfield-dock_&]:min-h-0! [.mcp-app_&]:min-h-[32rem]">
    <div class="absolute inset-0 flex flex-col">
      {#if shown?.error && !shown.data}
        <p class="text-xs text-error-500">{shown.error}</p>
      {:else if !shown?.data}
        <p class="text-xs text-muted">{m.wiki_loading()}</p>
      {:else if view === "tree" && files?.data}
        <WikiTree listing={files.data} {current} bind:query bind:expanded onopen={(p) => open(p)} />
      {:else if view === "graph" && graph?.data}
        <WikiGraph graph={graph.data} {current} bind:images onopen={(p) => open(p)} />
      {:else if file?.data && visit}
        {#key visit}
          <WikiNote
            client={sel.client}
            file={file.data}
            heading={visit.heading}
            scroll={visit.scroll}
            onleave={(top) => (visit.scroll = top)}
            bind:headerOpen
            onopen={open}
          />
        {/key}
      {/if}
    </div>
  </div>
</div>
