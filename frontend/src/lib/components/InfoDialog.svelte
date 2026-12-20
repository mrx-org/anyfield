<script lang="ts">
  // The info dialog (the home tool's info button): acknowledgements, legal notice, terms
  // of use, privacy and the open-source licences. The text is Markdown in lib/info:
  // info.md written by hand, licenses.md generated (`pnpm licenses:md`). It stays
  // English (legal text, as in v3); only the button and the title are translated.
  // An image in info.md names a logo without its variant (`logos/fau.svg`): shown is
  // lib/info/logos/fau-light.svg or fau-dark.svg, whichever suits the colour scheme.
  import { icons } from "../icons";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../paraglide/messages.js";
  import { theme } from "../theme.svelte";
  import info from "../info/info.md?raw";
  import licenses from "../info/licenses.md?raw";
  import Markdown from "./Markdown.svelte";

  let { open = $bindable(false) }: { open?: boolean } = $props();

  // Never inlined as data: URLs, which Markdown does not allow for SVG images
  const logos = import.meta.glob<string>("../info/logos/*.svg", { eager: true, query: "?no-inline", import: "default" });
  const source = $derived(
    [info, licenses].join("\n").replace(/\]\(logos\/([^)]+)\.svg\)/g, (link, name: string) => {
      const url = logos[`../info/logos/${name}-${theme.dark ? "dark" : "light"}.svg`];
      return url ? `](${url})` : link;
    }),
  );
</script>

<Dialog {open} onOpenChange={(e) => (open = e.open)}>
  <Portal>
    <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
    <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
      <Dialog.Content class="card flex max-h-[85vh] w-full max-w-3xl flex-col gap-2 overflow-hidden border border-border bg-bg p-3 shadow-overlay">
        <header class="flex items-center">
          <Dialog.Title class="text-sm font-semibold">{m.info_title()}</Dialog.Title>
          <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
            <icons.close class="size-4" aria-hidden="true" />
          </Dialog.CloseTrigger>
        </header>
        {#if open}
          <div class="info min-h-0 overflow-auto px-2 pb-2">
            <Markdown {source} />
          </div>
        {/if}
      </Dialog.Content>
    </Dialog.Positioner>
  </Portal>
</Dialog>

<style>
  /* The paragraph of logos: in a row */
  .info :global(p:has(> img)) {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: center;
    gap: 1rem 2rem;
    padding: 0.5rem 0;
  }
  .info :global(p:has(> img) img) {
    height: 34px;
    width: auto;
    max-width: 190px;
    margin: 0;
    object-fit: contain;
  }
  /* BMFTR's logo carries "With funding from the:" above: taller, to stay legible */
  .info :global(p:has(> img) img[alt="BMFTR"]) {
    height: 64px;
  }
  /* The licence lists: long, in small print */
  .info :global(h3 ~ p) {
    font-size: 0.75rem;
    line-height: 1.5;
  }
</style>
