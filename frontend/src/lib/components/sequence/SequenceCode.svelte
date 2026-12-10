<script lang="ts">
  // The source code of a file of a sequence source in a modal editor
  // (get_sequence_code; Python, a notebook's JSON, a .seq as text). Saving uploads
  // the edited text to the user's files in the CAS and chooses that copy as the
  // sequence, with the function chosen before if it is still in the file. The
  // source itself stays as it is.
  import Save from "@lucide/svelte/icons/save";
  import X from "@lucide/svelte/icons/x";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import { askConfirm, fitPage } from "../../dialog.svelte";
  import { casSequence, editedFunc, editedName, sequencePatch } from "../../sequence";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";
  import type { SeqSource, SequenceCode, SequenceFile } from "../../types";
  import CodeEditor, { type CodeLanguage } from "../CodeEditor.svelte";

  let {
    sel,
    source,
    pinned,
    file,
    onclose,
  }: { sel: Selection; source: string; pinned: SeqSource | null; file: SequenceFile | null; onclose: () => void } = $props();

  let code = $state<SequenceCode | null>(null);
  let text = $state("");
  let error = $state<string | null>(null);
  let saving = $state(false);
  /** Height of the open dialog (px). */
  let height = $state(0);

  const open = $derived(!!file);
  const dirty = $derived(!!code && text !== code.text);
  const language = $derived<CodeLanguage>(
    file?.type === "ipynb" ? "json" : file?.type === "seq" ? "text" : "python",
  );

  $effect(() => {
    code = null;
    error = null;
    if (!file || !pinned) return;
    let stale = false;
    sel.client.getSequenceCode(source, pinned, file.name).then(
      (c) => {
        if (stale) return;
        code = c;
        text = c.text;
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
    if (dirty && !(await askConfirm({ title: m.seq_code_discard_title(), message: m.seq_code_discard(), danger: true })))
      return;
    onclose();
  }

  async function save() {
    if (!file || !code) return;
    saving = true;
    error = null;
    try {
      const name = editedName(file.name);
      const sha256 = await sel.client.uploadFile(new File([text], name, { type: "text/plain" }));
      const choice = casSequence({ sha256, name })!;
      if (choice.type !== "seq") {
        const { functions } = await sel.client.listCasSequenceFunctions(sha256);
        choice.func = editedFunc(functions, sel.state?.sequence ?? null, source, file.name);
      }
      sel.patch({ sequence: sequencePatch(choice) });
      toaster.success({ title: m.seq_code_saved(), description: name });
      onclose();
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
      <Dialog.Content class="card flex w-full max-w-4xl flex-col border border-border bg-bg p-4 text-sm text-text shadow-overlay">
        {#if file}
          <div class="flex flex-col gap-3" bind:clientHeight={height}>
            <header class="flex items-center gap-2">
              <Dialog.Title class="min-w-0 truncate font-semibold">
                {m.seq_code()} · <span class="font-mono">{file.name}</span>
              </Dialog.Title>
              <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()} onclick={close}>
                <X class="size-4" aria-hidden="true" />
              </button>
            </header>
            <Dialog.Description class="text-xs text-muted">{m.seq_code_hint()}</Dialog.Description>
            {#if code}
              <CodeEditor
                {language}
                label={file.name}
                value={text}
                onchange={(t) => (text = t)}
                class="h-[min(65vh,40rem)] min-h-64"
              />
            {:else if !error}
              <p class="text-xs text-muted">{m.seq_code_loading()}</p>
            {/if}
            {#if error}<p class="whitespace-pre-wrap text-xs text-error-500" role="alert">{error}</p>{/if}
            <div class="flex justify-end gap-2">
              <button type="button" class="btn btn-sm preset-tonal" onclick={close}>{m.common_close()}</button>
              <button
                type="button"
                class="btn btn-sm preset-filled-primary-500"
                disabled={!dirty || saving}
                title={m.seq_code_save_title()}
                onclick={save}
              >
                <Save class="size-4" aria-hidden="true" />
                {saving ? m.seq_code_saving() : m.seq_code_save()}
              </button>
            </div>
          </div>
        {/if}
      </Dialog.Content>
    </Dialog.Positioner>
  </Portal>
</Dialog>
