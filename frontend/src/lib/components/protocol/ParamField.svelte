<script lang="ts">
  // The input of one sequence parameter in the protocol: an integer as NumberInput
  // (minus and plus), a float as SliderInput (range guessed from the default), a
  // bool as checkbox, a string as text, a list as one field per entry (as text with
  // commas if it has no default to count them by). Text that is no value of the type
  // is marked and not sent. `onchange` gets the new value, undefined for an emptied
  // field (back to the default).
  import { m } from "../../../paraglide/messages.js";
  import { formatValue, parseValue, type ParamInput } from "../../params";
  import type { SequenceParam } from "../../types";
  import NumberInput from "../NumberInput.svelte";
  import SliderInput from "../SliderInput.svelte";

  let {
    param,
    input,
    value,
    onchange,
  }: { param: SequenceParam; input: ParamInput; value: unknown; onchange: (value: unknown) => void } = $props();

  /** What the field with this key holds is no value of its type. */
  let invalid = $state<Record<string, ParamInput>>({});

  const num = $derived(typeof value === "number" ? value : null);
  const items = $derived(Array.isArray(value) ? (value as number[]) : Array.isArray(param.default) ? (param.default as number[]) : null);
  const placeholder = $derived(param.default == null ? m.protocol_required() : formatValue(param.default));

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

  function setItem(i: number, v: unknown) {
    if (v === undefined || !items) return;
    onchange(items.map((x, j) => (j === i ? v : x)));
  }

  const hint = (kind: ParamInput) =>
    kind === "int"
      ? m.common_bad_int()
      : kind === "float"
        ? m.common_bad_float()
        : kind === "ints"
          ? m.protocol_bad_ints()
          : m.protocol_bad_floats();
</script>

{#snippet text(key: string, kind: ParamInput, shown: unknown, send: (v: unknown) => void, cls: string, label: string)}
  <input
    type={kind === "int" || kind === "float" ? "number" : "text"}
    step={kind === "int" ? 1 : "any"}
    inputmode={kind === "str" ? undefined : "decimal"}
    class="input px-1.5 py-0.5 font-mono text-xs {cls} {invalid[key] ? 'border-error-500' : ''}"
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
  <NumberInput value={num} {onchange} label={param.name} {placeholder} />
{:else if input === "float"}
  <SliderInput
    value={num}
    {onchange}
    label={param.name}
    {placeholder}
    reference={typeof param.default === "number" ? param.default : null}
  />
{:else if (input === "ints" || input === "floats") && items}
  <div class="flex flex-wrap gap-1">
    {#each items as item, i (i)}
      {@render text(String(i), input === "ints" ? "int" : "float", item, (v) => setItem(i, v), "w-16 text-right no-spin", `${param.name}[${i}]`)}
    {/each}
  </div>
{:else}
  {@render text("value", input, value, onchange, "w-full", param.name)}
{/if}
