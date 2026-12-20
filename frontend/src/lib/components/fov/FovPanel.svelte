<script lang="ts">
  // Numeric FoV controls. Two modes (switch on top): relative (the default) places the
  // sequence's own FoV (`base`, from its definitions) with a transform, as on a scanner:
  // shift, rotation and one scale; absolute is a box of its own (a scale that differs
  // per axis goes to the sequence as its geometric mean: a toast says so, once when it
  // starts to differ). Switching keeps the box where it can. Under it, the matrix of the
  // reconstruction only (the simulation's grid is in the scanner configuration); it
  // moves to the reconstruction settings (an info icon says so). Emits changes; the
  // Selection applies them.
  import { m } from "../../../paraglide/messages.js";
  import { icons } from "../../icons";
  import { SegmentedControl, Slider } from "@skeletonlabs/skeleton-svelte";
  import { formatNumber } from "../../i18n.svelte";
  import { boxOf, MAX_SCALE, MIN_SCALE, scaleOf, withMode } from "../../geometry/fov";
  import { toaster } from "../../toast";
  import type { Fov, FovChoice, Vec3 } from "../../types";
  import Tip from "../Tip.svelte";

  let {
    fov,
    base,
    matrix,
    onfov,
    onmatrix,
  }: {
    fov: FovChoice;
    /** The sequence's own FoV size (mm). */
    base: Vec3;
    matrix: Vec3;
    onfov: (fov: FovChoice) => void;
    onmatrix: (matrix: Vec3) => void;
  } = $props();

  type Field = "center_mm" | "rotation_deg" | "size_mm";
  const groups: Array<{ field: Field; label: () => string; unit: string; min: number; max: number; step: number }> = [
    { field: "center_mm", label: m.fov_position, unit: "mm", min: -150, max: 150, step: 1 },
    { field: "rotation_deg", label: m.fov_rotation, unit: "°", min: -180, max: 180, step: 1 },
    { field: "size_mm", label: m.fov_size, unit: "mm", min: 1, max: 400, step: 1 },
  ];
  const axes = ["x", "y", "z"] as const;
  const relative = $derived(fov.mode === "relative");
  /** The box either mode makes: what the sliders show. */
  const box = $derived(boxOf(fov, base));
  const shown = $derived(relative ? groups.filter((g) => g.field !== "size_mm") : groups);
  const nonUniform = $derived(fov.mode === "absolute" && scaleOf(fov.box.size_mm, base).nonUniform);

  function warnIfNonUniform(next: FovChoice) {
    if (next.mode !== "absolute" || nonUniform) return;
    const { scale, nonUniform: now } = scaleOf(next.box.size_mm, base);
    if (now) toaster.warning({ title: m.fov_non_uniform_title(), description: m.fov_non_uniform({ scale: formatNumber(scale, 3) }) });
  }

  function set(field: Field, axis: number, v: number) {
    if (!Number.isFinite(v) || v === box[field][axis]) return;
    const vec = [...box[field]] as Vec3;
    vec[axis] = v;
    let next: FovChoice;
    if (fov.mode === "absolute") next = { mode: "absolute", box: { ...fov.box, [field]: vec } as Fov };
    else {
      const key = field === "center_mm" ? "position_mm" : "rotation_deg";
      next = { mode: "relative", transform: { ...fov.transform, [key]: vec } };
    }
    warnIfNonUniform(next);
    onfov(next);
  }

  function setScale(v: number) {
    if (fov.mode !== "relative" || !Number.isFinite(v) || v === fov.transform.scale) return;
    onfov({ mode: "relative", transform: { ...fov.transform, scale: Math.min(MAX_SCALE, Math.max(MIN_SCALE, v)) } });
  }

  function setMode(mode: string | null) {
    if ((mode !== "relative" && mode !== "absolute") || mode === fov.mode) return;
    const { fov: next, nonUniform: lost } = withMode(fov, mode, base);
    if (lost) toaster.warning({ title: m.fov_non_uniform_title(), description: m.fov_to_relative_mean() });
    onfov(next);
  }

  function setMatrix(axis: number, raw: string) {
    const v = Math.round(Number(raw));
    if (!Number.isFinite(v) || v < 1 || v > 1024) return;
    const next = [...matrix] as Vec3;
    next[axis] = v;
    onmatrix(next);
  }

  const voxel = $derived(box.size_mm.map((s, i) => s / matrix[i]));
  const legend = "legend mb-1 text-xs font-semibold uppercase tracking-wide text-muted";
