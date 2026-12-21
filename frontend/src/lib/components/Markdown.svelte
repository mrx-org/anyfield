<script lang="ts">
  // Markdown, rendered (lib/markdown.ts) in the app's typography: Tailwind's prose
  // in the theme's colours (app.css). Safe for foreign text such as docstrings: raw
  // HTML is escaped, unsafe links are dropped. Links open outside the page: through
  // `openLink` if given (an MCP App's host; the sandbox cannot navigate), else in a
  // new tab.
  // The wiki's notes bring their own renderer (`render`, lib/wiki-markdown.ts): a link to
  // another note goes to `onnote`, an image of the wiki is loaded with `loadImage` once
  // it comes into view.
  import { renderMarkdown } from "../markdown";

  let {
    source,
    openLink,
    render = renderMarkdown,
    onnote,
    loadImage,
    inline = false,
    class: cls = "",
  }: {
    source: string;
    openLink?: (url: string) => unknown;
    render?: (source: string) => string;
    /** A link to a note (`data-note`; empty: a heading of this one). */
    onnote?: (path: string, heading: string | null) => void;
    /** The URL of an image named by its path (`data-file`). */
    loadImage?: (path: string) => Promise<string>;
    /** Within a line of text (with a `render` that gives no blocks). */
    inline?: boolean;
    class?: string;
  } = $props();

  const html = $derived(render(source));
  let root = $state<HTMLElement>();

  // A listener, not an onclick on the <div>: the links are the interactive part
  $effect(() => {
    const el = root;
    const open = openLink;
    const note = onnote;
    if (!el || (!open && !note)) return;
    const onclick = (e: MouseEvent) => {
      const a = e.target instanceof Element ? e.target.closest<HTMLAnchorElement>("a[href]") : null;
      if (!a) return;
      if (a.dataset.note !== undefined) {
        e.preventDefault();
        note?.(a.dataset.note, a.dataset.heading ?? null);
      } else if (open) {
        e.preventDefault();
        void open(a.href);
      }
    };
    el.addEventListener("click", onclick);
    return () => el.removeEventListener("click", onclick);
  });

  $effect(() => {
    void html;
    const load = loadImage;
    if (!root || !load) return;
    const show = async (img: HTMLImageElement) => {
      try {
        img.src = await load(img.dataset.file!);
      } catch {
        // Its alternative text stays
      }
      img.removeAttribute("data-file");
    };
    const seen = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        seen.unobserve(e.target);
        void show(e.target as HTMLImageElement);
      }
    });
    for (const img of root.querySelectorAll<HTMLImageElement>("img[data-file]")) seen.observe(img);
    return () => seen.disconnect();
  });
</script>

<svelte:element this={inline ? "span" : "div"} bind:this={root} class="prose prose-sm max-w-none {inline ? 'text-xs' : ''} {cls}">
  {@html html}
</svelte:element>
