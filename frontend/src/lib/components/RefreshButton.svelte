<script lang="ts">
  // Shows that what a tool lists comes from the cache and how old it is, and loads it
  // again on a click (past every cache). While it loads (also by itself, in the
  // background) it is greyed and turns, and can still be clicked. Bound to one or
  // more resources (e.g. the sources and the files of the open source).
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import { m } from "../../paraglide/messages.js";
  import { formatAge } from "../i18n.svelte";
  import type { Refreshable } from "../state/resource.svelte";

  let { resources, icon = false }: { resources: (Refreshable | null | undefined)[]; /** Icon only. */ icon?: boolean } = $props();

  const shown = $derived(resources.filter((r): r is Refreshable => !!r));
  const refreshing = $derived(shown.some((r) => r.refreshing));
  const error = $derived(shown.find((r) => r.error)?.error ?? null);
  const oldest = $derived(
    shown.reduce<number | null>((t, r) => (r.fetchedAt === null ? t : t === null ? r.fetchedAt : Math.min(t, r.fetchedAt)), null),
  );
  const title = $derived(
    error ? m.cache_failed({ error }) : oldest !== null ? m.cache_as_of({ age: formatAge(oldest) }) : m.cache_refresh(),
  );

  function refresh() {
    for (const r of shown) void r.refresh(true);
  }
</script>

{#if icon}
  <!-- A span, so it can sit inside another button (a tab) without nesting buttons.
       The tab itself is the keyboard control; this only refreshes on click. -->
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <span
    class="inline-flex size-5 shrink-0 items-center justify-center rounded-base hover:bg-surface-400/20 {refreshing ? 'opacity-60' : ''} {error ? 'text-error-500' : ''}"
    {title}
    onclick={(e) => {
      e.stopPropagation();
      refresh();
    }}
  >
    <RefreshCw class="size-3.5 {refreshing ? 'animate-spin' : ''}" aria-hidden="true" />
  </span>
{:else}
  <button
    type="button"
    class="btn btn-sm preset-tonal shrink-0 text-xs {refreshing ? 'opacity-60' : ''} {error ? 'text-error-500' : ''}"
    {title}
    aria-busy={refreshing}
    onclick={refresh}
  >
    <RefreshCw class="size-4 {refreshing ? 'animate-spin' : ''}" aria-hidden="true" />
    {refreshing ? m.cache_updating() : m.cache_refresh()}
  </button>
{/if}
