<script lang="ts">
  // The visual FOV planner: the phantom with the user's FoV box on top, edited with the
  // mouse (Ctrl + drag and wheel, see VolumeViewer; how, behind its info button). The
  // view (2×2 grid or one plane) is picked above it, per viewer; it fills the panel. The
  // same viewer as the NIfTI viewer, which shows a chosen NIfTI instead of the phantom.
  // Tissues and property follow the state (`tissues`, `view.property`), as in the
  // phantom preview, combined here (PhantomVolume). The sliders are the FOV planner
  // (FovPlanner).
  // Besides the user's FoV (always there), a menu (layers icon) shows more boxes, each
  // in its colour (per viewer, not in the state): the Field of Crop of the active
  // simulation, the sequence's Field of Effect as loaded with the FoV transform (and its
  // groups, e.g. one per slice), the FoE estimated from the untransformed one, the FoV
  // the sequence encodes (INTERIM, slow: only when chosen), and the sequence's own FoV
  // and FoE. They come from get_sequence_geometry, asked again once the FoV rests
  // (SequenceGeometry). Bound to a Selection, so it works on a session, locally in an
  // MCP App, and on the website.
  import { m } from "../../../paraglide/messages.js";
  import Check from "@lucide/svelte/icons/check";
  import Layers from "@lucide/svelte/icons/layers";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import { Menu, Portal } from "@skeletonlabs/skeleton-svelte";
  import { onDestroy } from "svelte";
  import { boxOf, grown, transformBox, transformOf, withBox } from "../../geometry/fov";
  import { formatNumber } from "../../i18n.svelte";
  import { SequenceGeometry } from "../../state/geometry.svelte";
  import { replacePatch } from "../../state/patch";
  import { PhantomVolume } from "../../state/phantom-volume.svelte";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";
  import type { Fov } from "../../types";
  import PropertySelect from "../viewer/PropertySelect.svelte";
  import VolumeViewer, { type Overlay } from "../viewer/VolumeViewer.svelte";

  let { sel }: { sel: Selection } = $props();

  // svelte-ignore state_referenced_locally
  const phantom = new PhantomVolume(sel.client);
  // svelte-ignore state_referenced_locally
  const geometry = new SequenceGeometry(sel.client);
  onDestroy(() => geometry.destroy());

  $effect(() => {
    if (sel.state) phantom.load(sel.state.phantom, sel.state.tissues ?? null, sel.state.view.property);
  });
  $effect(() => {
    const s = sel.state;
    if (s) geometry.load({ sequence: $state.snapshot(s.sequence), fov: $state.snapshot(s.fov), phantom: $state.snapshot(s.phantom) });
  });

  type Layer = "foc" | "foe" | "foe_groups" | "foe_estimated" | "fov_encoded" | "base_fov" | "base_foe";
  type Rgba = Overlay["rgba"];
  const LAYERS: { key: Layer; label: () => string; rgba: Rgba }[] = [
    { key: "foc", label: m.fov_layer_foc, rgba: [34, 197, 94, 255] },
    { key: "foe", label: m.fov_layer_foe, rgba: [217, 70, 239, 255] },
    { key: "foe_groups", label: m.fov_layer_foe_groups, rgba: [168, 85, 247, 255] },
    { key: "foe_estimated", label: m.fov_layer_foe_estimated, rgba: [244, 114, 182, 255] },
    { key: "fov_encoded", label: m.fov_layer_fov_encoded, rgba: [6, 182, 212, 255] },
    { key: "base_fov", label: m.fov_layer_base_fov, rgba: [148, 163, 184, 255] },
    { key: "base_foe", label: m.fov_layer_base_foe, rgba: [100, 116, 139, 255] },
  ];
  /** What is shown besides the user's FoV (per viewer). */
  let shown = $state<Record<Layer, boolean>>({
    foc: true,
    foe: true,
    foe_groups: false,
    foe_estimated: false,
    fov_encoded: false,
    base_fov: false,
    base_foe: false,
  });

  const base = $derived(geometry.baseSize);
  const box = $derived(sel.state ? boxOf(sel.state.fov, base) : null);
  const encodedInput = $derived(sel.state ? { sequence: $state.snapshot(sel.state.sequence), fov: $state.snapshot(sel.state.fov) } : null);

  /** The Field of Crop of the active configuration, if it simulates. */
  const foc = $derived.by((): Fov | null => {
    const config = sel.state?.scanner.config;
    if (config?.mode !== "simulate" || !box) return null;
    if (config.foc.mode === "user") return config.foc.box;
    if (config.foc.mode === "fov") return grown(box, config.foc.factor);
    return geometry.geometry?.foe?.total ?? null;
  });

  /** The boxes of each layer (several for the groups). */
  const boxes = $derived.by((): Record<Layer, Fov[]> => {
    const g = geometry.geometry;
    const one = (f: Fov | null | undefined) => (f ? [f] : []);
    const t = sel.state ? transformOf(sel.state.fov, base).transform : null;
    const encoded = encodedInput && geometry.encodedIsFor(encodedInput) ? geometry.encoded?.fov : null;
    return {
      foc: one(foc),
      foe: one(g?.foe?.total),
      foe_groups: g?.foe?.groups ?? [],
      foe_estimated: one(g?.base_foe?.total && t ? transformBox(t, g.base_foe.total) : null),
      fov_encoded: one(encoded),
      base_fov: one(g?.base_fov),
      base_foe: one(g?.base_foe?.total),
    };
  });

  const overlays = $derived<Overlay[]>(
    LAYERS.filter((l) => shown[l.key]).flatMap((l) =>
      boxes[l.key].map((fov, i) => ({ key: `${l.key}:${i}`, fov, rgba: l.rgba })),
    ),
  );

  function toggle(layer: Layer, on: boolean) {
    shown[layer] = on;
    if (layer === "fov_encoded" && on && encodedInput && !geometry.encodedIsFor(encodedInput)) geometry.estimate(encodedInput);
  }

  // The encoded FoV follows the FoV once it rests, while it is shown (slow: a toast says so)
  $effect(() => {
    const input = encodedInput;
    if (!shown.fov_encoded || !input || geometry.encodedIsFor(input)) return;
    const t = setTimeout(() => geometry.estimate(input), 1500);
    return () => clearTimeout(t);
  });

  function edit(change: Partial<Fov>) {
    if (!sel.state) return;
    const { fov, nonUniform } = withBox(sel.state.fov, change, base);
    if (nonUniform && fov.mode === "relative")
      toaster.warning({ title: m.fov_non_uniform_title(), description: m.fov_relative_uniform({ scale: formatNumber(fov.transform.scale, 3) }) });
    sel.patch({ fov: replacePatch(sel.state.fov, fov) });
  }

  const swatch = (rgba: Rgba) => `background-color: rgb(${rgba[0]} ${rgba[1]} ${rgba[2]})`;
