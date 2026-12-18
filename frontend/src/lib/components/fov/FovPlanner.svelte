<script lang="ts">
  // The FOV planner: sliders for the user's FoV (relative to the sequence's own, or a
  // box; see FovPanel) and the reconstruction matrix. The box is drawn and dragged in the
  // visual FOV planner (FovViewer). The sequence's own FoV comes from get_sequence_geometry
  // (SequenceGeometry, debounced). Bound to a Selection, so it works on a session, locally
  // in an MCP App, and on the website.
  import { m } from "../../../paraglide/messages.js";
  import { onDestroy } from "svelte";
  import { SequenceGeometry } from "../../state/geometry.svelte";
  import { replacePatch } from "../../state/patch";
  import type { Selection } from "../../state/selection";
  import FovPanel from "./FovPanel.svelte";

  let { sel }: { sel: Selection } = $props();

  // svelte-ignore state_referenced_locally
  const geometry = new SequenceGeometry(sel.client);
  onDestroy(() => geometry.destroy());

  $effect(() => {
    const s = sel.state;
    if (s) geometry.load({ sequence: $state.snapshot(s.sequence), fov: $state.snapshot(s.fov), phantom: $state.snapshot(s.phantom) });
  });
</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  {#if sel.state}
    <FovPanel
      fov={sel.state.fov}
      base={geometry.baseSize}
      matrix={sel.state.matrix}
      onfov={(fov) => sel.state && sel.patch({ fov: replacePatch(sel.state.fov, fov) })}
      onmatrix={(m) => sel.patch({ matrix: m })}
    />
    {#if geometry.geometry?.base_source === "default"}
      <p class="text-xs text-muted">{m.fov_base_default()}</p>
    {/if}
  {:else if sel.error}
    <p class="text-error-500">{sel.error}</p>
  {:else}
    <p class="text-muted">{m.common_loading_session()}</p>
  {/if}
  {#if sel.state && sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
</div>
