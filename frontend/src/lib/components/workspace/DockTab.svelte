<script lang="ts">
  // A tab of the workspace (dockview's tab renderer, Workspace.svelte): the tool's
  // Lucide icon and name in the UI's language, as on the "add tool" buttons, and a
  // close button. Which tab is active, the underline and when the close button shows
  // are styled in Workspace.svelte on dockview's tab classes.
  import X from "@lucide/svelte/icons/x";
  import { m } from "../../../paraglide/messages.js";
  import { i18n } from "../../i18n.svelte";
  import { TOOLS } from "../../tools";

  let { tool, onclose }: { tool: string; onclose: () => void } = $props();

  const def = $derived(TOOLS[tool]);
  // Messages read the locale when called: depend on it so a new language renames the tab
  const label = $derived((i18n.locale, def?.label() ?? tool));
</script>

<div class="flex h-full items-center gap-1.5 text-xs" title={tool}>
  {#if def}<def.icon class="size-3.5 shrink-0" aria-hidden="true" />{/if}
  <span class="truncate">{label}</span>
  <button
    type="button"
    class="anyfield-tab-close btn-icon size-5 shrink-0 p-0 text-muted hover:preset-tonal"
    aria-label={m.common_close()}
    title={m.common_close()}
    onpointerdown={(e) => e.stopPropagation()}
    onclick={(e) => {
      e.stopPropagation();
      onclose();
    }}
  >
    <X class="size-3" aria-hidden="true" />
  </button>
</div>
