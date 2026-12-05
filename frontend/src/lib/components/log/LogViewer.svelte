<script lang="ts">
  // The log viewer: what happens in the session, newest first, for debugging. Every
  // tool call made for it (by the user in anyfield or by an AI) with what it changed,
  // how long it took, the gateway calls it made and its error; and events the UI
  // reported (log_event). A call that went on to the MRX gateway is marked (cloud, in
  // the secondary colour). Live: polls with the cursor of the last answer. A click on
  // an entry shows its details; "go to state" moves this session to the state a call
  // led to (not for patch_state). Only with a session.
  import Bot from "@lucide/svelte/icons/bot";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import Cloud from "@lucide/svelte/icons/cloud";
  import CircleAlert from "@lucide/svelte/icons/circle-alert";
  import Copy from "@lucide/svelte/icons/copy";
  import History from "@lucide/svelte/icons/history";
  import Info from "@lucide/svelte/icons/info";
  import MousePointerClick from "@lucide/svelte/icons/mouse-pointer-click";
  import Pause from "@lucide/svelte/icons/pause";
  import Play from "@lucide/svelte/icons/play";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import Zap from "@lucide/svelte/icons/zap";
  import { onDestroy } from "svelte";
  import { m } from "../../../paraglide/messages.js";
  import { actorName } from "../../history";
  import { formatNumber, formatTime } from "../../i18n.svelte";
  import { activity } from "../../state/activity.svelte";
  import { byAi, gatewayCalls, gotoNode, isError, matchesText, mergeEntries, title } from "../../log";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";
  import type { LogEntry } from "../../types";

  let { sel }: { sel: Selection } = $props();

  const POLL_MS = 1500;
  const PAGE = 200;

  let entries = $state<LogEntry[]>([]);
  let cursor = $state<string | null>(null);
  let older = $state<number | null>(null);
  let loaded = $state(false);
  let error = $state<string | null>(null);
  let live = $state(true);
  let allSessions = $state(false);
  let errorsOnly = $state(false);
  let query = $state("");
  let open = $state<string | null>(null);
  let sessions = $state(new Map<string, { name: string; color: string }>());

  const key = $derived(sel.sessionKey);
  const shown = $derived(entries.filter((e) => matchesText(e, query)).reverse());
  // A new load (filters changed) drops answers of the one before
  let generation = 0;
  let busy = false;

  const filters = () => ({ all_sessions: allSessions, errors_only: errorsOnly });

  async function reload() {
    if (!key) return;
    const gen = ++generation;
    try {
      const r = await sel.client.getSessionLog(key, { ...filters(), limit: PAGE });
      if (gen !== generation) return;
      entries = r.entries;
      cursor = r.cursor;
      older = r.older;
      error = null;
    } catch (e) {
      if (gen === generation) error = message(e);
    } finally {
      if (gen === generation) loaded = true;
    }
  }

  async function poll() {
    if (!key || !live || busy || !cursor || document.visibilityState === "hidden") return;
    const gen = generation;
    busy = true;
    try {
      const r = await sel.client.getSessionLog(key, { ...filters(), cursor });
      if (gen !== generation) return;
      entries = mergeEntries(entries, r.entries);
      cursor = r.cursor ?? cursor;
      error = null;
    } catch (e) {
      if (gen === generation) error = message(e);
    } finally {
      busy = false;
    }
  }

  async function loadOlder() {
    if (!key || older === null) return;
    const gen = generation;
    try {
      const r = await sel.client.getSessionLog(key, { ...filters(), before: older, limit: PAGE });
      if (gen !== generation) return;
      entries = mergeEntries(r.entries, entries, Infinity);
      older = r.older;
    } catch (e) {
      error = message(e);
    }
  }

  // Anew when the session or a filter on the server's side changes
  $effect(() => {
    void key;
    void allSessions;
    void errorsOnly;
    loaded = false;
    void reload();
  });
  // Not while the page is asleep (activity)
  onDestroy(activity.poll(poll, () => POLL_MS, { immediate: false }));

  // Names and colours of the project's sessions, when entries of several are shown
  $effect(() => {
    if (!key || !allSessions) return;
    sel.client.listSessions(key).then(
      (p) => (sessions = new Map(p.sessions.map((s) => [s.key, { name: s.name, color: s.color }]))),
      () => {},
    );
  });

  async function goto(node: string) {
    if (!key) return;
    try {
      sel.accept?.(await sel.client.gotoState(key, node));
    } catch (e) {
      error = message(e);
    }
  }

  async function copy(e: LogEntry) {
    try {
      await navigator.clipboard.writeText(JSON.stringify(e, null, 2));
      toaster.success({ title: m.common_copied() });
    } catch (err) {
      toaster.error({ title: m.common_not_copied(), description: message(err) });
    }
  }

  const time = (t: number) => formatTime(new Date(t * 1000));
  const json = (v: unknown) => JSON.stringify(v, null, 2);
  const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
