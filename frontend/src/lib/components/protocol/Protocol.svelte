<script lang="ts">
  // The protocol: the chosen sequence (state field `sequence`) with the first
  // paragraph of its docstring and its parameters (default, type and doc in the
  // tooltip), from the MRX gateway's get_sequence_params. Read only: the sequence is
  // chosen in the sequence browser (also a CAS .py/.ipynb's function), setting
  // parameters comes later. Bound to a Selection: a session or local (MCP App
  // without session, opened for one sequence).
  import { m } from "../../../paraglide/messages.js";
  import { docSummary, formatDefault, isCasSequence, sequenceLabel, sequenceSource } from "../../sequence";
  import type { Selection } from "../../state/selection";
  import type { SequenceChoice, SequenceParams } from "../../types";

  let { sel }: { sel: Selection } = $props();

  let params = $state<SequenceParams | null>(null);
  let error = $state<string | null>(null);

  const current = $derived<SequenceChoice | null>(sel.state?.sequence ?? null);
  /** A CAS .py/.ipynb chosen without function: it has no parameters until one is. */
  const needsFunc = $derived(!!current && isCasSequence(current) && current.type !== "seq" && !current.func);

  $effect(() => {
    const s = current;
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
              <tr><th>{m.seq_param()}</th><th>{m.common_default()}</th></tr>
            </thead>
            <tbody>
              {#each params.params as p (p.name)}
                <tr title={[p.type, p.doc].filter(Boolean).join(" · ")}>
                  <td class="font-mono">{p.name}</td>
                  {#if p.type === "unknown"}
                    <td class="font-mono text-muted italic" title={m.seq_unknown_default()}>
                      {formatDefault(p.default)}
                    </td>
                  {:else}
                    <td class="font-mono break-all">{formatDefault(p.default)}</td>
                  {/if}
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
