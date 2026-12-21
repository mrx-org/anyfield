<script lang="ts">
  // A file of the wiki by its kind: note, image or anything else.
  import { icons } from "../../icons";
  import { isImage, isNote } from "../../wiki-paths";

  let { path }: { path: string } = $props();
  const cls = "size-3.5 shrink-0 text-muted";
</script>

{#if isNote(path)}
  <icons.wiki_note class={cls} aria-hidden="true" />
{:else if isImage(path)}
  <icons.wiki_image class={cls} aria-hidden="true" />
{:else}
  <icons.wiki_file class={cls} aria-hidden="true" />
{/if}
