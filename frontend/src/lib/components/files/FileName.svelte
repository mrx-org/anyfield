<script lang="ts">
  // A file's name. In a chat without a session a button: a click marks the file for
  // the model, again unmarks it (lib/chat-files: the model context, no message), as in
  // the file list. Elsewhere plain text.
  import { m } from "../../../paraglide/messages.js";
  import { chatFiles } from "../../chat-files.svelte";
  import type { Selection } from "../../state/selection";

  let { sel, name, sha256 }: { sel: Selection; name: string; sha256: string } = $props();

  const label = $derived(name || sha256.slice(0, 12));
  const marked = $derived(chatFiles.marked === sha256);
</script>

{#if chatFiles.marks(sel)}
  <button
    type="button"
    class="btn btn-sm max-w-full justify-start {marked ? 'preset-tonal-primary' : 'hover:preset-tonal'}"
    title={m.files_mark()}
    aria-pressed={marked}
    onclick={() => chatFiles.toggle(sel, { name, sha256 })}
  >
    <span class="truncate">{label}</span>
  </button>
{:else}
  <span class="block truncate">{label}</span>
{/if}
