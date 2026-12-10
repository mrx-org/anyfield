<script lang="ts">
  // The sequence sources of the selection (state `sources`, a sources.toml in the
  // CAS; null: the default one) as TOML text to edit, in a modal dialog over the
  // sequence browser. Saving stores the text in the CAS (save_sequence_sources, which
  // checks every source), makes it the selection's sources and hands the result to
  // `onsaved` (the browser loads the sequences again). Closing with unsaved edits asks first.
  import Save from "@lucide/svelte/icons/save";
  import X from "@lucide/svelte/icons/x";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import { askConfirm, fitPage } from "../../dialog.svelte";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";
  import type { SequenceSources } from "../../types";
  import CodeEditor from "../CodeEditor.svelte";

  let {
    sel,
    open = $bindable(false),
    onsaved,
  }: { sel: Selection; open?: boolean; onsaved?: (saved: SequenceSources) => void } = $props();

  /** The sources.toml shown: its hash and text as stored, and the edited text. */
  let loaded = $state<{ sha256: string | null; toml: string } | null>(null);
  let text = $state("");
  let error = $state<string | null>(null);
  let saving = $state(false);
  /** Height of the open dialog (px). */
  let height = $state(0);

  const current = $derived(sel.state?.sources?.sha256 ?? null);
  const dirty = $derived(!!loaded && text !== loaded.toml);

  // The selection's sources.toml when the dialog opens (again after an error or
  // when the selection's sources changed while it was closed)
  $effect(() => {
    if (!open || saving || (loaded && (loaded.sha256 === current || dirty))) return;
    const sha256 = current;
    error = null;
    let stale = false;
    sel.client.sequenceSourcesText(sha256).then(
      (got) => {
        if (stale) return;
        loaded = { sha256, toml: got.toml };
        text = got.toml;
      },
      (e) => {
        if (!stale) error = message(e);
      },
    );
    return () => {
      stale = true;
    };
  });

  async function close() {
    if (dirty && !(await askConfirm({ title: m.seq_code_discard_title(), message: m.seq_sources_discard(), danger: true })))
      return;
    if (dirty) loaded = null;
    open = false;
  }

  async function save() {
    if (!dirty || saving) return;
    saving = true;
    error = null;
    try {
      const saved = await sel.client.saveSequenceSources(text);
      loaded = { sha256: saved.sha256, toml: text };
      sel.patch({ sources: { sha256: saved.sha256 } });
      onsaved?.(saved);
      toaster.success({ title: m.seq_sources_saved() });
      open = false;
    } catch (e) {
      error = message(e);
    } finally {
      saving = false;
    }
  }

  const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

  $effect(() => (open ? fitPage(height) : undefined));
</script>

<Dialog {open} onOpenChange={(e) => !e.open && close()}>
  <Portal>
    <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
    <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
      <Dialog.Content class="card flex w-full max-w-3xl flex-col border border-border bg-bg p-4 text-sm text-text shadow-overlay">
        <div class="flex flex-col gap-3" bind:clientHeight={height}>
          <header class="flex items-center gap-2">
            <Dialog.Title class="font-semibold">{m.seq_sources_title()}</Dialog.Title>
            <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()} onclick={close}>
              <X class="size-4" aria-hidden="true" />
            </button>
          </header>
          <Dialog.Description class="text-xs text-muted">{m.seq_sources_hint()}</Dialog.Description>
          {#if loaded}
            <CodeEditor
              language="toml"
              label={m.seq_sources_title()}
              value={text}
              onchange={(t) => (text = t)}
              class="h-[min(60vh,32rem)] min-h-64"
            />
          {:else if !error}
            <p class="text-xs text-muted">{m.seq_loading_sources()}</p>
          {/if}
          {#if error}<p class="whitespace-pre-wrap text-xs text-error-500" role="alert">{error}</p>{/if}
          <div class="flex justify-end gap-2">
            <button type="button" class="btn btn-sm preset-tonal" onclick={close}>{m.common_close()}</button>
            <button
              type="button"
              class="btn btn-sm preset-filled-primary-500"
              disabled={!dirty || saving}
              title={m.seq_sources_save_title()}
              onclick={save}
            >
              <Save class="size-4" aria-hidden="true" />
              {saving ? m.seq_code_saving() : m.seq_code_save()}
            </button>
          </div>
        </div>
      </Dialog.Content>
    </Dialog.Positioner>
  </Portal>
</Dialog>
