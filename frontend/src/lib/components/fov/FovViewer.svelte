<script lang="ts">
  // The visual FOV planner: the phantom with the FOV box on top, edited with the mouse
  // (Ctrl + drag and wheel, see VolumeViewer; how, behind its info button). Wide, it
  // shows the 2×2 grid (three planes and 3D); narrow, one plane with a dropdown above it
  // (per viewer, not in the state). Tissues and property follow the state (`tissues`,
  // `view.property`), as in the phantom preview, combined here (PhantomVolume). The sliders are the FOV planner (FovPlanner).
  // Bound to a Selection, so it works on a session, locally in an MCP App, and on the website.
  import { m } from "../../../paraglide/messages.js";
  import { PhantomVolume } from "../../state/phantom-volume.svelte";
  import type { Selection } from "../../state/selection";
  import PropertySelect from "../viewer/PropertySelect.svelte";
  import VolumeViewer from "../viewer/VolumeViewer.svelte";

  let { sel }: { sel: Selection } = $props();

  // svelte-ignore state_referenced_locally
  const phantom = new PhantomVolume(sel.client);

  $effect(() => {
    if (sel.state) phantom.load(sel.state.phantom, sel.state.tissues ?? null, sel.state.view.property);
  });
</script>

<div class="flex h-full min-h-64 flex-col gap-1 text-sm text-text">
  {#if sel.state}
    <VolumeViewer
      volume={phantom.volume}
      fov={sel.state.fov}
      onfov={(change) => sel.patch({ fov: change })}
      layout="auto"
      class="min-h-0 w-full flex-1"
      viewClass="min-h-72 w-full flex-1"
    >
      {#snippet controls()}
        <PropertySelect
          properties={phantom.properties}
          property={sel.state?.view.property ?? "density"}
          onproperty={(property) => sel.patch({ view: { property } })}
        />
      {/snippet}
    </VolumeViewer>
  {:else if sel.error}
    <p class="p-4 text-error-500">{sel.error}</p>
  {:else}
    <p class="p-4 text-muted">{m.common_loading_session()}</p>
  {/if}
  {#if phantom.loading}<p class="text-xs text-accent">{m.phantom_preparing()}</p>{/if}
  {#if sel.state && (sel.error || phantom.error)}
    <p class="text-xs text-error-500">{sel.error ?? phantom.error}</p>
  {/if}
</div>
