<script lang="ts">
  // The NIfTI viewer (tool `nifti_viewer`): a large, square view of one volume; the
  // viewer picks its plane itself. What it shows is fixed per panel (its options, not
  // chosen in it):
  // - default: the chosen phantom and its tissues (state field `tissues`, picked in the
  //   browser), with the property to pick (state field `view`). The tissues are combined
  //   here, in a Web Worker, from the phantom's .zip on a coarser grid (PhantomVolume).
  //   Loads the phantom only while it is shown.
  // - `grid: "fov"`: the phantom on the planned scan grid (state fields `fov` and
  //   `matrix`), resliced by the gateway (nested in the FOV planner).
  // - `url`: any NIfTI (e.g. a reconstruction in the gateway's CAS, `/files/<hash>`),
  //   named `title`.
  // Standalone (open_nifti_viewer), in the workspace, or nested in the phantom browser.
  import { m } from "../../../paraglide/messages.js";
  import { phantomSource } from "../../phantom";
  import { MapsLoader, niftiName } from "../../state/maps.svelte";
  import { PhantomVolume } from "../../state/phantom-volume.svelte";
  import { DEFAULT_PHANTOM } from "../../state/patch";
  import type { Selection } from "../../state/selection";
  import type { PhantomChoice, ScanGrid, ViewVolume } from "../../types";
  import PhantomViewer from "../phantom/PhantomViewer.svelte";
  import PropertySelect from "./PropertySelect.svelte";
  import VolumeViewer from "./VolumeViewer.svelte";

  let {
    sel,
    url = null,
    title = null,
    grid = null,
  }: {
    sel: Selection;
    /** A NIfTI to show instead of the phantom. */
    url?: string | null;
    /** Its name above the view (default: the file name of the URL). */
    title?: string | null;
    /** "fov": the phantom on the planned scan grid. */
    grid?: "fov" | null;
  } = $props();

  // Several tissue clicks in a row (browser, AI) are combined once
  const LOAD_DELAY_MS = 400;
  // Every new grid is resliced by the gateway (seconds): only once the FOV rests
  const RESLICE_DELAY_MS = 800;

  // svelte-ignore state_referenced_locally
  const maps = new MapsLoader(sel.client);
  // svelte-ignore state_referenced_locally
  const local = new PhantomVolume(sel.client);
  const property = $derived(sel.state?.view.property ?? "density");
  const phantom = $derived(sel.state?.phantom ?? null);
  const scanGrid = $derived<ScanGrid | null>(
    grid === "fov" && sel.state ? { fov: sel.state.fov, matrix: sel.state.matrix } : null,
  );
  const name = $derived((phantom ?? DEFAULT_PHANTOM).name.replace(/\.(json|zip)$/, ""));
  /** Tissues chosen; null: all. */
  const chosen = $derived(sel.state?.tissues?.length ? sel.state.tissues : null);

  /** The NIfTI of `url`; NiiVue tells the format by the name, so a title like x.nii.gz names it. */
  const fileVolume = $derived<ViewVolume | null>(
    url
      ? {
          id: url,
          url,
          name: title && /\.nii(\.gz)?$/.test(title) ? title : niftiName(url),
          label: title ?? "",
          unit: "",
        }
      : null,
  );

  // The phantom to load: phantom, tissues and grid together, so a new phantom never goes
  // out with the old one's tissues. The first request goes at once, later ones settle first.
  let request = $state<{ phantom: PhantomChoice | null; tissues: string[] | null; grid: ScanGrid | null } | null>(
    null,
  );
  // Not reactive: reading `request` here would re-run this effect on every request it sets
  let requested = false;
  $effect(() => {
    if (!sel.state || url) return;
    const next = $state.snapshot({ phantom, tissues: chosen, grid: scanGrid });
    if (!requested) {
      requested = true;
      request = next;
      return;
    }
    const t = setTimeout(() => (request = next), next.grid ? RESLICE_DELAY_MS : LOAD_DELAY_MS);
    return () => clearTimeout(t);
  });
  $effect(() => {
    if (!request) return;
    if (request.grid) maps.load(request.phantom, request.grid, request.tissues);
    else local.load(request.phantom, request.tissues, property);
  });
  const loading = $derived(url ? false : scanGrid ? maps.loading : local.loading);
  const error = $derived(url ? null : scanGrid ? maps.error : local.error);
</script>

<div class="flex flex-col gap-2 p-2 text-sm text-text">
  <div class="flex items-baseline gap-2">
    {#if url}
      <span class="truncate font-medium" title={url}>{title ?? niftiName(url)}</span>
    {:else}
      <span class="truncate font-medium" title="{(phantom ?? DEFAULT_PHANTOM).name} ({phantomSource(phantom ?? DEFAULT_PHANTOM)})">
        {name}{#if !phantom}<span class="ml-1 text-xs font-normal text-muted">({m.common_default()})</span>{/if}
      </span>
    {/if}
    {#if loading}<span class="shrink-0 text-xs text-accent">{m.common_preparing()}</span>{/if}
  </div>

  {#if url}
    <VolumeViewer volume={fileVolume} />
  {:else if scanGrid}
    <PhantomViewer
      maps={maps.maps}
      loading={maps.loading}
      {property}
      onproperty={(property) => sel.patch({ view: { property } })}
    />
    {#if maps.maps && maps.maps.coarsening > 1}
      <span class="text-xs text-muted">{m.preview_coarsened({ factor: maps.maps.coarsening })}</span>
    {/if}
  {:else}
    <VolumeViewer volume={local.volume}>
      {#snippet controls()}
        <PropertySelect properties={local.properties} {property} onproperty={(property) => sel.patch({ view: { property } })} />
      {/snippet}
    </VolumeViewer>
    {#if local.volume && local.coarsening > 1}
      <span class="text-xs text-muted">{m.viewer_coarsened({ factor: local.coarsening })}</span>
    {/if}
  {/if}
  {#if error}<p class="text-xs text-error-500">{error}</p>{/if}
  {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
</div>
