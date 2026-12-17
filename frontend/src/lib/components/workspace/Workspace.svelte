<script lang="ts">
  // The workspace: several tools in panels (dockview). The arrangement belongs to
  // the logged-in user and this session (`get_layout` / `set_layout`), not to the
  // session state, so undo does not move panels. Null: DEFAULT_LAYOUT. Dragging
  // tabs, splitting, resizing and closing change it, sent once the user has let go;
  // a layout changed elsewhere (by the AI, on another device) is shown here. Without a
  // session it lives with the host (`layout` in, `onlayout` out), so rebuilding this
  // component (e.g. for a new language) keeps it. All panels hang on the same Selection. Narrow
  // (phone), the panels are tabs one after the other; the layout stays as it is.
  import { m } from "../../../paraglide/messages.js";
  import { Dialog, Menu, Portal, Tabs } from "@skeletonlabs/skeleton-svelte";
  import {
    createDockview,
    type DockviewApi,
    type GroupPanelPartInitParameters,
    type IContentRenderer,
    type ITabRenderer,
    type TabPartInitParameters,
  } from "dockview";
  import "dockview/dist/styles/dockview.css";
  import { mount, onDestroy, onMount, unmount } from "svelte";
  import Check from "@lucide/svelte/icons/check";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import LogOut from "@lucide/svelte/icons/log-out";
  import Maximize2 from "@lucide/svelte/icons/maximize-2";
  import Minimize2 from "@lucide/svelte/icons/minimize-2";
  import Plus from "@lucide/svelte/icons/plus";
  import User from "@lucide/svelte/icons/user";
  import X from "@lucide/svelte/icons/x";
  import {
    DEFAULT_LAYOUT,
    ensureIds,
    fromDockview,
    newPanelId,
    normalize,
    panelsOf,
    sameLayout,
    toDockview,
    withPanel,
  } from "../../layout";
  import { LoginRedirect } from "../../client/mcp-http";
  import { setWorkspace } from "../../client/transport";
  import { RECO_TOOL } from "../../measure";
  import Home from "../home/Home.svelte";
  import { activity } from "../../state/activity.svelte";
  import { LocalSelection } from "../../state/local.svelte";
  import type { Selection } from "../../state/selection";
  import { TOOLS } from "../../tools";
  import type { Layout, ProjectSummary } from "../../types";
  import DockTab from "./DockTab.svelte";
  import NotificationBell from "./NotificationBell.svelte";

  let {
    sel,
    layout: initial = null,
    onlayout,
    onlogout,
    onhome,
  }: {
    sel: Selection;
    /** Without a session: the arrangement to show (with one, the stored one is shown). */
    layout?: Layout | null;
    /** Without a session: the arrangement after each change by the user. */
    onlayout?: (layout: Layout | null) => void;
    onlogout?: () => void;
    onhome?: () => void;
  } = $props();

  /** Stored arrangement. Null: the default. Unset until the first read, so dockview
   * does not flash the default and then swap. */
  let remote = $state<Layout | null>(null);
  let ready = $state(false);
  let layoutError = $state<string | null>(null);
  /** Bumped on every local save, so a poll that started earlier cannot overwrite it. */
  let epoch = 0;
  let writing = false;
  const layout = $derived<Layout | null>(ready ? (remote ?? DEFAULT_LAYOUT) : null);
  let showHome = $state(false);
  // Home lists projects on its own selection. Opening one uses the workspace's navigate.
  // svelte-ignore state_referenced_locally
  const homeSel = new LocalSelection(sel.client);
  const addable = $derived(Object.entries(TOOLS).filter(([, t]) => !t.needsSession || sel.sessionKey));
  /** Tools that belong together share a submenu. Everything else stays one click away. */
  const GROUP_AT: Record<string, "scanner" | "session"> = {
    scanner: "scanner",
    scanner_config: "scanner",
    history: "session",
    state: "session",
    log_viewer: "session",
  };
  const groupLabel = {
    scanner: () => m.workspace_group_scanner(),
    session: () => m.workspace_group_session(),
  };
  const menuEntries = $derived.by(() => {
    const names = addable.map(([name]) => name);
    const out: ({ kind: "tool"; name: string } | { kind: "group"; id: "scanner" | "session"; names: string[] })[] = [];
    const seen = new Set<string>();
    for (const name of names) {
      const id = GROUP_AT[name];
      if (!id) {
        out.push({ kind: "tool", name });
        continue;
      }
      if (seen.has(id)) continue;
      seen.add(id);
      const groupNames = names.filter((n) => GROUP_AT[n] === id);
      if (groupNames.length < 2) out.push({ kind: "tool", name: groupNames[0] });
      else out.push({ kind: "group", id, names: groupNames });
    }
    return out;
  });

  let host = $state<HTMLDivElement>();
  let api = $state.raw<DockviewApi | null>(null);
  /** Wide enough for panels side by side; else tabs. */
  let wide = $state(true);
  /** What dockview shows, in our form. */
  let shown: Layout | null = null;
  let applying = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const POLL_MS = 1000;
  const HIDDEN_POLL_MS = 5000;
  // svelte-ignore state_referenced_locally
  let fullscreen = $state(sel.client.transport.fullscreen?.() ?? { available: false, active: false });

  /** A panel's content: the tool's component on the workspace's Selection, with its options. */
  class ToolPanel implements IContentRenderer {
    readonly element = document.createElement("div");
    private instance: Record<string, unknown> | null = null;
    private visibility: { dispose(): void } | null = null;
    private tool: string;
    constructor(tool: string) {
      this.tool = tool;
      this.element.className = "h-full w-full overflow-auto bg-bg text-text";
    }
    init(params: GroupPanelPartInitParameters) {
      // Hidden tabs stay in the document with visibility: hidden (renderer "always"),
      // which a child can undo (Zag's slider thumb sets visibility: visible): also
      // opacity 0, which no child can.
      const show = (visible: boolean) => (this.element.style.opacity = visible ? "" : "0");
      show(params.api.isVisible);
      this.visibility = params.api.onDidVisibilityChange((e) => show(e.isVisible));
      const def = TOOLS[this.tool];
      if (!def || (def.needsSession && !sel.sessionKey)) {
        this.element.className += " p-3 text-xs text-muted";
        this.element.textContent = def ? m.workspace_needs_session({ tool: this.tool }) : m.workspace_unknown_tool({ tool: this.tool });
        return;
      }
      const options = (params.params?.options ?? {}) as Record<string, unknown>;
      this.instance = mount(def.component, { target: this.element, props: { sel, ...options } });
    }
    dispose() {
      this.visibility?.dispose();
      this.visibility = null;
      if (this.instance) void unmount(this.instance);
      this.instance = null;
    }
  }

  /** A panel's tab: icon and name of its tool (the panel's title) and a close button. */
  class ToolTab implements ITabRenderer {
    readonly element = document.createElement("div");
    private instance: Record<string, unknown> | null = null;
    constructor() {
      this.element.className = "h-full";
    }
    init(params: TabPartInitParameters) {
      this.instance = mount(DockTab, { target: this.element, props: { tool: params.title, onclose: () => params.api.close() } });
    }
    dispose() {
      if (this.instance) void unmount(this.instance);
      this.instance = null;
    }
  }

  function starting(value: Layout | null): Layout | null {
    return value ? ensureIds(normalize(value)) : null;
  }

  async function pull() {
    if (timer || writing) return;
    const key = sel.sessionKey;
    if (!key) return;
    const seen = epoch;
    try {
      const r = await sel.client.getLayout(key);
      if (timer || writing || seen !== epoch) return;
      const next = r.layout;
      // A pending send still has the arrangement on screen. Drop it when a newer one arrived,
      // so it cannot write the old one back over the one just read.
      if (!sameLayout(remote ?? DEFAULT_LAYOUT, next ?? DEFAULT_LAYOUT) || (remote === null) !== (next === null)) {
        clearTimeout(timer);
        timer = undefined;
        remote = next;
      }
      layoutError = null;
      ready = true;
    } catch (e) {
      if (seen !== epoch) return;
      layoutError = e instanceof Error ? e.message : String(e);
      if (!ready) {
        remote = null;
        ready = true;
      }
    }
  }

  $effect(() => {
    const go = sel.navigate;
    homeSel.navigate = go
      ? (key) => {
          showHome = false;
          go(key);
        }
      : null;
  });

  /** The project this session belongs to, with its sessions. */
  let here = $state<ProjectSummary | null>(null);
  /** All of the user's projects, when listing them does not send the browser to log in. */
  let projectList = $state<ProjectSummary[] | null>(null);

  function mayListProjects(): boolean {
    const loggedIn = (sel.client.transport as { loggedIn?: boolean }).loggedIn;
    if (typeof loggedIn !== "boolean") return true;
    if (loggedIn) return true;
    const host = location.hostname;
    return host === "localhost" || host === "127.0.0.1" || host === "[::1]";
  }

  async function loadSessions() {
    const key = sel.sessionKey;
    if (!key) return;
    try {
      const project = await sel.client.listSessions(key);
      if (sel.sessionKey === key) here = project;
    } catch (e) {
      if (!(e instanceof LoginRedirect)) layoutError = e instanceof Error ? e.message : String(e);
    }
  }

  async function loadProjects() {
    if (!sel.sessionKey || !mayListProjects()) return;
    try {
      const listed = sel.client.projects();
      if (listed.data === undefined) await listed.refresh(false);
      projectList = listed.data ?? null;
    } catch (e) {
      if (!(e instanceof LoginRedirect)) layoutError = e instanceof Error ? e.message : String(e);
    }
  }

  $effect(() => {
    if (!sel.sessionKey) return;
    void loadSessions();
    void loadProjects();
    return activity.poll(() => loadSessions(), () => 5000);
  });

  const projects = $derived(projectList ?? (here ? [here] : []));
  const currentSession = $derived(here?.sessions.find((s) => s.key === sel.sessionKey) ?? null);

  function openSession(key: string) {
    if (!key || key === sel.sessionKey) return;
    const go = sel.navigate;
    if (go) go(key);
    else {
      const session = here?.sessions.find((s) => s.key === key);
      if (session) location.assign(session.web_url);
    }
  }

  function openProject(id: string) {
    if (!id || id === here?.id) return;
    const project = projects.find((p) => p.id === id);
    const session = project?.sessions[0];
    if (session) openSession(session.key);
  }

  const menuPop = "workspace-menu max-h-80 min-w-40 overflow-y-auto rounded-container border border-surface-300-700 bg-surface-200-800 p-1 shadow-md";
  const menuBtn = "btn btn-sm shrink-0 gap-1 bg-surface-200-800 hover:bg-surface-300-700";

  // With a session: poll the stored layout. Without: the layout this view was opened with.
  $effect(() => {
    const key = sel.sessionKey;
    if (!key) {
      remote = starting(initial ?? null);
      ready = true;
      return;
    }
    ready = false;
    return activity.poll(
      () => pull(),
      () => (typeof document !== "undefined" && document.visibilityState === "hidden" ? HIDDEN_POLL_MS : POLL_MS),
    );
  });

  onMount(() => {
    const media = matchMedia("(min-width: 768px)");
    wide = media.matches;
    const onMedia = () => (wide = media.matches);
    media.addEventListener("change", onMedia);
    const dock = createDockview(host!, {
      createComponent: (o) => new ToolPanel(o.name),
      defaultTabComponent: "tool",
      createTabComponent: () => new ToolTab(),
      theme: { name: "anyfield", className: "dockview-theme-dark anyfield-dock" },
      disableFloatingGroups: true,
      // Hidden tabs stay in the document (visibility: hidden) instead of being removed:
      // components measure themselves when mounted (e.g. Skeleton's slider its thumb,
      // else hidden for good) and found nothing in a panel mounted behind another tab.
      defaultRenderer: "always",
    });
    const sub = dock.onDidLayoutChange(() => {
      if (!applying) schedule();
    });
    api = dock;
    // Tools open other tools here (Transport.openTool)
    const unregister = setWorkspace(open);
    return () => {
      unregister();
      media.removeEventListener("change", onMedia);
      sub.dispose();
      dock.dispose();
    };
  });

  onDestroy(() => clearTimeout(timer));

  // A layout dockview does not show yet: show it
  $effect(() => {
    const l = layout;
    if (!api || !l || !wide || !host) return;
    if (shown && sameLayout(shown, l)) return;
    applying = true;
    try {
      const n = normalize(l);
      if (n.root) api.fromJSON(toDockview(n, host.clientWidth || 800, host.clientHeight || 600, (t) => t));
      else api.clear();
      shown = n;
    } finally {
      applying = false;
    }
  });

  // Dragging a sash fires on every pixel: send when it has settled
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = undefined;
      commit();
    }, 300);
  }

  function commit() {
    if (!api || !layout) return;
    const now = fromDockview(api.toJSON());
    shown = now;
    if (!sameLayout(now, layout)) void save(now);
  }

  async function save(next: Layout | null) {
    const mine = ++epoch;
    remote = next;
    ready = true;
    const key = sel.sessionKey;
    if (!key) {
      onlayout?.(next);
      return;
    }
    writing = true;
    try {
      const r = await sel.client.setLayout(key, next);
      if (mine !== epoch) return;
      remote = r.layout;
      layoutError = null;
    } catch (e) {
      if (mine === epoch) layoutError = e instanceof Error ? e.message : String(e);
    } finally {
      if (mine === epoch) writing = false;
    }
  }

  /** A new panel of `tool`: in dockview a tab of the active group (else of the first),
   * in front (dockview reports the change); narrow: into the state. */
  function add(tool: string, options: Record<string, unknown> = {}) {
    if (!tool || !layout) return;
    const id = newPanelId(layout);
    const group = api?.activeGroup ?? api?.groups[0];
    if (wide && api)
      api.addPanel({
        id,
        component: tool,
        title: tool,
        params: { options },
        ...(group ? { position: { referenceGroup: group, direction: "within" as const } } : {}),
      });
    else {
      const panel = { id, tool, ...(Object.keys(options).length ? { options } : {}) };
      void save(withPanel(layout, panel));
    }
    tab = id;
  }

  /** Show `tool` with `options`: a panel of it to the front, else a new one (openTool).
   * A NIfTI viewer shows whatever was opened last (state field `niftis`), so any of
   * them will do. */
  function open(tool: string, options: Record<string, unknown>) {
    const same = (o: Record<string, unknown> | undefined) => JSON.stringify(o ?? {}) === JSON.stringify(options);
    const panels = panelsOf(wide && shown ? shown : layout).filter((p) => p.tool === tool);
    const there = panels.find((p) => same(p.options)) ?? (tool === RECO_TOOL ? panels[0] : undefined);
    if (!there) return add(tool, options);
    if (wide && api) api.getPanel(there.id)?.api.setActive();
    tab = there.id;
  }

  async function toggleFullscreen() {
    await sel.client.transport.setFullscreen?.(!fullscreen.active);
    fullscreen = sel.client.transport.fullscreen?.() ?? fullscreen;
  }

  // Narrow: one tab per panel
  const narrowPanels = $derived(panelsOf(layout));
  let tab = $state<string>("");
  const current = $derived(narrowPanels.find((p) => p.id === tab) ?? narrowPanels[0]);
