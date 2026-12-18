<script lang="ts">
  // The NIfTI viewer (tool `nifti_viewer`): one volume in the viewer core (VolumeViewer),
  // the same viewer as the visual FOV planner (FovViewer) without the FOV box. It shows
  // - the chosen phantom and its tissues (state field `tissues`), with the property to
  //   pick (state field `view`). The tissues are combined here, in a Web Worker, from
  //   the phantom's .zip (PhantomVolume). Loads the phantom only while it is shown.
  // - or a NIfTI (e.g. a reconstruction in the gateway's CAS, `/files/<hash>`).
  // As a tool, next to the plane a menu: what this viewer showed (state field
  // `niftis`, newest first; url null: the phantom), only that. Each entry by its file
  // name without extension, a title of its own (e.g. from the AI) quoted, an icon for a
  // complex image. A complex image (magnitude `url`, phase `phase_url`) has a button
  // that switches between the two; a NIfTI shown has a download button. What a viewer shows goes
  // in front (picked, or the first it shows); every viewer follows the front, so a NIfTI
  // opened elsewhere (a finished measurement, the AI) shows here.
  // Which one a viewer shows is per viewer, not in the state; it starts with `url`, else
  // the front, else the phantom.
  // `grid: "fov"`: the phantom on the planned scan grid (state fields `fov` and `matrix`),
  // resliced by the gateway.
  import { m } from "../../../paraglide/messages.js";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import CircleLetterM from "@lucide/svelte/icons/circle-letter-m";
  import CircleLetterP from "@lucide/svelte/icons/circle-letter-p";
  import Download from "@lucide/svelte/icons/download";
  import Radius from "@lucide/svelte/icons/radius";
  import { Menu, Portal } from "@skeletonlabs/skeleton-svelte";
  import { onDestroy } from "svelte";
  import { downloadFile } from "../../download";
  import { boxOf } from "../../geometry/fov";
  import { SequenceGeometry } from "../../state/geometry.svelte";
  import { phantomSource } from "../../phantom";
  import { MapsLoader, niftiName } from "../../state/maps.svelte";
  import { niftiLabel, recentPatch } from "../../state/niftis";
  import { PhantomVolume } from "../../state/phantom-volume.svelte";
  import { toaster } from "../../toast";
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
    phase_url = null,
    grid = null,
  }: {
    sel: Selection;
    /** The NIfTI to show first. */
    url?: string | null;
    /** Its name (default: the file name of the URL). */
    title?: string | null;
    /** The phase of a complex image; `url` is then its magnitude. */
    phase_url?: string | null;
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
  // The user's FoV as a box needs the sequence's own FoV (relative mode)
  // svelte-ignore state_referenced_locally
  const geometry = new SequenceGeometry(sel.client);
  onDestroy(() => geometry.destroy());
  $effect(() => {
    const s = sel.state;
    if (grid === "fov" && s)
      geometry.load({ sequence: $state.snapshot(s.sequence), fov: $state.snapshot(s.fov), phantom: $state.snapshot(s.phantom) });
  });
  const scanGrid = $derived<ScanGrid | null>(
    grid === "fov" && sel.state ? { fov: boxOf(sel.state.fov, geometry.baseSize), matrix: sel.state.matrix } : null,
  );
  const name = $derived((phantom ?? DEFAULT_PHANTOM).name.replace(/\.(json|zip)$/, ""));
  /** Tissues chosen; null: all. */
  const chosen = $derived(sel.state?.tissues?.length ? sel.state.tissues : null);

  // --- Which volume: the phantom or a NIfTI ----------------------------------------

  const choosable = $derived(!grid);
  const niftis = $derived<RecentNifti[]>(sel.state?.niftis ?? []);
  /** The front's URL (null: the phantom); undefined: nothing shown yet. */
  const head = $derived(niftis.length ? niftis[0].url : undefined);
  /** Picked here (null: the phantom); undefined: not yet, the start applies. */
  let picked = $state<string | null | undefined>(undefined);
  // svelte-ignore state_referenced_locally
  const start = choosable ? (url ?? null) : null;
  /** URL of the NIfTI shown; null: the phantom. */
  const shownUrl = $derived(
    !choosable ? null : picked !== undefined ? picked : (start ?? (sel.state ? (head ?? null) : null)),
  );
  /** The entry shown (null: the phantom): of the list, else as the tool was opened. */
  const shownEntry = $derived<RecentNifti | null>(
    shownUrl === null
      ? null
      : (niftis.find((n) => n.url === shownUrl) ??
          (shownUrl === url
            ? { url, title: title ?? "", phase_url: phase_url ?? null }
            : { url: shownUrl, title: "", phase_url: null })),
  );
  const shownTitle = $derived(shownEntry?.title || null);
  /** Of a complex image: the phase shown (per viewer; stays when another one is picked). */
  let phase = $state(false);
  const showsPhase = $derived(phase && !!shownEntry?.phase_url);
  /** URL of the volume shown: the NIfTI's, of a complex image its magnitude or phase. */
  const volumeUrl = $derived(showsPhase ? shownEntry!.phase_url! : shownUrl);

  // Something new in front (opened elsewhere, picked in another viewer): show it
  let seenHead: string | null | undefined = undefined;
  let seen = false;
  $effect(() => {
    const h = head;
    if (!sel.state) return;
    if (seen && h !== seenHead && h !== undefined) picked = h;
    seenHead = h;
    seen = true;
  });

  // What it shows first and the list does not have (a NIfTI of an older panel or an
  // app, the phantom of an empty list): add it, in front
  let added = false;
  $effect(() => {
    if (added || !choosable || !sel.state) return;
    added = true;
    const first = start ?? (sel.state.niftis.length ? undefined : null);
    if (first !== undefined && !sel.state.niftis.some((n) => n.url === first)) {
      const patch = recentPatch(
        sel.state,
        first ? { url: first, title: title ?? "", phase_url: phase_url ?? null } : { url: null, title: "" },
      );
      if (patch) sel.patch(patch);
    }
  });

  function pick(value: string) {
    const u = value || null;
    picked = u;
    const entry = u === null ? { url: null, title: "" } : niftis.find((n) => n.url === u);
    const patch = entry && sel.state ? recentPatch(sel.state, entry) : null;
    if (patch) sel.patch(patch);
  }

  const phantomLabel = $derived(`${m.viewer_source_phantom({ name })}${phantom ? "" : ` (${m.common_default()})`}`);
  // Menu values: a NIfTI's URL, or this for the phantom
  const PHANTOM = "phantom";

  /** The file name the volume shown has; NiiVue tells the format by it, so a title like
   * x.nii.gz (of the magnitude) names it. */
  const fileName = $derived(
    volumeUrl === null
      ? ""
      : !showsPhase && shownTitle && /\.nii(\.gz)?$/.test(shownTitle)
        ? shownTitle
        : niftiName(volumeUrl),
  );
  const fileVolume = $derived<ViewVolume | null>(
    volumeUrl ? { id: volumeUrl, url: volumeUrl, name: fileName, label: shownTitle ?? "", unit: "" } : null,
  );

  async function download() {
    if (!volumeUrl) return;
    try {
      await downloadFile(sel.client.transport, volumeUrl, fileName);
    } catch (e) {
      toaster.error({ title: m.viewer_download_failed(), description: e instanceof Error ? e.message : String(e) });
    }
  }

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

{#snippet entry(n: RecentNifti | null)}
  {#if n?.url}
    {@const l = niftiLabel({ url: n.url, title: n.title })}
    {#if n.phase_url}<Radius class="size-3.5 shrink-0 text-muted" aria-label={m.viewer_complex()} />{/if}
    <span class="min-w-0 flex-1 truncate">{l.quoted ? m.viewer_nifti_title({ title: l.text }) : l.text}</span>
  {:else}
    <span class="min-w-0 flex-1 truncate">{phantomLabel}</span>
  {/if}
{/snippet}

{#snippet source()}
  <Menu onSelect={(e) => pick(e.value === PHANTOM ? "" : e.value)}>
    <Menu.Trigger
      class="input flex min-w-0 flex-1 items-center gap-1 px-2 py-1 text-left text-xs"
      aria-label={m.viewer_source()}
      title={shownUrl ?? phantomTitle}
    >
      {@render entry(shownEntry)}
      <ChevronDown class="size-4 shrink-0 text-muted" aria-hidden="true" />
    </Menu.Trigger>
    <Portal>
      <Menu.Positioner>
        <Menu.Content class="max-h-96 overflow-y-auto">
          {#if !niftis.some((n) => n.url === shownUrl)}
            <Menu.Item value={shownUrl ?? PHANTOM} title={shownUrl ?? phantomTitle}>
              <div class="flex min-w-0 items-center gap-1 text-xs">{@render entry(shownEntry)}</div>
            </Menu.Item>
          {/if}
          {#each niftis as n (n.url ?? PHANTOM)}
            <Menu.Item value={n.url ?? PHANTOM} title={n.url ?? phantomTitle}>
              <div class="flex min-w-0 items-center gap-1 text-xs">{@render entry(n)}</div>
            </Menu.Item>
          {/each}
        </Menu.Content>
      </Menu.Positioner>
    </Portal>
  </Menu>
  {#if loading}<span class="shrink-0 text-xs text-accent">{m.common_preparing()}</span>{/if}
{/snippet}

{#snippet niftiControls()}
  {#if choosable && sel.state}{@render source()}{/if}
  {#if shownEntry?.phase_url}
    {@const label = showsPhase ? m.viewer_phase_shown() : m.viewer_magnitude_shown()}
    <button
      type="button"
      class="btn-icon btn-icon-sm shrink-0 hover:preset-tonal"
      aria-label={label}
      title={label}
      onclick={() => (phase = !showsPhase)}
    >
      {#if showsPhase}<CircleLetterP class="size-4" aria-hidden="true" />{:else}<CircleLetterM class="size-4" aria-hidden="true" />{/if}
    </button>
  {/if}
  <button
    type="button"
    class="btn-icon btn-icon-sm shrink-0 hover:preset-tonal"
    aria-label={m.viewer_download()}
    title={m.viewer_download()}
    onclick={download}
  >
    <Download class="size-4" aria-hidden="true" />
  </button>
{/snippet}

<div class="flex h-full min-h-64 flex-col gap-1 text-sm text-text">
  {#if !(choosable && sel.state)}
    <div class="flex items-baseline gap-2">
      {#if shownUrl}
        <span class="flex min-w-0 items-center gap-1 font-medium" title={shownUrl}>{@render entry(shownEntry)}</span>
      {:else}
        <span class="truncate font-medium" title={phantomTitle}>
          {name}{#if !phantom}<span class="ml-1 text-xs font-normal text-muted">({m.common_default()})</span>{/if}
        </span>
      {/if}
      {#if loading}<span class="shrink-0 text-xs text-accent">{m.common_preparing()}</span>{/if}
    </div>
  {/if}

  {#if shownUrl}
    <VolumeViewer volume={fileVolume} fill>
      {#snippet controls()}{@render niftiControls()}{/snippet}
    </VolumeViewer>
  {:else if scanGrid}
    <PhantomViewer
      maps={maps.maps}
      loading={maps.loading}
      {property}
      onproperty={(property) => sel.patch({ view: { property } })}
      fill
    />
    {#if maps.maps && maps.maps.coarsening > 1}
      <span class="text-xs text-muted">{m.preview_coarsened({ factor: maps.maps.coarsening })}</span>
    {/if}
  {:else}
    <VolumeViewer volume={local.volume} fill>
      {#snippet controls()}
        <PropertySelect properties={local.properties} {property} onproperty={(property) => sel.patch({ view: { property } })} />
        {#if choosable && sel.state}{@render source()}{/if}
      {/snippet}
    </VolumeViewer>
  {/if}
  {#if error}<p class="text-xs text-error-500">{error}</p>{/if}
  {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
</div>
