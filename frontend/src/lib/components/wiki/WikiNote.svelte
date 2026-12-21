<script lang="ts">
  // The wiki's reading view: a file with one line above it (where it is, its status, how
  // many links and backlinks) that folds out to the YAML header's properties, the links
  // and the backlinks. A note is Markdown (lib/wiki-markdown.ts), an image shows as it
  // is, other text (code) as text. Rendered anew for each visit: it starts where the
  // visit was left (`scroll`), else at `heading`, else at the top.
  import "temml/dist/Temml-Local.css";
  import { Collapsible } from "@skeletonlabs/skeleton-svelte";
  import { onMount } from "svelte";
  import { m } from "../../../paraglide/messages.js";
  import type { AnyfieldClient } from "../../client/anyfield";
  import { icons } from "../../icons";
  import type { WikiFile } from "../../types";
  import { headingKey, renderNote, renderNoteLine } from "../../wiki-markdown";
  import { fileTitle, isNote, parentFolders } from "../../wiki-paths";
  import Markdown from "../Markdown.svelte";
  import WikiFileIcon from "./WikiFileIcon.svelte";

  let {
    client,
    file,
    heading,
    scroll,
    headerOpen = $bindable(),
    onleave,
    onopen,
  }: {
    client: AnyfieldClient;
    file: WikiFile;
    heading: string | null;
    scroll: number | null;
    headerOpen: boolean;
    /** Told how far down the note is scrolled when it goes. */
    onleave: (scroll: number) => void;
    onopen: (path: string, heading: string | null) => void;
  } = $props();

  const linkMap = $derived(file.link_map ?? {});
  const title = $derived(file.title || fileTitle(file.path));
  const folders = $derived(parentFolders(file.path).map(fileTitle));
  const properties = $derived(Object.entries(file.properties ?? {}));
  /** Notes before images. */
  const notesFirst = (paths: string[] = []) => [...paths.filter(isNote), ...paths.filter((p) => !isNote(p))];
  const links = $derived(notesFirst(file.links));
  const backlinks = $derived(notesFirst(file.backlinks));
  const checked = $derived(file.status === "reviewed" || file.status === "human");

  /** A property's value as lines of text; a list has several. */
  const values = (v: unknown): string[] =>
    (Array.isArray(v) ? v : [v]).map((x) => (x === null || x === undefined ? "" : typeof x === "object" ? JSON.stringify(x) : String(x)));

  let viewport = $state<HTMLElement>();
  onMount(() => {
    const el = viewport!;
    if (scroll !== null) el.scrollTop = scroll;
    else if (heading) toHeading(el, heading);
    // Followed, not read at the end: by then the element is gone
    let top = el.scrollTop;
    const follow = () => (top = el.scrollTop);
    el.addEventListener("scroll", follow, { passive: true });
    return () => {
      el.removeEventListener("scroll", follow);
      onleave(top);
    };
  });

  /** Not scrollIntoView: in an MCP App that would move the chat too. */
  function toHeading(el: HTMLElement, name: string) {
    const key = headingKey(name);
    const h = [...el.querySelectorAll<HTMLElement>("[data-heading]")].find((x) => x.dataset.heading === key);
    if (h) el.scrollTop += h.getBoundingClientRect().top - el.getBoundingClientRect().top - 8;
  }
</script>

<Collapsible open={headerOpen} onOpenChange={(d) => (headerOpen = d.open)} class="card mb-2 w-full shrink-0 gap-0 border border-border text-xs">
  <Collapsible.Trigger class="flex w-full cursor-pointer items-center gap-2 px-2 py-1.5 text-left" title={m.wiki_header()} aria-label="{title}: {m.wiki_header()}">
    {#if headerOpen}
      <icons.disclosure_open class="size-3.5 shrink-0 text-muted" aria-hidden="true" />
    {:else}
      <icons.disclosure class="size-3.5 shrink-0 text-muted" aria-hidden="true" />
    {/if}
    <span class="min-w-0 flex-1 truncate" title={file.path}>
      {#each folders as folder (folder)}<span class="text-muted">{folder}{" / "}</span>{/each}<span class="font-medium">{title}</span>
    </span>
    {#if file.status}
      <span class="badge shrink-0 px-1.5 py-0 text-[10px] {checked ? 'preset-tonal-success' : 'preset-tonal-warning'}">{file.status}</span>
    {/if}
    <span class="flex shrink-0 items-center gap-0.5 text-muted" title={m.wiki_links()}>
      <icons.wiki_links class="size-3.5" aria-hidden="true" />{links.length}
    </span>
    <span class="flex shrink-0 items-center gap-0.5 text-muted" title={m.wiki_backlinks()}>
      <icons.wiki_backlinks class="size-3.5" aria-hidden="true" />{backlinks.length}
    </span>
  </Collapsible.Trigger>
  <Collapsible.Content>
    <dl class="grid max-h-60 grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-3 gap-y-1.5 overflow-y-auto border-t border-border px-2 py-2">
      {#each properties as [name, value] (name)}
        <dt class="font-mono text-muted">{name}</dt>
        <dd class="flex flex-wrap gap-x-2 gap-y-1 break-words">
          {#each values(value) as line, i (i)}
            {#if Array.isArray(value)}
              <span class="badge preset-tonal px-1.5 py-0 text-xs">{@render inline(line)}</span>
            {:else}
              {@render inline(line)}
            {/if}
          {/each}
        </dd>
      {/each}
      {@render fileList(m.wiki_links(), links)}
      {@render fileList(m.wiki_backlinks(), backlinks)}
    </dl>
  </Collapsible.Content>
</Collapsible>

<!-- svelte-ignore a11y_no_noninteractive_tabindex (it scrolls: also with the keyboard) -->
<article bind:this={viewport} class="relative min-h-0 flex-1 overflow-y-auto pr-2" tabindex="0" aria-label={title}>
  {#if file.images?.length}
    {#each file.images as src (src)}<img {src} alt={title} class="max-w-full" />{/each}
  {:else if file.content === undefined}
    <p class="text-xs text-muted">{m.wiki_no_preview()}</p>
  {:else if isNote(file.path)}
    <div class="mx-auto max-w-3xl">
      <Markdown
        source={file.content}
        render={(s) => renderNote(s, linkMap)}
        openLink={client.openLink}
        onnote={onopen}
        loadImage={client.wikiImage}
      />
    </div>
  {:else}
    <pre class="pre text-xs">{file.content}</pre>
  {/if}
</article>

{#snippet inline(line: string)}
  <Markdown inline source={line} render={(s) => renderNoteLine(s, linkMap)} openLink={client.openLink} onnote={onopen} />
{/snippet}

{#snippet fileList(label: string, paths: string[])}
  <dt class="text-muted">{label}</dt>
  <dd class="flex flex-wrap gap-1">
    {#each paths as path (path)}
      <button type="button" class="btn preset-tonal max-w-full gap-1 px-1.5 py-0.5 text-xs" title={path} onclick={() => onopen(path, null)}>
        <WikiFileIcon {path} /><span class="truncate">{fileTitle(path)}</span>
      </button>
    {:else}
      <span class="text-muted">{m.wiki_none()}</span>
    {/each}
  </dd>
{/snippet}
