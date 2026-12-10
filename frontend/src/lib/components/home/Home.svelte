<script lang="ts">
  // Home of the logged-in user (open_home): language and theme, then their projects
  // (list_projects). Projects are branches that stay open; the indicator only shows
  // that. A session opens when its row is chosen (`navigate` on the website, the
  // host's link in an MCP App). Logout is the website's: only passed in there.
  import Check from "@lucide/svelte/icons/check";
  import Info from "@lucide/svelte/icons/info";
  import Languages from "@lucide/svelte/icons/languages";
  import LogOut from "@lucide/svelte/icons/log-out";
  import MessageSquare from "@lucide/svelte/icons/message-square";
  import MessageSquareOff from "@lucide/svelte/icons/message-square-off";
  import Moon from "@lucide/svelte/icons/moon";
  import Palette from "@lucide/svelte/icons/palette";
  import Pencil from "@lucide/svelte/icons/pencil";
  import Plus from "@lucide/svelte/icons/plus";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import Sun from "@lucide/svelte/icons/sun";
  import SunMoon from "@lucide/svelte/icons/sun-moon";
  import Trash2 from "@lucide/svelte/icons/trash-2";
  import X from "@lucide/svelte/icons/x";
  import { TreeView, createTreeViewCollection } from "@skeletonlabs/skeleton-svelte";
  import { untrack } from "svelte";
  import { formatDateTime, i18n, LOCALE_NAMES, LOCALES, type Locale } from "../../i18n.svelte";
  import InfoDialog from "../InfoDialog.svelte";
  import { changePrefs, chatTheme, DEFAULT_THEME, mode, prefs, THEMES, type Mode, type ThemeName } from "../../settings.svelte";
  import type { Selection } from "../../state/selection";
  import type { ProjectSummary, SessionSummary } from "../../types";
  import { m } from "../../../paraglide/messages.js";

  interface Node {
    id: string;
    name: string;
    kind: "root" | "project" | "session";
    project?: ProjectSummary;
    session?: SessionSummary;
    /** Set even when a project has no sessions, so the row stays a branch. */
    childrenCount?: number;
    children?: Node[];
  }

  let { sel, onlogout, onhome }: { sel: Selection; onlogout?: () => void; onhome?: () => void } = $props();

  const projectsRes = $derived(sel.client.projects());
  const projects = $derived(projectsRes.data ?? null);
  // Shown at once from the cache, then loaded again. A new project opens its own
  // page; the browser's back button returns here, so this view must ask again.
  $effect(() => {
    const listed = projectsRes;
    untrack(() => {
      if (!listed.refreshing) void listed.refresh(false);
    });
  });
  const projectsError = $derived(projects === null ? projectsRes.error : null);
  let error = $state<string | null>(null);
  let showInfo = $state(false);
  /** Project id whose name is being edited, or null. */
  let editing = $state<string | null>(null);
  /** Project id waiting for delete or cancel, in place of the pencil and trash. */
  let deleting = $state<string | null>(null);
  let draft = $state("");
  let draftInput = $state<HTMLInputElement | null>(null);
  /** Bumped when a fold is refused, so the controlled open list is applied again. */
  let lock = $state(0);

  const projectId = (id: string) => `project:${id}`;
  const openIds = $derived((projects ?? []).map((p) => projectId(p.id)));
  const expanded = $derived.by(() => {
    void lock;
    return [...openIds];
  });

  const tree = $derived(
    createTreeViewCollection<Node>({
      nodeToValue: (n) => n.id,
      nodeToString: (n) => n.name,
      rootNode: {
        id: "root",
        name: "",
        kind: "root",
        children: (projects ?? []).map(
          (project): Node => ({
            id: projectId(project.id),
            name: project.name,
            kind: "project",
            project,
            childrenCount: project.sessions.length,
            children: project.sessions.map((session) => ({
              id: `session:${session.key}`,
              name: session.name,
              kind: "session",
              session,
            })),
          }),
        ),
      },
    }),
  );

  function stayOpen(next: string[]) {
    if (openIds.some((id) => !next.includes(id))) lock += 1;
  }

  $effect(() => {
    if (editing) draftInput?.focus();
  });

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    error = null;
    try {
      return await fn();
    } catch (e) {
      // The website's transport throws this while the browser leaves for the login
      if (!(e instanceof Error && e.name === "LoginRedirect")) error = e instanceof Error ? e.message : String(e);
    }
  }

  function quiet(e: Event) {
    e.stopPropagation();
  }

  /** Arrow keys must not fold a project. The tree listens on the list, so the row stops them. */
  function keepOpen(e: KeyboardEvent) {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") e.stopPropagation();
  }

  function openSession(session: SessionSummary) {
    if (sel.navigate) {
      sel.navigate(session.key);
      return;
    }
    const open = sel.client.openLink;
    if (open) {
      void open(session.web_url).catch((e) => {
        error = e instanceof Error ? e.message : String(e);
      });
      return;
    }
    location.assign(session.web_url);
  }

  const modeTitle = $derived(
    { light: m.settings_mode_light(), dark: m.settings_mode_dark(), auto: m.settings_mode_auto() }[mode()],
  );
  const chatTitle = $derived(chatTheme() ? m.settings_chat_theme_on() : m.settings_chat_theme_off());

  async function create() {
    const session = await run(() => sel.client.createProject(`${m.app_new_project()} ${formatDateTime(new Date())}`));
    if (!session) return;
    // Past a list load that started before this project existed
    void projectsRes.refresh(true);
    if (sel.navigate) sel.navigate(session.key);
    else if (sel.client.openLink) await sel.client.openLink(session.web_url);
    else location.assign(session.web_url);
  }

  function startRename(project: ProjectSummary, e: Event) {
    quiet(e);
    deleting = null;
    editing = project.id;
    draft = project.name;
  }

  function onDraftKey(e: KeyboardEvent, project: ProjectSummary) {
    if (e.key === "Enter") {
      e.preventDefault();
      void save(project);
    } else if (e.key === "Escape") {
      e.preventDefault();
      editing = null;
    }
  }

  async function save(project: ProjectSummary) {
    const name = draft.trim();
    if (!name || name === project.name) {
      editing = null;
      return;
    }
    const ok = await run(async () => {
      await sel.client.renameProject(project.id, name);
      await projectsRes.refresh(true);
      return true;
    });
    if (ok) editing = null;
  }

  function startDelete(project: ProjectSummary, e: Event) {
    quiet(e);
    editing = null;
    deleting = project.id;
  }

  async function remove(project: ProjectSummary) {
    const ok = await run(() => sel.client.deleteProject(project.id).then(() => projectsRes.refresh(true)));
    if (ok) deleting = null;
  }
