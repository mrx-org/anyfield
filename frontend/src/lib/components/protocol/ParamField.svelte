<script lang="ts">
  // The input of one sequence parameter in the protocol: an integer between minus and
  // plus (held down, they repeat after a delay, like a key), a float as slider (range guessed from the default, lib/params.ts
  // floatRange, and set anew by a typed value) with a field to type it, a bool as checkbox, a string as text, a list
  // as one field per entry (as text with commas if it has no default to count them
  // by). Text that is no value of the type is marked and not sent. `onchange` gets
  // the new value, undefined for an emptied field (back to the default).
  import Minus from "@lucide/svelte/icons/minus";
  import Plus from "@lucide/svelte/icons/plus";
  import { Slider } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import { floatRange, formatValue, parseValue, snap, type ParamInput } from "../../params";
  import type { SequenceParam } from "../../types";

  let {
    param,
    input,
    value,
    onchange,
  }: { param: SequenceParam; input: ParamInput; value: unknown; onchange: (value: unknown) => void } = $props();

  /** What the field with this key holds is no value of its type. */
  let invalid = $state<Record<string, ParamInput>>({});

  const field = "input px-1.5 py-0.5 font-mono text-xs";
  // Numbers without the browser's spin buttons: minus and plus do that
  const noSpin = "[appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none";
  const num = $derived(typeof value === "number" ? value : null);
  const def = $derived(typeof param.default === "number" ? param.default : null);
  /** The slider's range: from the default, set anew only by a typed value (dragging keeps it). */
  // svelte-ignore state_referenced_locally
  let range = $state(floatRange(def, num));
  // A value from elsewhere (the AI, another view) outside the range widens it
  $effect(() => {
    if (num !== null && (num < range.min || num > range.max)) range = floatRange(def, num);
  });
  const items = $derived(Array.isArray(value) ? (value as number[]) : Array.isArray(param.default) ? (param.default as number[]) : null);

  /** Read a field's text as `kind`; a valid value goes to `send`. */
  function read(key: string, kind: ParamInput, text: string, send: (v: unknown) => void) {
    const r = parseValue(kind, text);
    if ("error" in r) {
      invalid = { ...invalid, [key]: r.error };
      return;
    }
    const { [key]: _, ...rest } = invalid;
    invalid = rest;
    send(r.value);
  }

  /** Holding minus or plus: one step at once, then repeated after a delay, like a held key. */
  const HOLD_DELAY_MS = 400;
  const HOLD_EVERY_MS = 60;
  let holdTimer: ReturnType<typeof setTimeout> | undefined;

  function startHold(e: PointerEvent, dir: 1 | -1) {
    if (e.button !== 0) return;
    e.preventDefault();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    let n = (num ?? 0) + dir;
    onchange(n);
    const tick = () => {
      n += dir;
      onchange(n);
      holdTimer = setTimeout(tick, HOLD_EVERY_MS);
    };
    holdTimer = setTimeout(tick, HOLD_DELAY_MS);
  }

  function stopHold() {
    clearTimeout(holdTimer);
    holdTimer = undefined;
  }

  $effect(() => stopHold);

  function typed(v: unknown) {
    range = floatRange(def, typeof v === "number" ? v : null);
    onchange(v);
  }

  function setItem(i: number, v: unknown) {
    if (v === undefined || !items) return;
    onchange(items.map((x, j) => (j === i ? v : x)));
  }

  const hint = (kind: ParamInput) =>
    kind === "int"
      ? m.protocol_bad_int()
      : kind === "float"
        ? m.protocol_bad_float()
        : kind === "ints"
          ? m.protocol_bad_ints()
          : m.protocol_bad_floats();
  const mark = (key: string) => (invalid[key] ? "border-error-500" : "");
  const placeholder = $derived(param.default == null ? m.protocol_required() : formatValue(param.default));
</script>

{#snippet text(key: string, kind: ParamInput, shown: unknown, send: (v: unknown) => void, cls: string, label: string)}
  <input
    type={kind === "int" || kind === "float" ? "number" : "text"}
    step={kind === "int" ? 1 : "any"}
    inputmode={kind === "str" ? undefined : "decimal"}
    class="{field} {cls} {mark(key)}"
    aria-label={label}
    aria-invalid={!!invalid[key]}
    title={invalid[key] ? hint(invalid[key]) : undefined}
    placeholder={key === "value" ? placeholder : undefined}
    value={formatValue(shown)}
    onchange={(e) => read(key, kind, e.currentTarget.value, send)}
    onkeydown={(e) => e.key === "Enter" && read(key, kind, e.currentTarget.value, send)}
  />
{/snippet}

{#if input === "bool"}
  <input type="checkbox" class="checkbox" aria-label={param.name} checked={!!value} onchange={(e) => onchange(e.currentTarget.checked)} />
{:else if input === "int"}
  <div class="field-group grid-cols-[auto_minmax(3rem,1fr)_auto]">
    <button
      type="button"
      class="btn-icon h-full w-7 touch-none p-0 select-none preset-tonal"
      aria-label={m.protocol_decrease()}
      onpointerdown={(e) => startHold(e, -1)}
      onpointerup={stopHold}
      onpointercancel={stopHold}
      onlostpointercapture={stopHold}
      onclick={(e) => e.detail === 0 && onchange((num ?? 0) - 1)}
    >
      <Minus class="size-3.5" aria-hidden="true" />
    </button>
    {@render text("value", "int", value, onchange, `text-center ${noSpin}`, param.name)}
    <button
      type="button"
      class="btn-icon h-full w-7 touch-none p-0 select-none preset-tonal"
      aria-label={m.protocol_increase()}
      onpointerdown={(e) => startHold(e, 1)}
      onpointerup={stopHold}
      onpointercancel={stopHold}
      onlostpointercapture={stopHold}
      onclick={(e) => e.detail === 0 && onchange((num ?? 0) + 1)}
    >
      <Plus class="size-3.5" aria-hidden="true" />
    </button>
  </div>
{:else if input === "float"}
  <div class="flex items-center gap-2">
    <Slider
      class="min-w-16 flex-1"
      min={range.min}
      max={range.max}
      step={range.step}
      value={[Math.min(range.max, Math.max(range.min, num ?? range.min))]}
      onValueChange={(d) => onchange(snap(d.value[0], range.step))}
      aria-label={[param.name]}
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
    {@render text("value", "float", value, typed, `w-20 shrink-0 text-right ${noSpin}`, param.name)}
  </div>
{:else if (input === "ints" || input === "floats") && items}
  <div class="flex flex-wrap gap-1">
    {#each items as item, i (i)}
      {@render text(
        String(i),
        input === "ints" ? "int" : "float",
        item,
        (v) => setItem(i, v),
        `w-16 text-right ${noSpin}`,
        `${param.name}[${i}]`,
      )}
    {/each}
  </div>
{:else}
  {@render text("value", input, value, onchange, "w-full", param.name)}
{/if}
