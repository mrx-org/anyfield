<script lang="ts">
  // A number between minus and plus. Held down, they repeat after a delay, like a held
  // key; Enter or Space on them steps once. The field takes typed numbers (integers
  // only with an integer `step`); text that is none is marked and not sent. `min` and
  // `max` bound the steps and what is typed. `onchange` gets the new number,
  // undefined for an emptied field.
  import Minus from "@lucide/svelte/icons/minus";
  import Plus from "@lucide/svelte/icons/plus";
  import { m } from "../../paraglide/messages.js";
  import { formatValue, parseValue, snap } from "../params";

  let {
    value,
    onchange,
    label,
    placeholder,
    step = 1,
    min = -Infinity,
    max = Infinity,
    class: cls = "",
  }: {
    value: number | null;
    onchange: (value: number | undefined) => void;
    /** Accessible name of the field. */
    label: string;
    placeholder?: string;
    step?: number;
    min?: number;
    max?: number;
    class?: string;
  } = $props();

  const HOLD_DELAY_MS = 400;
  const HOLD_EVERY_MS = 60;
  let holdTimer: ReturnType<typeof setTimeout> | undefined;
  let invalid = $state(false);

  const integer = $derived(Number.isInteger(step));
  const bound = (n: number) => Math.min(max, Math.max(min, integer ? n : snap(n, step)));

  function stepBy(from: number, dir: 1 | -1) {
    const n = bound(from + dir * step);
    if (n !== value) onchange(n);
    return n;
  }

  function startHold(e: PointerEvent, dir: 1 | -1) {
    if (e.button !== 0) return;
    e.preventDefault();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    let n = stepBy(value ?? 0, dir);
    const tick = () => {
      n = stepBy(n, dir);
      holdTimer = setTimeout(tick, HOLD_EVERY_MS);
    };
    holdTimer = setTimeout(tick, HOLD_DELAY_MS);
  }

  function stopHold() {
    clearTimeout(holdTimer);
    holdTimer = undefined;
  }

  $effect(() => stopHold);

  function read(text: string) {
    const r = parseValue(integer ? "int" : "float", text);
    invalid = "error" in r;
    if ("value" in r) onchange(r.value === undefined ? undefined : bound(r.value as number));
  }
</script>

{#snippet stepper(dir: 1 | -1)}
  <button
    type="button"
    class="btn-icon h-full w-7 touch-none p-0 select-none preset-tonal"
    aria-label={dir < 0 ? m.common_decrease() : m.common_increase()}
    disabled={dir < 0 ? (value ?? 0) <= min : (value ?? 0) >= max}
    onpointerdown={(e) => startHold(e, dir)}
    onpointerup={stopHold}
    onpointercancel={stopHold}
    onlostpointercapture={stopHold}
    onclick={(e) => e.detail === 0 && stepBy(value ?? 0, dir)}
  >
    {#if dir < 0}<Minus class="size-3.5" aria-hidden="true" />{:else}<Plus class="size-3.5" aria-hidden="true" />{/if}
  </button>
{/snippet}

<div class="field-group grid-cols-[auto_minmax(3rem,1fr)_auto] {cls}">
  {@render stepper(-1)}
  <input
    type="number"
    {step}
    min={Number.isFinite(min) ? min : undefined}
    max={Number.isFinite(max) ? max : undefined}
    inputmode="decimal"
    class="input px-1.5 py-0.5 text-center font-mono text-xs no-spin {invalid ? 'border-error-500' : ''}"
    aria-label={label}
    aria-invalid={invalid}
    title={invalid ? (integer ? m.common_bad_int() : m.common_bad_float()) : undefined}
    {placeholder}
    value={formatValue(value)}
    onchange={(e) => read(e.currentTarget.value)}
    onkeydown={(e) => e.key === "Enter" && read(e.currentTarget.value)}
  />
  {@render stepper(1)}
</div>