</script>

{#snippet toolItem(name: string)}
  {@const t = TOOLS[name]}
  <Menu.Item value={name} class="flex w-full items-center justify-start gap-2 text-left">
    <t.icon class="size-4 shrink-0" aria-hidden="true" />
    <Menu.ItemText>{t.label()}</Menu.ItemText>
  </Menu.Item>
{/snippet}

<div class="flex h-full min-h-[32rem] flex-col text-sm text-text">
  <div class="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 border-b border-border px-2 py-1">
    <!-- Adds a tool as a tab of the active area -->
    <div class="flex min-w-0 items-center gap-2">
    <Menu onSelect={(d) => TOOLS[d.value] && add(d.value)}>
      <Menu.Trigger class={menuBtn}>
        <Plus class="size-4" aria-hidden="true" />
        {m.workspace_add_tool()}
      </Menu.Trigger>
      <Portal>
        <Menu.Positioner>
          <Menu.Content class="{menuPop} workspace-menu-tools">
            {#each menuEntries as entry (entry.kind === "tool" ? entry.name : entry.id)}
              {#if entry.kind === "tool"}
                {@render toolItem(entry.name)}
              {:else}
                {@const lead = TOOLS[entry.names[0]]}
                <Menu onSelect={(d) => TOOLS[d.value] && add(d.value)}>
                  <Menu.TriggerItem value={`group:${entry.id}`} class="flex w-full items-center justify-start gap-2 text-left">
                    <lead.icon class="size-4 shrink-0" aria-hidden="true" />
                    <Menu.ItemText>{groupLabel[entry.id]()}</Menu.ItemText>
                    <ChevronRight class="ml-auto size-4 opacity-60" aria-hidden="true" />
                  </Menu.TriggerItem>
                  <Portal>
                    <Menu.Positioner>
                      <Menu.Content class="{menuPop} workspace-menu-tools">
                        {#each entry.names as name (name)}{@render toolItem(name)}{/each}
                      </Menu.Content>
                    </Menu.Positioner>
                  </Portal>
                </Menu>
              {/if}
            {/each}
          </Menu.Content>
        </Menu.Positioner>
      </Portal>
    </Menu>
    {#if layoutError || sel.error}<span class="truncate text-xs text-error-500">{layoutError || sel.error}</span>{/if}
    </div>
    {#if sel.sessionKey}
      <div class="flex items-center justify-center gap-2">
        <Menu onSelect={(d) => openProject(d.value)}>
          <Menu.Trigger class="{menuBtn} max-w-52" aria-label={m.workspace_project()}>
            <span class="truncate">{here?.name ?? m.workspace_project()}</span>
          </Menu.Trigger>
          <Portal>
            <Menu.Positioner>
              <Menu.Content class={menuPop}>
                {#each projects as project (project.id)}
                  <Menu.Item value={project.id} class="flex items-center gap-2">
                    <Menu.ItemText class="min-w-0 flex-1 truncate">{project.name}</Menu.ItemText>
                    {#if project.id === here?.id}<Check class="size-4 shrink-0" aria-hidden="true" />{/if}
                  </Menu.Item>
                {/each}
              </Menu.Content>
            </Menu.Positioner>
          </Portal>
        </Menu>
        <Menu onSelect={(d) => openSession(d.value)}>
          <Menu.Trigger class="{menuBtn} max-w-52" aria-label={m.workspace_session()}>
            {#if currentSession}<span class="size-2.5 shrink-0 rounded-full" style="background: {currentSession.color}" aria-hidden="true"></span>{/if}
            <span class="truncate">{currentSession?.name ?? m.workspace_session()}</span>
          </Menu.Trigger>
          <Portal>
            <Menu.Positioner>
              <Menu.Content class={menuPop}>
                {#each here?.sessions ?? [] as session (session.key)}
                  <Menu.Item value={session.key} class="flex items-center gap-2">
                    <span class="size-2.5 shrink-0 rounded-full" style="background: {session.color}" aria-hidden="true"></span>
                    <Menu.ItemText class="min-w-0 flex-1 truncate">{session.name}</Menu.ItemText>
                    {#if session.key === sel.sessionKey}<Check class="size-4 shrink-0" aria-hidden="true" />{/if}
                  </Menu.Item>
                {/each}
              </Menu.Content>
            </Menu.Positioner>
          </Portal>
        </Menu>
      </div>
    {:else}
      <div></div>
    {/if}
    <div class="flex shrink-0 items-center justify-end gap-1">
      {#if fullscreen.available}
        <button
          type="button"
          class="btn-icon btn-icon-sm hover:preset-tonal"
          aria-label={fullscreen.active ? m.app_exit_fullscreen() : m.app_fullscreen()}
          title={fullscreen.active ? m.app_exit_fullscreen() : m.app_fullscreen()}
          onclick={toggleFullscreen}
        >
          {#if fullscreen.active}<Minimize2 class="size-4" aria-hidden="true" />{:else}<Maximize2 class="size-4" aria-hidden="true" />{/if}
        </button>
      {/if}
      <NotificationBell />
      <button
        type="button"
        class="btn btn-sm hover:preset-tonal gap-1"
        aria-haspopup="dialog"
        onclick={() => (showHome = true)}
      >
        <User class="size-4" aria-hidden="true" />
        {m.workspace_home()}
      </button>
      {#if onlogout}
        <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" aria-label={m.app_logout()} title={m.app_logout()} onclick={onlogout}>
          <LogOut class="size-4" aria-hidden="true" />
        </button>
      {/if}
    </div>
  </div>

  <!-- Home (open_home): settings and projects, over the workspace -->
  <Dialog open={showHome} onOpenChange={(e) => (showHome = e.open)}>
    <Portal>
      <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
      <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
        <Dialog.Content class="card flex max-h-[85vh] w-full max-w-xl flex-col gap-2 overflow-hidden border border-border bg-bg p-3 shadow-overlay">
          <header class="flex items-center">
            <Dialog.Title class="text-sm font-semibold">{m.workspace_home()}</Dialog.Title>
            <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
              <X class="size-4" aria-hidden="true" />
            </Dialog.CloseTrigger>
          </header>
          {#if showHome}
            <div class="min-h-0 overflow-auto">
              <Home
                sel={homeSel}
                {onhome}
                onlogout={onlogout
                  ? () => {
                      showHome = false;
                      onlogout();
                    }
                  : undefined}
              />
            </div>
          {/if}
        </Dialog.Content>
      </Dialog.Positioner>
    </Portal>
  </Dialog>

  <!-- dockview stays mounted while narrow (hidden), so its panels need not be rebuilt -->
  <div class="relative min-h-0 flex-1 {wide ? '' : 'hidden'}">
    <div bind:this={host} class="absolute inset-0"></div>
    {#if wide && layout && !layout.root}
      <p class="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-muted">
        {m.workspace_empty()}
      </p>
    {/if}
  </div>

  {#if !wide && ready}
    {#if narrowPanels.length}
      <Tabs value={current?.id ?? ""} onValueChange={(d) => (tab = d.value)}>
        <Tabs.List class="overflow-x-auto px-2 whitespace-nowrap">
          {#each narrowPanels as p (p.id)}<Tabs.Trigger value={p.id} class="font-mono text-xs">{p.tool}</Tabs.Trigger>{/each}
          <Tabs.Indicator />
        </Tabs.List>
      </Tabs>
      {#if current}
        {@const def = TOOLS[current.tool]}
        {#key current.id}
          <div class="min-h-0 flex-1 overflow-auto">
            {#if def && (!def.needsSession || sel.sessionKey)}
              <def.component {sel} {...current.options ?? {}} />
            {:else}
              <p class="p-3 text-xs text-muted">{def ? m.workspace_needs_session({ tool: current.tool }) : m.workspace_unknown_tool({ tool: current.tool })}</p>
            {/if}
          </div>
        {/key}
      {/if}
    {:else}
      <p class="p-3 text-xs text-muted">{m.workspace_empty()}</p>
    {/if}
  {/if}
</div>

<style>
  /* Zag spaces a menu row apart. In this list the icon and the name stay together on the left. */
  :global(.workspace-menu-tools [data-part="item"]) {
    justify-content: flex-start;
  }
  /* The row under the pointer, a little darker than the quiet gray of the menu. */
  :global([data-scope="menu"][data-part="content"].workspace-menu [data-part="item"][data-highlighted]) {
    background: color-mix(in oklab, currentColor 8%, transparent);
  }

  /* dockview in anyfield's colours (light and dark follow our tokens). The tabs are our
     own (DockTab) and look like Skeleton's tabs: no background of their own, the shown
     panel underlined in the accent (fainter in the other groups), a tonal hover. */
  :global(.anyfield-dock) {
    /* Hidden tabs (renderer "always") stay in the document, moved below their group:
       without clipping they would make the page taller than the window */
    overflow: hidden;
    color-scheme: inherit;
    --dv-group-view-background-color: var(--color-bg);
    --dv-tabs-and-actions-container-background-color: var(--color-panel);
    --dv-activegroup-visiblepanel-tab-background-color: transparent;
    --dv-activegroup-hiddenpanel-tab-background-color: transparent;
    --dv-inactivegroup-visiblepanel-tab-background-color: transparent;
    --dv-inactivegroup-hiddenpanel-tab-background-color: transparent;
    --dv-tab-divider-color: var(--color-border);
    --dv-activegroup-visiblepanel-tab-color: var(--color-text);
    --dv-activegroup-hiddenpanel-tab-color: var(--color-muted);
    --dv-inactivegroup-visiblepanel-tab-color: var(--color-text);
    --dv-inactivegroup-hiddenpanel-tab-color: var(--color-muted);
    --dv-separator-border: var(--color-border);
    --dv-paneview-header-border-color: var(--color-border);
    --dv-sash-color: var(--color-border);
    --dv-active-sash-color: var(--color-accent);
    --dv-drag-over-background-color: color-mix(in oklab, var(--color-accent) 25%, transparent);
    --dv-icon-hover-background-color: color-mix(in oklab, var(--color-muted) 25%, transparent);
    --dv-tabs-and-actions-container-font-size: 11px;
    --dv-tabs-and-actions-container-height: 30px;
  }
  :global(.anyfield-dock .dv-tab) {
    padding: 0;
    border-radius: var(--radius-base) var(--radius-base) 0 0;
  }
  :global(.anyfield-dock .dv-tab:hover) {
    background-color: color-mix(in oklab, var(--color-muted) 15%, transparent) !important;
  }
  /* ::after as dockview's own themes (::before draws the dividers between tabs) */
  :global(.anyfield-dock .dv-groupview > .dv-tabs-and-actions-container .dv-tabs-container > .dv-tab.dv-active-tab::after) {
    content: "";
    position: absolute;
    inset: auto 0 0 0;
    height: 2px;
    background: color-mix(in oklab, var(--color-accent) 45%, transparent);
    pointer-events: none;
  }
  :global(.anyfield-dock .dv-groupview.dv-active-group > .dv-tabs-and-actions-container .dv-tabs-container > .dv-tab.dv-active-tab::after) {
    background: var(--color-accent);
  }
  /* The close button: on the shown tab and on hover (always on touch screens) */
  :global(.anyfield-dock .dv-tab.dv-inactive-tab:not(:hover) .anyfield-tab-close) {
    visibility: hidden;
  }
  @media (hover: none) {
    :global(.anyfield-dock .dv-tab.dv-inactive-tab .anyfield-tab-close) {
      visibility: visible;
    }
  }
  /* Above the panels, under popups (--z-popup in app.css). The stock value is 99. */
  :global(.anyfield-dock .dv-split-view-container .dv-sash-container .dv-sash) {
    z-index: var(--z-sash);
  }
</style>