</script>

<div class="flex h-full min-h-64 flex-col gap-1 text-sm text-text">
  {#if sel.state}
    <VolumeViewer volume={phantom.volume} fov={box} onfov={edit} {overlays} fill>
      {#snippet controls()}
        <PropertySelect
          properties={phantom.properties}
          property={sel.state?.view.property ?? "density"}
          onproperty={(property) => sel.patch({ view: { property } })}
        />
        <Menu closeOnSelect={false}>
          <Menu.Trigger class="btn-icon btn-icon-sm hover:preset-tonal shrink-0" aria-label={m.fov_layers()} title={m.fov_layers()}>
            {#if geometry.loading || geometry.estimating}
              <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />
            {:else}
              <Layers class="size-4" aria-hidden="true" />
            {/if}
          </Menu.Trigger>
          <Portal>
            <Menu.Positioner>
              <Menu.Content class="card min-w-56 bg-surface-100-900 p-1 text-xs shadow-overlay">
                {#each LAYERS as l (l.key)}
                  <Menu.OptionItem
                    type="checkbox"
                    value={l.key}
                    checked={shown[l.key]}
                    onCheckedChange={(on) => toggle(l.key, on)}
                    class="flex cursor-pointer items-center gap-2 rounded-base px-2 py-1 hover:preset-tonal"
                  >
                    <span class="inline-block size-3 shrink-0 rounded-sm" style={swatch(l.rgba)} aria-hidden="true"></span>
                    <Menu.ItemText class="flex-1">{l.label()}</Menu.ItemText>
                    {#if l.key === "fov_encoded" && geometry.estimating}
                      <LoaderCircle class="size-3 animate-spin" aria-hidden="true" />
                    {/if}
                    <Menu.ItemIndicator><Check class="size-3" aria-hidden="true" /></Menu.ItemIndicator>
                  </Menu.OptionItem>
                {/each}
              </Menu.Content>
            </Menu.Positioner>
          </Portal>
        </Menu>
      {/snippet}
    </VolumeViewer>
  {:else if sel.error}
    <p class="p-4 text-error-500">{sel.error}</p>
  {:else}
    <p class="p-4 text-muted">{m.common_loading_session()}</p>
  {/if}
  {#if phantom.loading}<p class="text-xs text-accent">{m.phantom_preparing()}</p>{/if}
  {#if sel.state && (sel.error || phantom.error || geometry.error)}
    <p class="text-xs text-error-500">{sel.error ?? phantom.error ?? geometry.error}</p>
  {/if}
</div>
