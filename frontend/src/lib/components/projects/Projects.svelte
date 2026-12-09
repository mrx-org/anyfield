<script lang="ts">
  // The logged-in user's projects (list_projects): a tree, projects as branches and
  // their sessions as leaves, newest first. Branches stay open (no chevron, a click
  // does not fold them). A session opens through the shell (`navigate` on the
  // website, the host's link in an MCP App). Logout is the website's: only passed in there.
  import Check from "@lucide/svelte/icons/check";
  import LogOut from "@lucide/svelte/icons/log-out";
  import Pencil from "@lucide/svelte/icons/pencil";
  import Plus from "@lucide/svelte/icons/plus";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import Trash2 from "@lucide/svelte/icons/trash-2";
  import X from "@lucide/svelte/icons/x";
  import { TreeView, createTreeViewCollection } from "@skeletonlabs/skeleton-svelte";
  import { untrack } from "svelte";
  import { askConfirm } from "../../dialog.svelte";
  import { formatDateTime } from "../../i18n.svelte";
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

  let { sel, onlogout }: { sel: Selection; onlogout?: () => void } = $props();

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
  /** Project id whose name is being edited, or null. */
  let editing = $state<string | null>(null);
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

  function openSession(event: MouseEvent, key: string, url: string) {
    if (sel.navigate) {
      event.preventDefault();
      sel.navigate(key);
      return;
    }
    const open = sel.client.openLink;
    if (open) {
      event.preventDefault();
      void open(url).catch((e) => {
        error = e instanceof Error ? e.message : String(e);
      });
    }
  }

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

  async function remove(project: ProjectSummary, e: Event) {
    quiet(e);
    const ok = await askConfirm({
      title: m.app_delete_project(),
      message: m.app_confirm_delete_project({ name: project.name }),
      confirm: m.app_delete(),
      danger: true,
    });
    if (ok) {
      if (editing === project.id) editing = null;
      await run(() => sel.client.deleteProject(project.id).then(() => projectsRes.refresh(true)));
    }
  }
</script>

<section class="flex flex-col gap-3">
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
      collection={tree}
      expandedValue={expanded}
      onExpandedChange={(d) => stayOpen(d.expandedValue)}
      selectedValue={[]}
      onSelectionChange={() => {}}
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
              onclick={(e) => remove(project, e)}
            >
              <Trash2 class="size-4" aria-hidden="true" />
            </button>
          {/if}
        </TreeView.BranchControl>
        <TreeView.BranchContent>
          <TreeView.BranchIndentGuide />
          {#each node.children ?? [] as child, childIndex (child.id)}
            {@render treeNode(child, [...indexPath, childIndex])}
          {/each}
        </TreeView.BranchContent>
      </TreeView.Branch>
    {:else if node.session}
      {@const session = node.session}
      <TreeView.Item class="py-0.5">
        <a
          class="flex min-w-0 flex-1 items-center gap-2 rounded px-1 py-0.5 hover:preset-tonal"
          href={sel.navigate ? `/s/${session.key}` : session.web_url}
          onclick={(e) => openSession(e, session.key, session.web_url)}
        >
          <span class="size-2.5 shrink-0 rounded-full" style="background: {session.color}" aria-hidden="true"></span>
          <span class="min-w-0 flex-1 truncate">{session.name}</span>
          <span class="shrink-0 text-xs text-muted">{formatDateTime(new Date(session.updated_at * 1000))}</span>
        </a>
      </TreeView.Item>
    {/if}
  </TreeView.NodeProvider>
{/snippet}
