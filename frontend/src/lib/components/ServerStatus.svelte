<script lang="ts">
  // A notice while anyfield or the MRX gateway is starting (both stop when idle and
  // the next call waits for them): nothing while all is well. Mounted once per page or
  // app; on mount it asks once, which wakes the gateway early.
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import { onMount } from "svelte";
  import { m } from "../../paraglide/messages.js";
  import type { AnyfieldClient } from "../client/anyfield";

  let { client, class: cls = "" }: { client: AnyfieldClient; class?: string } = $props();

  const status = $derived(client.status);
  const text = $derived(
    status.anyfield === "starting"
      ? m.status_anyfield_starting()
      : status.gateway === "starting"
        ? m.status_gateway_starting()
        : null,
  );

  onMount(() => client.status.wake());
</script>

{#if text}
  <span class="badge preset-tonal-warning shrink-0 gap-1 text-xs {cls}" role="status" title={m.status_starting_title()}>
    <LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />
    {text}
  </span>
{/if}
