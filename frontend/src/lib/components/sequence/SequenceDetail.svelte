<script lang="ts">
  // A tree entry of the sequence browser in a modal dialog: its docstring (info, from
  // get_sequence_params; the listing's first paragraph until it is there) or its
  // source code (not served yet: a placeholder).
  import X from "@lucide/svelte/icons/x";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import type { AnyfieldClient } from "../../client/anyfield";
  import { fitPage } from "../../dialog.svelte";
  import { nodeChoice, type SeqNode } from "../../sequence";

  let {
    client,
    source,
    node,
    mode,
    onclose,
  }: { client: AnyfieldClient; source: string; node: SeqNode | null; mode: "info" | "code"; onclose: () => void } =
    $props();

  let doc = $state<string | null>(null);
  let error = $state<string | null>(null);
  /** Height of the open dialog (px). */
  let height = $state(0);

  const open = $derived(!!node);
  const summary = $derived((node?.func && node.file?.docs?.[node.func]) || null);

  $effect(() => {
    doc = null;
    error = null;
    const choice = node && mode === "info" ? nodeChoice(source, node) : null;
    if (!choice) return;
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
      <Dialog.Content class="card flex w-full max-w-2xl flex-col border border-border bg-bg p-4 text-sm text-text shadow-xl">
        {#if node}
          <div class="flex flex-col gap-3" bind:clientHeight={height}>
            <header class="flex items-center gap-2">
              <Dialog.Title class="min-w-0 truncate font-semibold">
                {mode === "info" ? m.seq_info() : m.seq_code()} · <span class="font-mono">{node.func ?? node.name}</span>
              </Dialog.Title>
              <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
                <X class="size-4" aria-hidden="true" />
              </Dialog.CloseTrigger>
            </header>
            <Dialog.Description class="truncate text-xs text-muted" title={node.file?.url}>{node.file?.name}</Dialog.Description>
            {#if mode === "code"}
              <p class="text-xs text-muted">{m.seq_code_soon()}</p>
            {:else if doc !== null}
              <pre class="max-h-[60vh] overflow-auto font-mono text-xs whitespace-pre-wrap">{doc.trim() || m.seq_no_doc()}</pre>
            {:else}
              <p class="text-xs text-muted">{summary ?? (error ? "" : m.seq_loading_params())}</p>
              {#if error}<p class="text-xs text-error-500">{error}</p>{/if}
            {/if}
            <div class="flex justify-end">
              <Dialog.CloseTrigger class="btn btn-sm preset-tonal">{m.common_close()}</Dialog.CloseTrigger>
            </div>
          </div>
        {/if}
      </Dialog.Content>
    </Dialog.Positioner>
  </Portal>
</Dialog>
