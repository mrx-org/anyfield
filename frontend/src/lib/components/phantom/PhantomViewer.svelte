<script lang="ts">
  // A phantom's display maps in the viewer core (VolumeViewer), with the property to
  // pick above the view. The other props go to the core (layout, plane, FOV box).
  import type { ComponentProps } from "svelte";
  import { mapsVolume } from "../../state/maps.svelte";
  import type { PhantomMaps } from "../../types";
  import PropertySelect from "../viewer/PropertySelect.svelte";
  import VolumeViewer from "../viewer/VolumeViewer.svelte";

  let {
    maps,
    loading = false,
    property,
    onproperty,
    plane = $bindable("tra"),
    ...rest
  }: {
    /** The maps to show; null: none (yet). */
    maps: PhantomMaps | null;
    /** New maps are on their way: the old ones stay until they are there. */
    loading?: boolean;
    /** Key of the property shown; a phantom without it shows its first map (PD). */
    property: string;
    /** The user picked another property. */
    onproperty: (key: string) => void;
  } & Omit<ComponentProps<typeof VolumeViewer>, "volume" | "controls"> = $props();

  // While new maps are prepared the old volume stays
  let volume = $state.raw<ReturnType<typeof mapsVolume>>(null);
  $effect(() => {
    if (!loading) volume = mapsVolume(maps, property);
  });
</script>

<VolumeViewer {volume} bind:plane {...rest}>
  {#snippet controls()}
    <PropertySelect properties={maps?.properties ?? []} {property} {onproperty} />
  {/snippet}
</VolumeViewer>
