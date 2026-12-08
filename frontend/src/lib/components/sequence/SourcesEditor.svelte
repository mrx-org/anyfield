<script lang="ts">
  // The sequence sources as TOML text to edit, in a modal dialog over the sequence
  // browser. The text starts as the gateway's default registry
  // (get_default_sequence_sources); edits stay while the browser is open, but are
  // not saved or used yet.
  import X from "@lucide/svelte/icons/x";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import type { AnyfieldClient } from "../../client/anyfield";
  import { fitPage } from "../../dialog.svelte";
  import CodeEditor from "../CodeEditor.svelte";

  let { client, open = $bindable(false) }: { client: AnyfieldClient; open?: boolean } = $props();

  let text = $state<string | null>(null);
  let error = $state<string | null>(null);
  /** Height of the open dialog (px). */
  let height = $state(0);

  // The default text, once, when the dialog is first opened (again after an error)
  $effect(() => {
    if (!open || text !== null) return;
    error = null;
    client.defaultSequenceSources().value().then(
      (toml) => (text ??= toml),
      (e) => (error = e instanceof Error ? e.message : String(e)),
    );
  });

  $effect(() => (open ? fitPage(height) : undefined));
</script>

<Dialog {open} onOpenChange={(e) => (open = e.open)}>
  <Portal>
    <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
    <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
      <Dialog.Content class="card flex w-full max-w-3xl flex-col border border-border bg-bg p-4 text-sm text-text shadow-overlay">
        <div class="flex flex-col gap-3" bind:clientHeight={height}>
          <header class="flex items-center gap-2">
            <Dialog.Title class="font-semibold">{m.seq_sources_title()}</Dialog.Title>
            <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
              <X class="size-4" aria-hidden="true" />
            </Dialog.CloseTrigger>
          </header>
          <Dialog.Description class="text-xs text-muted">{m.seq_sources_hint()}</Dialog.Description>
          {#if text !== null}
            <CodeEditor
              language="toml"
              label={m.seq_sources_title()}
              value={text}
              onchange={(t) => (text = t)}
              class="h-[min(60vh,32rem)] min-h-64"
            />
          {:else if error}
            <p class="whitespace-pre-wrap text-xs text-error-500" role="alert">{error}</p>
          {:else}
            <p class="text-xs text-muted">{m.seq_loading_sources()}</p>
          {/if}
          <div class="flex justify-end">
            <Dialog.CloseTrigger class="btn btn-sm preset-tonal">{m.common_close()}</Dialog.CloseTrigger>
          </div>
        </div>
      </Dialog.Content>
    </Dialog.Positioner>
  </Portal>
</Dialog>