</script>

<section class="flex flex-col gap-3">
  <div class="flex items-center gap-2">
    {#if onhome}
      <button type="button" class="rounded-base pl-2 text-left font-semibold text-text hover:preset-tonal" onclick={onhome}>anyfield</button>
    {:else}
      <span class="pl-2 font-semibold text-text">anyfield</span>
    {/if}
    <div class="ml-auto flex flex-wrap items-center justify-end gap-2 text-muted">
    <label class="flex items-center gap-1" title={m.common_language()}>
      <Languages class="size-4" aria-hidden="true" />
      <select
        class="select w-auto py-0.5 text-xs"
        aria-label={m.common_language()}
        value={i18n.locale}
        onchange={(e) => changePrefs({ locale: e.currentTarget.value as Locale })}
      >
        {#each LOCALES as l (l)}<option value={l}>{LOCALE_NAMES[l]}</option>{/each}
      </select>
    </label>
    <label class="flex items-center gap-1" title={m.settings_theme()}>
      <Palette class="size-4" aria-hidden="true" />
      <select
        class="select w-auto py-0.5 text-xs"
        aria-label={m.settings_theme()}
        value={prefs.settings.theme ?? DEFAULT_THEME}
        onchange={(e) => changePrefs({ theme: e.currentTarget.value as ThemeName })}
      >
        {#each THEMES as t (t)}<option value={t}>{t}</option>{/each}
      </select>
    </label>
    <button
      type="button"
      class="btn-icon btn-icon-sm hover:preset-tonal"
      aria-label={modeTitle}
      title={modeTitle}
      onclick={() => changePrefs({ mode: ({ auto: "light", light: "dark", dark: "auto" } as Record<Mode, Mode>)[mode()] })}
    >
      {#if mode() === "light"}<Sun class="size-4" aria-hidden="true" />{:else if mode() === "dark"}<Moon class="size-4" aria-hidden="true" />{:else}<SunMoon class="size-4" aria-hidden="true" />{/if}
    </button>
    <button
      type="button"
      class="btn-icon btn-icon-sm hover:preset-tonal"
      aria-label={chatTitle}
      aria-pressed={chatTheme()}
      title={chatTitle}
      onclick={() => changePrefs({ chat_theme: !chatTheme() })}
    >
      {#if chatTheme()}<MessageSquare class="size-4" aria-hidden="true" />{:else}<MessageSquareOff class="size-4" aria-hidden="true" />{/if}
    </button>
    <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" onclick={() => (showInfo = true)} aria-haspopup="dialog" aria-label={m.info_title()} title={m.info_title()}>
      <Info class="size-4" aria-hidden="true" />
    </button>
    </div>
  </div>
  <InfoDialog bind:open={showInfo} />
  <hr class="border-border" />
  {#if projects === null}
    {#if projectsError}
      <p class="text-xs text-error-500">{projectsError}</p>
    {:else}
      <p class="text-xs text-muted">{m.app_loading_projects()}</p>
    {/if}
  {:else if projects.length === 0}
    <p class="text-sm text-muted">{m.app_no_projects()}</p>
  {:else}
    <TreeView
      class="home-tree"
      collection={tree}
      expandedValue={expanded}
      onExpandedChange={(d) => stayOpen(d.expandedValue)}
      selectedValue={[]}
      onSelectionChange={(d) => {
        const node = d.selectedNodes[0];
        if (node?.kind === "session" && node.session) openSession(node.session);
      }}
      expandOnClick={false}
    >
      <TreeView.Tree class="w-full text-sm">
        {#each tree.rootNode.children ?? [] as node, index (node.id)}
          {@render treeNode(node, [index])}
        {/each}
      </TreeView.Tree>
    </TreeView>
  {/if}

  <div class="flex flex-wrap gap-2">
    <button type="button" class="btn preset-outlined-surface-300-700" onclick={create}>
      <Plus class="size-4" aria-hidden="true" />
      {m.app_new_project()}
    </button>
    <button type="button" class="btn preset-outlined-surface-300-700" onclick={() => projectsRes.refresh(true)} aria-busy={projectsRes.refreshing}>
      <RefreshCw class="size-4 {projectsRes.refreshing ? 'animate-spin' : ''}" aria-hidden="true" />
      {m.cache_refresh()}
    </button>
    {#if onlogout}
      <button type="button" class="btn preset-outlined-surface-300-700" onclick={onlogout}>
        <LogOut class="size-4" aria-hidden="true" />
        {m.app_logout()}
      </button>
    {/if}
  </div>
  {#if error}<p class="text-sm text-red-400">{error}</p>{/if}
</section>

{#snippet treeNode(node: Node, indexPath: number[])}
  <TreeView.NodeProvider value={{ node, indexPath }}>
    {#if node.kind === "project" && node.project}
      {@const project = node.project}
      <TreeView.Branch>
        <TreeView.BranchControl class="items-center gap-1 py-0.5" onkeydown={keepOpen}>
          <TreeView.BranchIndicator />
          {#if editing === project.id}
            <input
              class="input min-w-0 flex-1 px-1.5 py-0.5 text-sm"
              bind:value={draft}
              aria-label={m.app_rename_project()}
              bind:this={draftInput}
              onpointerdown={quiet}
              onclick={quiet}
              onkeydown={(e) => onDraftKey(e, project)}
            />
            <button type="button" class="btn btn-sm preset-filled-primary-500 shrink-0" onclick={(e) => { quiet(e); void save(project); }}>
              <Check class="size-3.5" aria-hidden="true" />
              {m.common_save()}
            </button>
            <button type="button" class="btn btn-sm preset-outlined-surface-300-700 shrink-0" onclick={(e) => { quiet(e); editing = null; }}>
              <X class="size-3.5" aria-hidden="true" />
              {m.common_cancel()}
            </button>
          {:else if deleting === project.id}
            <TreeView.BranchText class="min-w-0 flex-1 font-medium">
              <span class="truncate">{project.name}</span>
            </TreeView.BranchText>
            <button
              type="button"
              class="btn btn-sm preset-filled-error-500 shrink-0"
              onclick={(e) => { quiet(e); void remove(project); }}
            >
              <Trash2 class="size-3.5" aria-hidden="true" />
              {m.app_delete()}
            </button>
            <button
              type="button"
              class="btn btn-sm preset-outlined-surface-300-700 shrink-0"
              onclick={(e) => { quiet(e); deleting = null; }}
            >
              <X class="size-3.5" aria-hidden="true" />
              {m.common_cancel()}
            </button>
          {:else}
            <TreeView.BranchText class="min-w-0 flex-1 font-medium">
              <span class="truncate">{project.name}</span>
            </TreeView.BranchText>
            <button
              type="button"
              class="btn-icon btn-icon-sm hover:preset-tonal shrink-0"
              aria-label={m.app_rename()}
              title={m.app_rename()}
              onpointerdown={quiet}
              onclick={(e) => startRename(project, e)}
            >
              <Pencil class="size-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              class="btn-icon btn-icon-sm hover:preset-tonal-error shrink-0"
              aria-label={m.app_delete()}
              title={m.app_delete()}
              onpointerdown={quiet}
              onclick={(e) => startDelete(project, e)}
            >
              <Trash2 class="size-4" aria-hidden="true" />
            </button>
          {/if}
        </TreeView.BranchControl>
        <TreeView.BranchContent>
          {#each node.children ?? [] as child, childIndex (child.id)}
            {@render treeNode(child, [...indexPath, childIndex])}
          {/each}
        </TreeView.BranchContent>
      </TreeView.Branch>
    {:else if node.session}
      {@const session = node.session}
      <TreeView.Item class="cursor-pointer py-0.5">
        <span class="size-2.5 shrink-0 rounded-full" style="background: {session.color}" aria-hidden="true"></span>
        <span class="min-w-0 flex-1 truncate">{session.name}</span>
        <span class="shrink-0 text-xs text-muted">{formatDateTime(new Date(session.updated_at * 1000))}</span>
      </TreeView.Item>
    {/if}
  </TreeView.NodeProvider>
{/snippet}

<style>
  /* Skeleton tints a project row on hover and when it is chosen. Projects are not choices. */
  :global(.home-tree [data-scope="tree-view"][data-part="branch-control"]:hover),
  :global(.home-tree [data-scope="tree-view"][data-part="branch-control"][data-selected]) {
    background-color: transparent;
    color: inherit;
  }
</style>