</script>

{#snippet slider(label: string, value: number, min: number, max: number, step: number, onvalue: (v: number) => void, axis = "")}
  <div class="grid grid-cols-[1rem_1fr_4.5rem] items-center gap-2">
    <span class="text-muted">{axis}</span>
    <Slider {min} {max} {step} value={[value]} onValueChange={(d) => onvalue(d.value[0])} aria-label={[`${label} ${axis}`]}>
      <Slider.Control>
        <Slider.Track>
          <Slider.Range class="bg-primary-500" />
        </Slider.Track>
        <Slider.Thumb index={0} class="ring-primary-500">
          <Slider.HiddenInput />
        </Slider.Thumb>
      </Slider.Control>
    </Slider>
    <input
      type="number"
      {min}
      {max}
      {step}
      value={Math.round(value * 1000) / 1000}
      onchange={(e) => onvalue(Number(e.currentTarget.value))}
      class="input px-1.5 py-0.5 text-right"
      aria-label={m.fov_value({ label, axis })}
    />
  </div>
{/snippet}

<div class="flex flex-col gap-4 text-sm">
  <SegmentedControl value={fov.mode} onValueChange={(d) => setMode(d.value)}>
    <SegmentedControl.Control class="gap-1 p-1" aria-label={m.fov_mode()}>
      <SegmentedControl.Indicator />
      <SegmentedControl.Item value="relative" class="btn-sm flex-1 px-2" title={m.fov_relative_title()}>
        <SegmentedControl.ItemText>{m.fov_relative()}</SegmentedControl.ItemText>
        <SegmentedControl.ItemHiddenInput />
      </SegmentedControl.Item>
      <SegmentedControl.Item value="absolute" class="btn-sm flex-1 px-2" title={m.fov_absolute_title()}>
        <SegmentedControl.ItemText>{m.fov_absolute()}</SegmentedControl.ItemText>
        <SegmentedControl.ItemHiddenInput />
      </SegmentedControl.Item>
    </SegmentedControl.Control>
  </SegmentedControl>

  {#each shown as g (g.field)}
    <fieldset class="fieldset flex flex-col gap-2">
      <legend class={legend}>{g.label()} ({g.unit})</legend>
      {#each axes as axis, i (axis)}
        {@render slider(g.label(), box[g.field][i], g.min, g.max, g.step, (v) => set(g.field, i, v), axis)}
      {/each}
    </fieldset>
  {/each}
  {#if fov.mode === "relative"}
    <fieldset class="fieldset flex flex-col gap-2">
      <legend class={legend}>{m.fov_scale()}</legend>
      {@render slider(m.fov_scale(), fov.transform.scale, 0.1, 4, 0.01, setScale)}
      <span class="text-xs text-muted">
        {m.fov_size()}: {box.size_mm.map((s) => formatNumber(s, 1)).join(" × ")} mm
      </span>
    </fieldset>
  {:else if nonUniform}
    <p class="text-xs text-warning-600-400">{m.fov_non_uniform_hint()}</p>
  {/if}
  <fieldset class="fieldset flex flex-col gap-2">
    <legend class="{legend} flex items-center gap-1">
      {m.fov_reco_matrix()}
      <Tip>
        <icons.status_info class="size-3.5" aria-label={m.fov_reco_matrix_info()} />
        {#snippet content()}<p class="max-w-64 text-xs normal-case tracking-normal">{m.fov_reco_matrix_info()}</p>{/snippet}
      </Tip>
    </legend>
    <div class="grid grid-cols-3 gap-2">
      {#each axes as axis, i (axis)}
        <label class="flex items-center gap-1">
          <span class="text-muted">{axis}</span>
          <input
            type="number"
            min="1"
            max="1024"
            step="1"
            value={matrix[i]}
            onchange={(e) => setMatrix(i, e.currentTarget.value)}
            class="input px-1.5 py-0.5 text-right"
            aria-label="{m.fov_reco_matrix()} {axis}"
          />
        </label>
      {/each}
    </div>
    <span class="text-xs text-muted">{m.fov_voxel()}: {voxel.map((v) => formatNumber(v, 2)).join(" × ")} mm</span>
  </fieldset>
</div>
