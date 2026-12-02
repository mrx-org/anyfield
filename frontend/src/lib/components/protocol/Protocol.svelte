<script lang="ts">
  // The protocol: the chosen sequence (state field `sequence`) with the first
  // paragraph of its docstring and an input per parameter (type and doc in the
  // tooltip), from the MRX gateway's get_sequence_params. A value that differs from
  // the default is kept in the sequence's `params` and has a reset button; one
  // without plain default (or a nested list) only shows it. The sequence is chosen in
  // the sequence browser (also a CAS .py/.ipynb's function). Bound to a Selection: a
  // session or local (MCP App without session, opened for one sequence).
  import { m } from "../../../paraglide/messages.js";
  import RotateCcw from "@lucide/svelte/icons/rotate-ccw";
  import { formatValue, paramInput, parseValue, sameValue, type ParamInput } from "../../params";
  import { docSummary, formatDefault, isCasSequence, sequenceLabel, sequenceSource } from "../../sequence";
  import type { Selection } from "../../state/selection";
  import type { SequenceChoice, SequenceParam, SequenceParams } from "../../types";

  let { sel }: { sel: Selection } = $props();

  let params = $state<SequenceParams | null>(null);
  let error = $state<string | null>(null);
  /** Inputs whose text is no value of their type: not sent. */
  let invalid = $state<Record<string, ParamInput>>({});

  const current = $derived<SequenceChoice | null>(sel.state?.sequence ?? null);
  /** A CAS .py/.ipynb chosen without function: it has no parameters until one is. */
  const needsFunc = $derived(!!current && isCasSequence(current) && current.type !== "seq" && !current.func);

  $effect(() => {
    const s = current;
    const skip = needsFunc;
    params = null;
    error = null;
    invalid = {};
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
    const { [p.name]: _, ...rest } = invalid;
    invalid = rest;
    const back = value === undefined || sameValue(value, p.default);
    if (back ? !(p.name in values) : sameValue(value, values[p.name])) return;
    sel.patch({ sequence: { params: { [p.name]: back ? null : value } } });
  }

  function read(p: SequenceParam, input: ParamInput, text: string) {
    const r = parseValue(input, text);
    if ("error" in r) invalid = { ...invalid, [p.name]: r.error };
    else set(p, r.value);
  }

  const hint = (input: ParamInput) =>
    input === "int" ? m.protocol_bad_int() : input === "float" ? m.protocol_bad_float() : input === "ints" ? m.protocol_bad_ints() : m.protocol_bad_floats();
</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  <section class="flex flex-col gap-2">
    <h2 class="text-xs font-semibold uppercase tracking-wide text-muted">{m.seq_heading()}</h2>
    {#if current}
      <div class="flex min-w-0 flex-col">
        <span class="truncate font-medium" title={sequenceLabel(current)}>{current.func ?? current.name}</span>
        <span class="truncate text-xs text-muted" title={isCasSequence(current) ? current.sha256 : current.url}>
          {sequenceSource(current)} · {current.name}
        </span>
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
        {#if docSummary(params.doc)}<p class="text-xs text-muted">{docSummary(params.doc)}</p>{/if}
        {#if params.params.length}
          <table class="table text-xs">
            <thead>
              <tr><th>{m.seq_param()}</th><th>{m.protocol_value()}</th><th><span class="sr-only">{m.protocol_reset()}</span></th></tr>
            </thead>
            <tbody>
              {#each params.params as p (p.name)}
                {@const input = paramInput(p)}
                <tr title={[p.type, p.doc].filter(Boolean).join(" · ")}>
                  <td class="font-mono align-middle">{p.name}</td>
                  <td class="w-full">
                    {#if input === "bool"}
                      <input
                        type="checkbox"
                        class="checkbox"
                        aria-label={p.name}
                        checked={!!valueOf(p)}
                        onchange={(e) => set(p, e.currentTarget.checked)}
                      />
                    {:else if input}
                      <input
                        type={input === "int" || input === "float" ? "number" : "text"}
                        step={input === "int" ? 1 : "any"}
                        inputmode={input === "str" ? undefined : "decimal"}
                        class="input w-full px-1.5 py-0.5 font-mono text-xs {invalid[p.name] ? 'border-error-500' : ''}"
                        aria-label={p.name}
                        aria-invalid={!!invalid[p.name]}
                        title={invalid[p.name] ? hint(invalid[p.name]) : undefined}
                        placeholder={p.default == null ? m.protocol_required() : formatValue(p.default)}
                        value={formatValue(valueOf(p))}
                        onchange={(e) => read(p, input, e.currentTarget.value)}
                        onkeydown={(e) => e.key === "Enter" && read(p, input, e.currentTarget.value)}
                      />
                    {:else}
                      <span class="font-mono text-muted italic break-all" title={m.seq_unknown_default()}>{formatDefault(p.default)}</span>
                    {/if}
                  </td>
                  <td class="align-middle">
                    {#if changed(p)}
                      <button
                        type="button"
                        class="btn-icon size-6 p-0 text-muted hover:preset-tonal"
                        aria-label={m.protocol_reset()}
                        title={m.protocol_reset_to({ value: formatDefault(p.default) })}
                        onclick={() => set(p, undefined)}
                      >
                        <RotateCcw class="size-3.5" aria-hidden="true" />
                      </button>
                    {/if}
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
