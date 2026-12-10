<script lang="ts">
  // A sequence or protocol of the sequence browser in a modal dialog: its docstring
  // as Markdown (from get_sequence_params; a spinner until it is there, the listing's
  // summary if it fails).
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import X from "@lucide/svelte/icons/x";
  import Markdown from "../Markdown.svelte";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import type { AnyfieldClient } from "../../client/anyfield";
  import { fitPage } from "../../dialog.svelte";
  import { nodeChoice, NOTEBOOK_FUNC, type SeqNode } from "../../sequence";
  import type { SeqSource } from "../../types";

  let {
    client,
    source,
    pinned,
    node,
    onclose,
  }: { client: AnyfieldClient; source: string; pinned: SeqSource | null; node: SeqNode | null; onclose: () => void } = $props();

  let doc = $state<string | null>(null);
  let error = $state<string | null>(null);
  /** Height of the open dialog (px). */
  let height = $state(0);

  const open = $derived(!!node);
  /** The listing's docstring (only a summary), shown if get_sequence_params fails. */
  const listed = $derived((node?.func && node.file?.docs?.[node.func]) || null);

  $effect(() => {
    doc = null;
    error = null;
    const choice = node && pinned ? nodeChoice(source, pinned, node) : null;
    if (!choice) {
      doc = ""; // nothing to ask for: the listing's, if any
      return;
    }
    let stale = false;
    client.getSequenceParams(choice).then(
      (p) => {
        if (!stale) doc = p.doc ?? "";
      },
      (e) => {
        if (!stale) error = e instanceof Error ? e.message : String(e);
      },
    );
    return () => {
      stale = true;
    };
  });

  $effect(() => (open ? fitPage(height) : undefined));
</script>

<Dialog {open} onOpenChange={(e) => !e.open && onclose()}>
  <Portal>
    <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
    <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
      <Dialog.Content class="card flex w-full max-w-2xl flex-col border border-border bg-bg p-4 text-sm text-text shadow-overlay">
        {#if node}
          <div class="flex flex-col gap-3" bind:clientHeight={height}>
            <header class="flex items-center gap-2">
              <Dialog.Title class="min-w-0 truncate font-semibold">
                {m.seq_info()} · <span class="font-mono">{node.func === NOTEBOOK_FUNC ? m.seq_notebook() : (node.func ?? node.name)}</span>
              </Dialog.Title>
              <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
                <X class="size-4" aria-hidden="true" />
              </Dialog.CloseTrigger>
            </header>
            <Dialog.Description class="truncate text-xs text-muted" title={pinned?.path}>{node.file?.name}</Dialog.Description>
            {#if doc === null && !error}
              <p class="flex items-center gap-2 text-xs text-muted">
                <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />{m.seq_loading_params()}
              </p>
            {:else if (doc || listed)?.trim()}
              <div class="max-h-[60vh] overflow-auto"><Markdown source={(doc || listed)!} openLink={client.openLink} /></div>
            {:else if !error}
              <p class="text-xs text-muted">{m.seq_no_doc()}</p>
            {/if}
            {#if error}<p class="text-xs text-error-500">{error}</p>{/if}
            <div class="flex justify-end">
              <Dialog.CloseTrigger class="btn btn-sm preset-tonal">{m.common_close()}</Dialog.CloseTrigger>
            </div>
          </div>
        {/if}
      </Dialog.Content>
    </Dialog.Positioner>
  </Portal>
</Dialog>