</script>

<div class="flex h-full min-h-0 flex-col gap-2 p-2 text-sm text-text">
  <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
    <button
      type="button"
      class="btn btn-sm {live ? 'preset-tonal-primary' : 'preset-tonal'}"
      title={live ? m.log_pause() : m.log_resume()}
      onclick={() => (live = !live)}
    >
      {#if live}<Pause class="size-4" aria-hidden="true" />{:else}<Play class="size-4" aria-hidden="true" />{/if}
      {m.log_live()}
    </button>
    <label class="flex items-center gap-1">
      <input type="checkbox" class="checkbox" bind:checked={allSessions} />
      {m.log_all_sessions()}
    </label>
    <label class="flex items-center gap-1">
      <input type="checkbox" class="checkbox" bind:checked={errorsOnly} />
      {m.log_errors_only()}
    </label>
    <input class="input min-w-0 flex-1 py-0.5 text-xs" type="search" placeholder={m.log_search()} bind:value={query} />
  </div>

  {#if error}<p class="text-xs text-error-500">{error}</p>{/if}

  {#if !key}
    <p class="text-xs text-muted">{m.workspace_needs_session({ tool: "log_viewer" })}</p>
  {:else if !loaded}
    <p class="text-xs text-muted">{m.log_loading()}</p>
  {:else if !shown.length}
    <p class="text-xs text-muted">{m.log_empty()}</p>
  {:else}
    <ol class="min-h-0 flex-1 overflow-auto font-mono text-xs">
      {#each shown as e (e.id)}
        {@const expanded = open === e.id}
        {@const failed = isError(e)}
        {@const session = allSessions ? sessions.get(e.session) : undefined}
        {@const node = gotoNode(e)}
        {@const viaGateway = gatewayCalls(e)}
        <li class="border-b border-border/50">
          <button
            type="button"
            class="flex w-full items-center gap-2 rounded px-1 py-0.5 text-left hover:preset-tonal {failed ? 'text-error-500' : ''}"
            aria-expanded={expanded}
            onclick={() => (open = expanded ? null : e.id)}
          >
            {#if expanded}<ChevronDown class="size-3 shrink-0" aria-hidden="true" />{:else}<ChevronRight class="size-3 shrink-0" aria-hidden="true" />{/if}
            <span class="shrink-0 text-muted">{time(e.time)}</span>
            {#if e.kind === "event"}
              {#if e.event === "error"}<CircleAlert class="size-3.5 shrink-0" aria-label={m.log_event_error()} />
              {:else if e.event === "warning"}<TriangleAlert class="size-3.5 shrink-0 text-warning-500" aria-label={m.log_event_warning()} />
              {:else if e.event === "action"}<Zap class="size-3.5 shrink-0 text-muted" aria-label={m.log_event_action()} />
              {:else}<Info class="size-3.5 shrink-0 text-muted" aria-label={m.log_event_info()} />{/if}
            {:else if byAi(e)}
              <Bot class="size-3.5 shrink-0 text-primary-500" aria-label={m.log_by_ai()} />
            {:else}
              <MousePointerClick class="size-3.5 shrink-0 text-muted" aria-label={m.log_by_ui()} />
            {/if}
            {#if allSessions}
              <span class="size-2.5 shrink-0 rounded-full" style="background: {session?.color ?? 'transparent'}" title={session?.name ?? e.session}></span>
            {/if}
            <span class="min-w-0 shrink truncate font-semibold {viaGateway && !failed ? 'text-secondary-600-400' : ''}" title={title(e)}>{title(e)}</span>
            {#if viaGateway}
              <Cloud
                class="size-3.5 shrink-0 {failed ? '' : 'text-secondary-600-400'}"
                aria-label={m.log_via_gateway({ count: formatNumber(viaGateway) })}
              />
            {/if}
            {#if e.kind === "call" && e.error}<CircleAlert class="size-3.5 shrink-0 text-error-500" aria-label={m.log_error()} />{/if}
            {#if (e.count ?? 1) > 1}<span class="badge preset-tonal shrink-0 px-1 py-0 text-[10px]">{m.log_count({ count: formatNumber(e.count ?? 1) })}</span>{/if}
            <span class="min-w-0 flex-1 truncate text-muted" title={(e.change ?? []).join(", ")}>{(e.change ?? []).join(", ")}</span>
            <span class="shrink-0 truncate text-muted" style="max-width: 9rem" title={e.actor}>{e.app ?? actorName(e.actor)}</span>
            {#if e.ms !== undefined}<span class="min-w-16 shrink-0 text-right whitespace-nowrap text-muted">{m.log_ms({ ms: formatNumber(e.ms) })}</span>{/if}
          </button>
          {#if expanded}
            <div class="flex flex-col gap-2 py-1 pr-1 pl-6">
              <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-muted">
                <span title={e.actor}>{e.actor}</span>
                {#if e.instance}<span>#{e.instance}</span>{/if}
                {#if session}<span>{session.name}</span>{/if}
                {#if e.end && e.end !== e.time}<span>{time(e.time)} – {time(e.end)}</span>{/if}
                {#if e.rev !== undefined}<span>rev {e.rev}</span>{/if}
                <span class="flex-1"></span>
                {#if node}
                  <button type="button" class="btn btn-sm preset-tonal" title={m.log_goto()} onclick={() => goto(node)}>
                    <History class="size-3.5" aria-hidden="true" />{node.slice(0, 7)}
                  </button>
                {/if}
                <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" title={m.log_copy()} aria-label={m.log_copy()} onclick={() => copy(e)}>
                  <Copy class="size-3.5" aria-hidden="true" />
                </button>
              </div>
              {#if e.error}
                <section>
                  <h4 class="font-semibold text-error-500">{m.log_error()}</h4>
                  <pre class="overflow-x-auto whitespace-pre-wrap text-error-500">{e.error}</pre>
                  {#if e.stack}<pre class="max-h-60 overflow-auto text-[10px] whitespace-pre text-muted">{e.stack}</pre>{/if}
                </section>
              {/if}
              {#if e.new_session}<p>{m.log_new_session()}: {e.new_session}</p>{/if}
              {#if e.args && Object.keys(e.args).length}
                <section>
                  <h4 class="font-semibold">{m.log_args()}</h4>
                  <pre class="max-h-60 overflow-auto whitespace-pre-wrap">{json(e.args)}</pre>
                </section>
              {/if}
              {#if e.detail !== undefined}
                <section>
                  <h4 class="font-semibold">{m.log_detail()}</h4>
                  <pre class="max-h-60 overflow-auto whitespace-pre-wrap">{typeof e.detail === "string" ? e.detail : json(e.detail)}</pre>
                </section>
              {/if}
              {#if e.gateway?.length}
                <section>
                  <h4 class="font-semibold">{m.log_gateway()}</h4>
                  <ul>
                    {#each e.gateway as g, i (i)}
                      <li class="flex gap-2 {g.error ? 'text-error-500' : ''}">
                        <span class="shrink-0">{g.tool}</span>
                        <span class="min-w-0 flex-1 truncate text-muted" title={json(g.args)}>{JSON.stringify(g.args)}</span>
                        <span class="shrink-0 whitespace-nowrap text-muted">{m.log_ms({ ms: formatNumber(g.ms) })}</span>
                      </li>
                      {#if g.error}<li class="pl-4 whitespace-pre-wrap text-error-500">{g.error}</li>{/if}
                    {/each}
                    {#if e.gateway_more}<li class="text-muted">{m.log_gateway_more({ count: formatNumber(e.gateway_more) })}</li>{/if}
                  </ul>
                </section>
              {/if}
            </div>
          {/if}
        </li>
      {/each}
    </ol>
  {/if}
  {#if loaded && older !== null}
    <button type="button" class="btn btn-sm preset-tonal self-start" onclick={loadOlder}>{m.log_older()}</button>
  {/if}
  <p class="text-[10px] text-muted">{m.log_hint()}</p>
</div>
