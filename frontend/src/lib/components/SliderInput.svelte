<script lang="ts">
  // A number as slider with a field beside it to type it. Without `min` and `max` the
  // range is guessed from `reference` (e.g. a default; lib/params.ts floatRange) and
  // set anew only by a typed value: dragging keeps it, a value from elsewhere outside
  // it widens it. Slider values snap to the step. `onchange` gets the new number,
  // undefined for an emptied field.
  import { Slider } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../paraglide/messages.js";
  import { floatRange, formatValue, parseValue, snap } from "../params";

  let {
    value,
    onchange,
    label,
    placeholder,
    reference = null,
    min,
    max,
    step,
    class: cls = "",
  }: {
    value: number | null;
    onchange: (value: number | undefined) => void;
    /** Accessible name of slider and field. */
    label: string;
    placeholder?: string;
    /** The value the guessed range starts from. */
    reference?: number | null;
    /** A fixed range instead of the guessed one. */
    min?: number;
    max?: number;
    step?: number;
    class?: string;
  } = $props();

  let invalid = $state(false);
  // svelte-ignore state_referenced_locally
  let guessed = $state(floatRange(reference, value));
  const range = $derived(
    min !== undefined && max !== undefined ? { min, max, step: step ?? (max - min) / 100 } : guessed,
  );

  $effect(() => {
    if (value !== null && (value < guessed.min || value > guessed.max)) guessed = floatRange(reference, value);
  });

  function read(text: string) {
    const r = parseValue("float", text);
    invalid = "error" in r;
    if (!("value" in r)) return;
    const n = r.value as number | undefined;
    guessed = floatRange(reference, n ?? null);
    onchange(n);
  }
</script>

<div class="flex items-center gap-2 {cls}">
  <Slider
    class="min-w-16 flex-1"
    min={range.min}
    max={range.max}
    step={range.step}
    value={[Math.min(range.max, Math.max(range.min, value ?? range.min))]}
    onValueChange={(d) => onchange(snap(d.value[0], range.step))}
    aria-label={[label]}
  >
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
    step="any"
    inputmode="decimal"
    class="input w-20 shrink-0 px-1.5 py-0.5 text-right font-mono text-xs no-spin {invalid ? 'border-error-500' : ''}"
    aria-label={label}
    aria-invalid={invalid}
    title={invalid ? m.common_bad_float() : undefined}
    {placeholder}
    value={formatValue(value)}
    onchange={(e) => read(e.currentTarget.value)}
    onkeydown={(e) => e.key === "Enter" && read(e.currentTarget.value)}
  />
</div>
