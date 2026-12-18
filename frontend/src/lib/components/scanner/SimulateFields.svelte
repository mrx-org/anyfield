<script lang="ts">
  // The settings of a simulation: its Field of Crop (the part of the phantom simulated:
  // the Field of Effect of the sequence's RF pulses with a threshold, the FoV enlarged
  // per axis, or a box of its own) and its grid (the phantom's voxel size, a matrix of
  // its own, or the sequence's resolution). The crop is drawn in the visual FOV planner.
  // The reconstruction ignores both for now (a note says so).
  import { m } from "../../../paraglide/messages.js";
  import { DEFAULT_FOC, DEFAULT_GRID } from "../../measure";
  import type { Foc, SimGrid, SimulateConfig, Vec3 } from "../../types";
  import NumberInput from "../NumberInput.svelte";

  let {
    config,
    onfoc,
    ongrid,
  }: { config: SimulateConfig; onfoc: (foc: Foc) => void; ongrid: (grid: SimGrid) => void } = $props();

  const FOC_MODES: { mode: Foc["mode"]; label: () => string }[] = [
    { mode: "foe", label: m.sim_foc_foe },
    { mode: "fov", label: m.sim_foc_fov },
    { mode: "user", label: m.sim_foc_user },
  ];
  const GRID_MODES: { mode: SimGrid["mode"]; label: () => string }[] = [
    { mode: "full", label: m.sim_grid_full },
    { mode: "user", label: m.sim_grid_user },
    { mode: "sequence", label: m.sim_grid_sequence },
  ];
  const axes = ["x", "y", "z"] as const;
  const BOX_FIELDS = [
    { field: "center_mm", label: m.fov_position, step: 1, min: -2000, max: 2000 },
    { field: "rotation_deg", label: m.fov_rotation, step: 1, min: -180, max: 180 },
    { field: "size_mm", label: m.fov_size, step: 1, min: 1, max: 4000 },
  ] as const;

  const with3 = (v: Vec3, i: number, x: number): Vec3 => v.map((old, j) => (j === i ? x : old)) as Vec3;
</script>

{#snippet triple(label: string, value: Vec3, step: number, min: number, max: number, onvalue: (v: Vec3) => void)}
  <div class="flex flex-col gap-1">
    <span class="text-xs text-muted">{label}</span>
    <div class="grid grid-cols-3 gap-1">
      {#each axes as axis, i (axis)}
        <NumberInput
          value={value[i]}
          {step}
          {min}
          {max}
          label="{label} {axis}"
          onchange={(x) => x !== undefined && onvalue(with3(value, i, x))}
        />
      {/each}
    </div>
  </div>
{/snippet}

<label class="label">
  <span class="label-text text-xs text-muted">{m.sim_foc()}</span>
  <select
    class="select text-sm"
    value={config.foc.mode}
    title={m.sim_foc_title()}
    onchange={(e) => onfoc(structuredClone(DEFAULT_FOC[e.currentTarget.value as Foc["mode"]]))}
  >
    {#each FOC_MODES as f (f.mode)}<option value={f.mode}>{f.label()}</option>{/each}
  </select>
</label>
{#if config.foc.mode === "foe"}
  {@const foc = config.foc}
  <label class="label">
    <span class="label-text text-xs text-muted">{m.sim_foe_fraction()}</span>
    <NumberInput
      value={foc.foe_fraction}
      step={0.01}
      min={0.01}
      max={1}
      label={m.sim_foe_fraction()}
      onchange={(x) => x !== undefined && onfoc({ ...foc, foe_fraction: x })}
    />
  </label>
{:else if config.foc.mode === "fov"}
  {@const foc = config.foc}
  {@render triple(m.sim_foc_factor(), foc.factor, 0.1, 0.1, 10, (factor) => onfoc({ ...foc, factor }))}
{:else}
  {@const foc = config.foc}
  {#each BOX_FIELDS as b (b.field)}
    {@render triple(b.label(), foc.box[b.field], b.step, b.min, b.max, (v) => onfoc({ ...foc, box: { ...foc.box, [b.field]: v } }))}
  {/each}
{/if}

<label class="label">
  <span class="label-text text-xs text-muted">{m.sim_grid()}</span>
  <select
    class="select text-sm"
    value={config.grid.mode}
    title={m.sim_grid_title()}
    onchange={(e) => ongrid(structuredClone(DEFAULT_GRID[e.currentTarget.value as SimGrid["mode"]]))}
  >
    {#each GRID_MODES as g (g.mode)}<option value={g.mode}>{g.label()}</option>{/each}
  </select>
</label>
{#if config.grid.mode === "user"}
  {@const grid = config.grid}
  {@render triple(m.fov_matrix(), grid.matrix, 1, 1, 1024, (matrix) => ongrid({ ...grid, matrix }))}
{/if}
<p class="text-xs text-warning-600-400">{m.sim_reco_ignores()}</p>
