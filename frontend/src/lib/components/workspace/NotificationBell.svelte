<script lang="ts">
  // The workspace's bell: every notice of the page so far (lib/notifications), newest
  // first, in a dropdown. A badge counts those that came since it was last opened.
  import Bell from "@lucide/svelte/icons/bell";
  import CircleAlert from "@lucide/svelte/icons/circle-alert";
  import CircleCheck from "@lucide/svelte/icons/circle-check";
  import Info from "@lucide/svelte/icons/info";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import { Popover, Portal } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import { formatNumber, formatTime } from "../../i18n.svelte";
  import { notifications, type NoticeKind } from "../../notifications.svelte";

  let open = $state(false);
  const ICON = { success: CircleCheck, error: CircleAlert, warning: TriangleAlert, info: Info, loading: Info };
  const COLOR: Record<NoticeKind, string> = {
    success: "text-success-500",
    error: "text-error-500",
    warning: "text-warning-500",
    info: "text-muted",
    loading: "text-muted",
  };

  // Open, every notice is seen, also one that comes meanwhile
  $effect(() => {
    if (open && notifications.unread) notifications.read();
  });
</script>

<Popover {open} onOpenChange={(e) => (open = e.open)} positioning={{ placement: "bottom-end" }}>
  <Popover.Trigger
    class="btn-icon btn-icon-sm hover:preset-tonal relative"
    aria-label={notifications.unread ? m.workspace_notifications_unread({ count: formatNumber(notifications.unread) }) : m.workspace_notifications()}
    title={m.workspace_notifications()}
  >
    <Bell class="size-4" aria-hidden="true" />
    {#if notifications.unread}
      <span
        class="badge-icon preset-filled-error-500 absolute -top-1 -right-1 size-4 text-[10px] leading-none"
        aria-hidden="true">{notifications.unread > 9 ? "9+" : notifications.unread}</span
      >
    {/if}
  </Popover.Trigger>
  <Portal>
    <Popover.Positioner>
      <Popover.Content class="card flex max-h-96 w-80 flex-col border border-border bg-surface-100-900 p-1 text-xs shadow-overlay">
        <Popover.Title class="px-2 py-1 font-semibold">{m.workspace_notifications()}</Popover.Title>
        {#if notifications.list.length}
          <ol class="min-h-0 overflow-y-auto">
            {#each notifications.list as n (n.id)}
              {@const Icon = ICON[n.kind]}
              <li class="flex gap-2 rounded px-2 py-1.5 hover:bg-surface-200-800">
                <Icon class="mt-0.5 size-3.5 shrink-0 {COLOR[n.kind]}" aria-hidden="true" />
                <div class="flex min-w-0 flex-1 flex-col">
                  <span class="font-medium break-words">{n.title}</span>
                  {#if n.description}<span class="break-words whitespace-pre-wrap text-muted">{n.description}</span>{/if}
                </div>
                <span class="shrink-0 text-muted">{formatTime(new Date(n.time))}</span>
              </li>
            {/each}
          </ol>
        {:else}
          <p class="px-2 py-1 text-muted">{m.workspace_no_notifications()}</p>
        {/if}
      </Popover.Content>
    </Popover.Positioner>
  </Portal>
</Popover>
