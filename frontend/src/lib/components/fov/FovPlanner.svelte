<script lang="ts">
  // The FOV planner: sliders for the FOV box (position, rotation, size) and its matrix,
  // i.e. an affine with a grid. The box is drawn and dragged in the visual FOV planner
  // (FovViewer). Bound to a Selection, so it works on a session, locally in an MCP App,
  // and on the website.
  import { m } from "../../../paraglide/messages.js";
  import type { Selection } from "../../state/selection";
  import FovPanel from "./FovPanel.svelte";

  let { sel }: { sel: Selection } = $props();
</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  {#if sel.state}
    <FovPanel
      fov={sel.state.fov}
      matrix={sel.state.matrix}
      onfov={(c) => sel.patch({ fov: c })}
      onmatrix={(m) => sel.patch({ matrix: m })}
    />
  {:else if sel.error}
    <p class="text-error-500">{sel.error}</p>
  {:else}
    <p class="text-muted">{m.common_loading_session()}</p>
  {/if}
  {#if sel.state && sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
</div>
