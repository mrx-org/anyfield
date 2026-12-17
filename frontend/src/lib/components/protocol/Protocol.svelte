<script lang="ts">
  // The protocol: the chosen sequence (state field `sequence`) with the first
  // paragraph of its docstring and an input per parameter (ParamField; its type,
  // default and doc, as Markdown, in a tooltip on its name), from the MRX gateway's get_sequence_params. A value that differs from
  // the default is kept in the sequence's `params` and has a reset button; one
  // without plain default (or a nested list) only shows it. The sequence is chosen in
  // the sequence browser (also a CAS .py/.ipynb's function). Bound to a Selection: a
  // session or local (MCP App without session, opened for one sequence).
  // "Compute FOV" (top right) builds the sequence and sets the FOV to where its RF
  // pulses act, on the untransformed sequence (compute_fov: the gateway's FoE analysis).
  import { m } from "../../../paraglide/messages.js";
  import Crosshair from "@lucide/svelte/icons/crosshair";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import RotateCcw from "@lucide/svelte/icons/rotate-ccw";
  import { toaster } from "../../toast";
  import { paramInput, sameValue } from "../../params";
  import { untrack } from "svelte";
  import { formatDefault, isCasSequence, sequenceLabel, sequenceSource, sourcePath } from "../../sequence";
  import type { Selection } from "../../state/selection";
  import type { SequenceChoice, SequenceParam, SequenceParams } from "../../types";
  import Markdown from "../Markdown.svelte";
  import Tip from "../Tip.svelte";
  import ParamField from "./ParamField.svelte";

  let { sel }: { sel: Selection } = $props();

  let params = $state<SequenceParams | null>(null);
  let error = $state<string | null>(null);

  const current = $derived<SequenceChoice | null>(sel.state?.sequence ?? null);
  /** A CAS .py/.ipynb chosen without function: it has no parameters until one is. */
  const needsFunc = $derived(!!current && isCasSequence(current) && current.type !== "seq" && !current.func);
  /** The sequence without its values: a new value must not reload (and rebuild a dragged slider). */
  const which = $derived(current ? JSON.stringify({ ...current, params: undefined }) : null);

  $effect(() => {
    which;
    const s = untrack(() => current);
    const skip = needsFunc;
    params = null;
    error = null;
    if (!s || skip) return;
    let stale = false;
    sel.client.getSequenceParams(s).then(
      (p) => {
        if (!stale) params = p;
      },
      (e) => {
        if (!stale) error = e instanceof Error ? e.message : String(e);
      },
    );
    return () => {
      stale = true;
    };
  });

  const values = $derived<Record<string, unknown>>(current?.params ?? {});
  const changed = (p: SequenceParam) => p.name in values && !sameValue(values[p.name], p.default);
  const valueOf = (p: SequenceParam) => (p.name in values ? values[p.name] : p.default);

  /** A new value; the default (or an empty input) removes it from `params`. */
  function set(p: SequenceParam, value: unknown) {
    const back = value === undefined || sameValue(value, p.default);
    if (back ? !(p.name in values) : sameValue(value, values[p.name])) return;
    sel.patch({ sequence: { params: { [p.name]: back ? null : value } } });
  }

  let computing = $state(false);

  /** Set the FOV to where the sequence's RF pulses act (a change of its own, undo-able). */
  async function computeFov() {
    const st = sel.state;
    if (!current || !st || computing) return;
    computing = true;
    try {
      const { fov } = await sel.client.computeFov(current, st.fov);
      await sel.commit({ fov });
      toaster.success({ title: m.protocol_fov_computed() });
    } catch (e) {
      toaster.error({ title: m.protocol_fov_failed(), description: e instanceof Error ? e.message : String(e) });
    } finally {
      computing = false;
    }
  }
</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  <section class="flex flex-col gap-2">
    {#if current}
      <div class="flex items-start gap-2">
        <div class="flex min-w-0 flex-1 flex-col">
          <span class="truncate font-medium" title={sequenceLabel(current)}>{current.func ?? current.name}</span>
          <span class="truncate text-xs text-muted" title={sourcePath(current)}>
            {sequenceSource(current)} · {current.name}
          </span>
        </div>
        <button
          type="button"
          class="btn btn-sm preset-tonal shrink-0 text-xs"
          title={m.protocol_compute_fov_title()}
          aria-busy={computing}
          disabled={computing || needsFunc || !sel.state}
          onclick={computeFov}
        >
          {#if computing}
            <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />
            {m.protocol_computing_fov()}
          {:else}
            <Crosshair class="size-4" aria-hidden="true" />
            {m.protocol_compute_fov()}
          {/if}
        </button>
      </div>
    {:else if sel.state}
      <span class="text-xs text-muted">{m.protocol_no_sequence()}</span>
    {/if}
    {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
  </section>

  {#if current && needsFunc}
    <p class="text-xs text-muted">{m.protocol_pick_func()}</p>
  {:else if current}
    <section class="flex flex-col gap-2">
      {#if params}
        {#if params.summary}<p class="text-xs text-muted">{params.summary}</p>{/if}
        {#if params.params.length}
          <table class="table text-xs">
            <thead>
              <tr><th>{m.seq_param()}</th><th>{m.protocol_value()}</th><th><span class="sr-only">{m.protocol_reset()}</span></th></tr>
            </thead>
            <tbody>
              {#each params.params as p (p.name)}
                {@const input = paramInput(p)}
                <tr>
                  <td class="font-mono align-middle">
                    <Tip>
                      {p.name}
                      {#snippet content()}{@render paramTip(p)}{/snippet}
                    </Tip>
                  </td>
                  <td class="w-full">
                    {#if input}
                      <ParamField param={p} {input} value={valueOf(p)} onchange={(v) => set(p, v)} />
                    {:else}
                      <span class="font-mono text-muted italic break-all" title={m.seq_unknown_default()}>{formatDefault(p.default)}</span>
                    {/if}
                  </td>
                  <!-- The button's room is kept, so that it does not shift the row when it shows -->
                  <td class="align-middle">
                    <div class="size-5">
                      {#if changed(p)}
                        <button
                          type="button"
                          class="btn-icon size-5 p-0 text-muted hover:preset-tonal"
                          aria-label={m.protocol_reset()}
                          title={m.protocol_reset_to({ value: formatDefault(p.default) })}
                          onclick={() => set(p, undefined)}
                        >
                          <RotateCcw class="size-3.5" aria-hidden="true" />
                        </button>
                      {/if}
                    </div>
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        {:else}
          <p class="text-xs text-muted">{m.seq_no_params()}</p>
        {/if}
      {:else if !error}
        <p class="text-xs text-muted">{m.seq_loading_params()}</p>
      {/if}
      {#if error}<p class="text-xs text-error-500">{error}</p>{/if}
    </section>
  {/if}
</div>

<!-- A parameter's tooltip: its type (the docstring's too, if it says more), its
     default and its doc -->
{#snippet paramTip(p: SequenceParam)}
  <div class="flex flex-col gap-1.5">
    <div class="flex flex-wrap items-baseline gap-x-2 font-mono">
      <span class="font-semibold">{p.name}</span>
      <span class="text-muted">{p.type}</span>
      {#if p.doc_type && p.doc_type !== p.type}<span class="text-muted italic">{p.doc_type}</span>{/if}
    </div>
    <span class="text-muted">{m.protocol_default({ value: formatDefault(p.default) })}</span>
    {#if p.doc}
      <Markdown source={p.doc} openLink={sel.client.openLink} />
    {:else}
      <span class="text-muted">{m.protocol_no_param_doc()}</span>
    {/if}
  </div>
{/snippet}
