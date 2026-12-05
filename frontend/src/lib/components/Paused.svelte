<script lang="ts">
  // Over everything while the page is asleep (no input for a minute, `activity`):
  // the live updates are paused so the server can stop when idle. The next input
  // (moving the pointer over it, a click, a key) wakes the page and removes it.
  // Mounted once per page or app; shown only where something polls (a session).
  import Moon from "@lucide/svelte/icons/moon";
  import { m } from "../../paraglide/messages.js";
  import { activity } from "../state/activity.svelte";
</script>

{#if activity.asleep && activity.watching}
  <div
    class="fixed inset-0 z-[calc(var(--z-popup)+1)] flex items-center justify-center bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50"
    role="status"
    title={m.paused_hint()}
  >
    <span class="card flex items-center gap-2 border border-border bg-bg px-3 py-1.5 text-sm shadow-xl">
      <Moon class="size-4 text-muted" aria-hidden="true" />
      {m.paused_label()}
    </span>
  </div>
{/if}
