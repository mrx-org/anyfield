<script lang="ts">
  // Markdown, rendered (lib/markdown.ts) in the app's typography: Tailwind's prose
  // in the theme's colours (app.css). Safe for foreign text such as docstrings: raw
  // HTML is escaped, unsafe links are dropped. Links open outside the page: through
  // `openLink` if given (an MCP App's host; the sandbox cannot navigate), else in a
  // new tab.
  import { renderMarkdown } from "../markdown";

  let {
    source,
    openLink,
    class: cls = "",
  }: { source: string; openLink?: (url: string) => unknown; class?: string } = $props();

  const html = $derived(renderMarkdown(source));
  let root = $state<HTMLElement>();

  // A listener, not an onclick on the <div>: the links are the interactive part
  $effect(() => {
    const el = root;
    const open = openLink;
    if (!el || !open) return;
    const onclick = (e: MouseEvent) => {
      const a = e.target instanceof Element ? e.target.closest<HTMLAnchorElement>("a[href]") : null;
      if (!a) return;
      e.preventDefault();
      void open(a.href);
    };
    el.addEventListener("click", onclick);
    return () => el.removeEventListener("click", onclick);
  });
</script>

<div bind:this={root} class="prose prose-sm max-w-none {cls}">
  {@html html}
</div>
