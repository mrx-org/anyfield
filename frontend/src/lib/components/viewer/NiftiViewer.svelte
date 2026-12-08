<script lang="ts">
  // The NIfTI viewer (tool `nifti_viewer`): one volume in the viewer core (VolumeViewer),
  // the same viewer as the visual FOV planner (FovViewer) without the FOV box. It shows
  // - the chosen phantom and its tissues (state field `tissues`), with the property to
  //   pick (state field `view`). The tissues are combined here, in a Web Worker, from
  //   the phantom's .zip (PhantomVolume). Loads the phantom only while it is shown.
  // - or a NIfTI (e.g. a reconstruction in the gateway's CAS, `/files/<hash>`).
  // As a tool its title is a dropdown: the phantom and the NIfTIs opened (state field
  // `niftis`, newest first). Picking one puts it in front; every viewer follows the
  // front, so a NIfTI opened elsewhere (a finished measurement, the AI) shows here.
  // Which one a viewer shows is per viewer, not in the state; it starts with `url`, else
  // the newest NIfTI, else the phantom.
  // `grid: "fov"`: the phantom on the planned scan grid (state fields `fov` and `matrix`),
  // resliced by the gateway. `embedded` (folded out in the phantom browser or the FOV
  // planner): a square view of the phantom, nothing to pick.
  import { m } from "../../../paraglide/messages.js";
  import { phantomSource } from "../../phantom";
  import { MapsLoader, niftiName } from "../../state/maps.svelte";
  import { recentPatch } from "../../state/niftis";
  import { PhantomVolume } from "../../state/phantom-volume.svelte";
  import { DEFAULT_PHANTOM } from "../../state/patch";
  import type { Selection } from "../../state/selection";
  import type { PhantomChoice, RecentNifti, ScanGrid, ViewVolume } from "../../types";
  import PhantomViewer from "../phantom/PhantomViewer.svelte";
  import PropertySelect from "./PropertySelect.svelte";
  import VolumeViewer from "./VolumeViewer.svelte";

  let {
    sel,
    url = null,
    title = null,
    grid = null,
    embedded = false,
  }: {
    sel: Selection;
    /** The NIfTI to show first. */
    url?: string | null;
    /** Its name (default: the file name of the URL). */
    title?: string | null;
    /** "fov": the phantom on the planned scan grid. */
    grid?: "fov" | null;
    /** Folded out in another tool: a square view of the phantom, nothing to pick. */
    embedded?: boolean;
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

  // --- Which volume: the phantom or a NIfTI ----------------------------------------

  const choosable = $derived(!embedded && !grid);
  const niftis = $derived<RecentNifti[]>(sel.state?.niftis ?? []);
  const head = $derived(niftis[0]?.url ?? null);
  /** Picked here (null: the phantom); undefined: not yet, the start applies. */
  let picked = $state<string | null | undefined>(undefined);
  // svelte-ignore state_referenced_locally
  const start = choosable ? (url ?? null) : null;
  /** URL of the NIfTI shown; null: the phantom. */
  const shownUrl = $derived(
    !choosable ? null : picked !== undefined ? picked : (start ?? (sel.state ? head : null)),
  );
  const shownTitle = $derived(
    shownUrl === null ? null : (niftis.find((n) => n.url === shownUrl)?.title || (shownUrl === url ? title : null) || null),
  );

  // A new NIfTI in front (opened elsewhere, picked in another viewer): show it
  let seenHead: string | null | undefined = undefined;
  $effect(() => {
    const h = head;
    if (!sel.state) return;
    if (seenHead !== undefined && h !== seenHead && h !== null) picked = h;
    seenHead = h;
  });

  // Opened with a NIfTI the list does not have (an older panel, an app): add it
  let added = false;
  $effect(() => {
    if (added || !start || !sel.state) return;
    added = true;
    if (!sel.state.niftis.some((n) => n.url === start)) {
      const patch = recentPatch(sel.state, { url: start, title: title ?? "" });
      if (patch) sel.patch(patch);
    }
  });

  function pick(value: string) {
    if (!value) {
      picked = null;
      return;
    }
    picked = value;
    const entry = niftis.find((n) => n.url === value);
    const patch = entry && sel.state ? recentPatch(sel.state, entry) : null;
    if (patch) sel.patch(patch);
  }

  const label = (n: RecentNifti) => n.title || niftiName(n.url);

  /** The NIfTI shown; NiiVue tells the format by the name, so a title like x.nii.gz names it. */
  const fileVolume = $derived<ViewVolume | null>(
    shownUrl
      ? {
          id: shownUrl,
          url: shownUrl,
          name: shownTitle && /\.nii(\.gz)?$/.test(shownTitle) ? shownTitle : niftiName(shownUrl),
          label: shownTitle ?? "",
          unit: "",
        }
      : null,
  );

  // --- The phantom -------------------------------------------------------------------

  // The phantom to load: phantom, tissues and grid together, so a new phantom never goes
  // out with the old one's tissues. The first request goes at once, later ones settle first.
  let request = $state<{ phantom: PhantomChoice | null; tissues: string[] | null; grid: ScanGrid | null } | null>(
    null,
  );
  // Not reactive: reading `request` here would re-run this effect on every request it sets
  let requested = false;
  $effect(() => {
    if (!sel.state || shownUrl) return;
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
  const loading = $derived(shownUrl ? false : scanGrid ? maps.loading : local.loading);
  const error = $derived(shownUrl ? null : scanGrid ? maps.error : local.error);
  const phantomTitle = $derived(`${(phantom ?? DEFAULT_PHANTOM).name} (${phantomSource(phantom ?? DEFAULT_PHANTOM)})`);
</script>

<div class="flex flex-col text-sm text-text {embedded ? 'gap-2 p-2' : 'h-full min-h-64 gap-1'}">
  <div class="flex items-baseline gap-2">
    {#if choosable && sel.state}
      <select
        class="select min-w-0 flex-1 text-xs font-medium"
        aria-label={m.viewer_source()}
        title={shownUrl ?? phantomTitle}
        value={shownUrl ?? ""}
        onchange={(e) => pick(e.currentTarget.value)}
      >
        <option value="">{m.viewer_source_phantom({ name })}{phantom ? "" : ` (${m.common_default()})`}</option>
        {#if shownUrl && !niftis.some((n) => n.url === shownUrl)}
          <option value={shownUrl}>{shownTitle ?? niftiName(shownUrl)}</option>
        {/if}
        {#each niftis as n (n.url)}<option value={n.url}>{label(n)}</option>{/each}
      </select>
    {:else if shownUrl}
      <span class="truncate font-medium" title={shownUrl}>{shownTitle ?? niftiName(shownUrl)}</span>
    {:else}
      <span class="truncate font-medium" title={phantomTitle}>
        {name}{#if !phantom}<span class="ml-1 text-xs font-normal text-muted">({m.common_default()})</span>{/if}
      </span>
    {/if}
    {#if loading}<span class="shrink-0 text-xs text-accent">{m.common_preparing()}</span>{/if}
  </div>

  {#if shownUrl}
    <VolumeViewer volume={fileVolume} fill={!embedded} />
  {:else if scanGrid}
    <PhantomViewer
      maps={maps.maps}
      loading={maps.loading}
      {property}
      onproperty={(property) => sel.patch({ view: { property } })}
      fill={!embedded}
    />
    {#if maps.maps && maps.maps.coarsening > 1}
      <span class="text-xs text-muted">{m.preview_coarsened({ factor: maps.maps.coarsening })}</span>
    {/if}
  {:else}
    <VolumeViewer volume={local.volume} fill={!embedded}>
      {#snippet controls()}
        <PropertySelect properties={local.properties} {property} onproperty={(property) => sel.patch({ view: { property } })} />
      {/snippet}
    </VolumeViewer>
  {/if}
  {#if error}<p class="text-xs text-error-500">{error}</p>{/if}
  {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
</div>
