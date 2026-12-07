<script lang="ts">
  // The property a phantom viewer shows (PD, T1, ...; state field `view.property`, the
  // same in all viewers, so it comes in and goes out through `onproperty`). A phantom
  // without the chosen property shows its first one.
  import { m } from "../../../paraglide/messages.js";

  let {
    properties,
    property,
    onproperty,
  }: {
    /** What the phantom has; empty: nothing loaded yet. */
    properties: { key: string; label: string }[];
    property: string;
    onproperty: (key: string) => void;
  } = $props();

  const shown = $derived(properties.find((p) => p.key === property)?.key ?? properties[0]?.key ?? "");
</script>

<select
  class="select min-w-0 flex-1 text-xs"
  aria-label={m.viewer_property()}
  value={shown}
  disabled={!properties.length}
  onchange={(e) => onproperty(e.currentTarget.value)}
>
  {#each properties as p (p.key)}<option value={p.key}>{p.label}</option>{/each}
</select>
