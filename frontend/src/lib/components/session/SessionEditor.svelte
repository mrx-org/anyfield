<script lang="ts">
  // The session's state as JSON to edit. "Update" sends what changed against the
  // loaded state (a merge patch, only if the session is still at the loaded revision);
  // if it does not validate, the server's message shows and the text stays. "Reload"
  // drops the edits and loads the current state. A warning on "Reload" says the
  // session has changed since it was loaded (by the AI, another tool or browser).
  // "Auto-reload" always shows the current state, read only: then neither applies.
  // Bound to a Selection like every tool; the session (polled) or a local selection.
  import { m } from "../../../paraglide/messages.js";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import Save from "@lucide/svelte/icons/save";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import { askConfirm } from "../../dialog.svelte";
  import { diffPatch } from "../../state/patch";
  import type { Selection } from "../../state/selection";
  import type { State, StatePatch } from "../../types";
  import CodeEditor from "../CodeEditor.svelte";

  let { sel }: { sel: Selection } = $props();

  /** What the text was loaded from. */
  let base = $state<{ rev: number | null; state: State; text: string } | null>(null);
  let text = $state("");
  let busy = $state(false);
  let error = $state<string | null>(null);
  let saved = $state<string | null>(null);
  /** Always the current state (read only); per view, not in the state. */
  let auto = $state(false);

  const dirty = $derived(!!base && text !== base.text);
  const outdated = $derived(!!base && !!sel.state && JSON.stringify(sel.state) !== JSON.stringify(base.state));

  function load() {
    if (!sel.state) return;
    const state = $state.snapshot(sel.state) as State;
    const t = JSON.stringify(state, null, 2);
    base = { rev: sel.rev, state, text: t };
    text = t;
    error = null;
  }

  // The first state that arrives, and with auto-reload every change
  $effect(() => {
    if ((!base || (auto && outdated)) && sel.state) load();
  });

  async function setAuto(on: boolean) {
    if (on && dirty && !(await askConfirm({ title: m.session_auto_reload(), message: m.session_auto_discard() }))) {
      auto = false;
      return;
    }
    auto = on;
    saved = null;
    if (on) load();
  }

  async function update() {
    if (!base) return;
    error = null;
    saved = null;
    let edited: unknown;
    try {
      edited = JSON.parse(text);
    } catch (e) {
      error = `Invalid JSON: ${e instanceof Error ? e.message : String(e)}`;
      return;
    }
    if (edited === null || typeof edited !== "object" || Array.isArray(edited)) {
      error = "The state must be a JSON object.";
      return;
    }
    const patch = diffPatch(base.state as unknown as Record<string, unknown>, edited as Record<string, unknown>);
    if (!Object.keys(patch).length) {
      saved = m.session_no_change();
      return;
    }
    busy = true;
    try {
      await sel.commit(patch as StatePatch, base.rev ?? undefined);
      load();
      saved = sel.rev !== null ? m.session_saved({ rev: sel.rev }) : m.session_applied();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = false;
    }
  }

  function reload() {
    saved = null;
    load();
  }
</script>

<div class="flex h-full min-h-0 flex-col gap-2 p-1 text-sm text-text">
  {#if base}
    <!-- Each load resets the text, also to the same text over edits; the scroll position stays -->
    <CodeEditor
      language="json"
      value={base.text}
      resetKey={base}
      readonly={auto}
      onchange={(t) => (text = t)}
      class="min-h-64 flex-1"
    />
    {#if error}
      <p class="whitespace-pre-wrap text-xs text-error-500" role="alert">{error}</p>
    {:else if saved}
      <p class="text-xs text-success-500">{saved}</p>
    {/if}
    <div class="flex items-center gap-2">
      <span class="text-xs text-muted">
        {base.rev !== null ? `rev ${base.rev}` : m.session_local()}{dirty ? ` · ${m.session_edited()}` : ""}
      </span>
      <label class="ml-auto flex items-center gap-1 text-xs" title={m.session_auto_reload_title()}>
        <input type="checkbox" class="checkbox" checked={auto} onchange={(e) => setAuto(e.currentTarget.checked)} />
        {m.session_auto_reload()}
      </label>
      <button
        type="button"
        class="btn btn-sm preset-tonal"
        onclick={reload}
        disabled={busy || auto}
        title={outdated ? m.session_changed_since() : m.session_discard()}
      >
        {#if outdated && !auto}
          <TriangleAlert class="size-4 text-warning-500" aria-label={m.session_changed()} />
        {:else}
          <RefreshCw class="size-4" aria-hidden="true" />
        {/if}
        {m.session_reload()}
      </button>
      <button type="button" class="btn btn-sm preset-filled-primary-500" onclick={update} disabled={busy || auto || !dirty}>
        <Save class="size-4" aria-hidden="true" />
        {m.session_update()}
      </button>
    </div>
  {:else if sel.error}
    <p class="p-4 text-error-500">{sel.error}</p>
  {:else}
    <p class="p-4 text-muted">{m.common_loading_session()}</p>
  {/if}
</div>
