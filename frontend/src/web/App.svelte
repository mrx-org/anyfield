<script lang="ts">
  // Standalone web app: `/` lists your projects with their sessions (login), `/s/{key}`
  // opens a session.
  import Info from "@lucide/svelte/icons/info";
  import X from "@lucide/svelte/icons/x";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { onMount, untrack } from "svelte";
  import { AnyfieldClient } from "../lib/client/anyfield";
  import { LoginRedirect, McpHttpTransport } from "../lib/client/mcp-http";
  import SessionEditor from "../lib/components/session/SessionEditor.svelte";
  import FileManager from "../lib/components/files/FileManager.svelte";
  import FeedbackForm from "../lib/components/feedback/FeedbackForm.svelte";
  import InfoDialog from "../lib/components/InfoDialog.svelte";
  import Workspace from "../lib/components/workspace/Workspace.svelte";
  import { LocalSelection } from "../lib/state/local.svelte";
  import { TOOLS } from "../lib/tools";
  import ToolFrame from "../lib/components/ToolFrame.svelte";
  import Dialogs from "../lib/components/Dialogs.svelte";
  import RefreshButton from "../lib/components/RefreshButton.svelte";
  import Paused from "../lib/components/Paused.svelte";
  import ServerStatus from "../lib/components/ServerStatus.svelte";
  import Toaster from "../lib/components/Toaster.svelte";
  import { askConfirm, askText } from "../lib/dialog.svelte";
  import { toaster } from "../lib/toast";
  import type { Resource } from "../lib/state/resource.svelte";
  import { SessionStore } from "../lib/state/session.svelte";
  import type { ProjectSummary } from "../lib/types";
  import { bindSession, reportUncaughtErrors } from "../lib/events";
  import { formatDateTime, i18n } from "../lib/i18n.svelte";
  import { applyPrefs, loadPrefs, prefs } from "../lib/settings.svelte";
  import { m } from "../paraglide/messages.js";

  const transport = new McpHttpTransport();
  const client = new AnyfieldClient(transport);
  // Errors the page does not catch go to the session's log
  reportUncaughtErrors();

  let path = $state(location.pathname);
  /** The user's projects: with a token at once from the cache, checked with the server
   * in the background. Only without a token is there a login button. */
  let projectsRes = $state<Resource<ProjectSummary[]> | null>(null);
  const projects = $derived(projectsRes?.data ?? null);
  /** The login redirect is handled (onMount): only then load. */
  let ready = $state(false);
  let error = $state<string | null>(null);
  let keyInput = $state("");
  let loggedIn = $state(transport.loggedIn);
  let showState = $state(false);
  let showFiles = $state(false);
  let showFeedback = $state(false);
  let showInfo = $state(false);
  // The header's buttons open these tools: with their icons from the workspace
  const StateIcon = TOOLS.state.icon;
  const FilesIcon = TOOLS.file_manager.icon;
  const FeedbackIcon = TOOLS.feedback.icon;

  const sessionKey = $derived(path.match(/^\/s\/([^/]+)/)?.[1] ?? null);
  let store = $state<SessionStore | null>(null);
  // The file manager and the feedback form need a Selection: the session's (a .zip
  // can become its phantom; feedback sends a snapshot of it), else a local one
  const filesSel = $derived(store ?? new LocalSelection(client));

  // The session this page shows: named in every tool call, for its log
  $effect(() => bindSession(client, sessionKey));

  $effect(() => {
    if (!sessionKey) return;
    const s = new SessionStore(client, sessionKey);
    // The history tool switches to another session of the project: open its page
    s.navigate = (key) => go(`/s/${key}`);
    store = s;
    s.start();
    return () => s.stop();
  });

  function openKey() {
    if (keyInput.trim()) go(`/s/${keyInput.trim()}`);
  }

  function go(to: string) {
    history.pushState(null, "", to);
    path = to;
  }

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    error = null;
    try {
      return await fn();
    } catch (e) {
      if (!(e instanceof LoginRedirect)) error = e instanceof Error ? e.message : String(e);
    }
  }

  // With a token on the projects page: the projects (a project without sessions
  // gets one from the server, `default`)
  $effect(() => {
    if (!ready || !loggedIn || sessionKey) return;
    const r = client.projects();
    projectsRes = r;
    // Back on this page: checked again (the first time, `projects()` started that already)
    untrack(() => !r.refreshing && void r.refresh(false));
  });
  const projectsError = $derived(projectsRes && !projectsRes.data ? projectsRes.error : null);

  /** Without a token: listing the projects needs a login, so the page goes there.
   * A server without login (local test server, user `dev`) answers at once: then
   * the page counts as logged in until reloaded. */
  async function login() {
    if (await run(() => client.projects().value())) loggedIn = true;
  }
  const reloadProjects = () => projectsRes?.refresh(true);

  async function create() {
    const s = await run(() => client.createProject(`${m.app_new_project()} ${formatDateTime(new Date())}`));
    if (s) go(`/s/${s.key}`);
  }

  async function rename(p: ProjectSummary) {
    const name = await askText({ title: m.app_rename_project(), input: p.name, placeholder: m.app_new_name(), confirm: m.app_rename() });
    if (name) await run(() => client.renameProject(p.id, name).then(reloadProjects));
  }

  async function remove(p: ProjectSummary) {
    const ok = await askConfirm({
      title: m.app_delete_project(),
      message: m.app_confirm_delete_project({ name: p.name }),
      confirm: m.app_delete(),
      danger: true,
    });
    if (ok) await run(() => client.deleteProject(p.id).then(reloadProjects));
  }

  function logout() {
    transport.logout();
    client.forgetUser();
    loggedIn = false;
    projectsRes = null;
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(location.href);
      toaster.success({ title: m.app_link_copied(), description: location.href });
    } catch (e) {
      toaster.error({ title: m.common_not_copied(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  onMount(() => {
    const onPop = () => (path = location.pathname);
    addEventListener("popstate", onPop);
    // Light/dark "automatic" follows the system
    const scheme = matchMedia("(prefers-color-scheme: dark)");
    const onScheme = () => prefs.settings.mode !== "light" && prefs.settings.mode !== "dark" && applyPrefs();
    scheme.addEventListener("change", onScheme);
    void run(async () => {
      await transport.completeLogin();
      path = location.pathname;
      loggedIn = transport.loggedIn;
      ready = true;
      // The settings: this browser's, then the user's (with a login)
      await loadPrefs(client, true);
    });
    return () => {
      removeEventListener("popstate", onPop);
      scheme.removeEventListener("change", onScheme);
    };
  });
</script>

<!-- Messages read the locale when called: a new language renders everything anew -->
{#key i18n.locale}
<div class="flex h-full flex-col">
  <header class="flex items-center gap-3 border-b border-border bg-panel px-4 py-2 text-sm">
    <button class="btn btn-sm px-1 font-semibold hover:preset-tonal" onclick={() => go("/")}>anyfield</button>
    {#if store && sessionKey}
      <span class="text-muted">/</span>
      <span class="truncate">{store.server?.project.name ?? "…"}</span>
      <span class="text-muted">/</span>
      {#if store.server}<span class="size-2.5 shrink-0 rounded-full" style="background: {store.server.color}" aria-hidden="true"></span>{/if}
      <span class="truncate">{store.server?.name ?? "…"}</span>
      <ServerStatus {client} />
      <button class="btn btn-sm hover:preset-tonal ml-auto" onclick={() => (showState = true)} aria-haspopup="dialog">
        <StateIcon class="size-4" aria-hidden="true" />
        {m.app_state_json()}
      </button>
    {:else}
      <ServerStatus {client} />
    {/if}
    <button class="btn btn-sm hover:preset-tonal {store && sessionKey ? '' : 'ml-auto'}" onclick={() => (showFiles = true)} aria-haspopup="dialog">
      <FilesIcon class="size-4" aria-hidden="true" />
      {m.app_files()}
    </button>
    <button class="btn btn-sm hover:preset-tonal" onclick={() => (showFeedback = true)} aria-haspopup="dialog">
      <FeedbackIcon class="size-4" aria-hidden="true" />
      {m.feedback_button()}
    </button>
    {#if store && sessionKey}
      <button class="btn btn-sm preset-outlined-surface-300-700" onclick={copyLink}>
        {m.app_copy_link()}
      </button>
    {/if}
    <button class="btn-icon btn-icon-sm hover:preset-tonal" onclick={() => (showInfo = true)} aria-haspopup="dialog" aria-label={m.info_title()} title={m.info_title()}>
      <Info class="size-4" aria-hidden="true" />
    </button>
  </header>

  <!-- Acknowledgements, legal notice, terms, privacy and licences (lib/info/*.md) -->
  <InfoDialog bind:open={showInfo} />

  <!-- The file manager (MCP tool open_file_manager) as a modal: the user's files -->
  <Dialog open={showFiles} onOpenChange={(e) => (showFiles = e.open)}>
    <Portal>
      <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
      <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
        <Dialog.Content class="card flex max-h-[85vh] w-full max-w-3xl flex-col gap-2 overflow-hidden border border-border bg-bg p-3 shadow-overlay">
          <header class="flex items-center">
            <Dialog.Title class="text-sm font-semibold">{m.app_files()}</Dialog.Title>
            <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
              <X class="size-4" aria-hidden="true" />
            </Dialog.CloseTrigger>
          </header>
          {#if showFiles}
            <!-- As tall as its content (the list scrolls itself); scrolls only if the
                 window is lower than that. Not flex-1: from a height of 0 it stays 0 -->
            <div class="min-h-0 overflow-auto">
              <ToolFrame name="file_manager"><FileManager sel={filesSel} /></ToolFrame>
            </div>
          {/if}
        </Dialog.Content>
      </Dialog.Positioner>
    </Portal>
  </Dialog>

  <!-- Feedback to the team (MCP tool open_feedback) as a modal; closes once sent -->
  <Dialog open={showFeedback} onOpenChange={(e) => (showFeedback = e.open)}>
    <Portal>
      <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
      <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
        <Dialog.Content class="card flex w-full max-w-md flex-col gap-2 border border-border bg-bg p-3 shadow-overlay">
          <header class="flex items-center">
            <Dialog.Title class="text-sm font-semibold">{m.feedback_title()}</Dialog.Title>
            <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
              <X class="size-4" aria-hidden="true" />
            </Dialog.CloseTrigger>
          </header>
          {#if showFeedback}
            <ToolFrame name="feedback"><FeedbackForm sel={filesSel} onsent={() => (showFeedback = false)} /></ToolFrame>
          {/if}
        </Dialog.Content>
      </Dialog.Positioner>
    </Portal>
  </Dialog>

  {#if sessionKey && store}
    <!-- The state editor (MCP tool open_state) as a modal; opened fresh each time -->
    <Dialog open={showState} onOpenChange={(e) => (showState = e.open)}>
      <Portal>
        <Dialog.Backdrop class="fixed inset-0 z-[var(--z-popup)] bg-surface-50/50 backdrop-blur-sm dark:bg-surface-950/50" />
        <Dialog.Positioner class="fixed inset-0 z-[var(--z-popup)] flex items-center justify-center p-4">
          <Dialog.Content class="card flex h-[80vh] w-full max-w-2xl flex-col gap-2 border border-border bg-bg p-3 shadow-overlay">
            <header class="flex items-center">
              <Dialog.Title class="text-sm font-semibold">{m.app_session_state()}</Dialog.Title>
              <Dialog.CloseTrigger class="btn-icon btn-icon-sm hover:preset-tonal ml-auto" aria-label={m.common_close()}>
                <X class="size-4" aria-hidden="true" />
              </Dialog.CloseTrigger>
            </header>
            {#if showState}
              <ToolFrame name="state" class="min-h-0 flex-1"><SessionEditor sel={store} /></ToolFrame>
            {/if}
          </Dialog.Content>
        </Dialog.Positioner>
      </Portal>
    </Dialog>
    <!-- The workspace: the session's tools in panels, arranged as its `layout` says -->
    <main class="min-h-0 flex-1 p-1">
      <ToolFrame name="workspace" class="h-full">
        {#key store}<Workspace sel={store} />{/key}
      </ToolFrame>
    </main>
  {:else}
    <main class="mx-auto flex w-full max-w-xl flex-col gap-6 p-6">
      <section class="flex flex-col gap-2">
        <h2 class="text-sm font-semibold uppercase tracking-wide text-muted">{m.app_open_session()}</h2>
        <div class="flex gap-2">
          <input
            bind:value={keyInput}
            placeholder={m.app_session_key()}
            class="input flex-1"
            onkeydown={(e) => e.key === "Enter" && openKey()}
          />
          <button class="btn preset-filled-primary-500" onclick={openKey}>{m.app_open()}</button>
        </div>
      </section>

      <section class="flex flex-col gap-2">
        <div class="flex items-center">
          <h2 class="text-sm font-semibold uppercase tracking-wide text-muted">{m.app_my_projects()}</h2>
          {#if loggedIn}
            <span class="ml-auto"></span>
            <RefreshButton resources={[projectsRes]} />
            <button class="btn btn-sm hover:preset-tonal text-xs" onclick={logout}>{m.app_logout()}</button>
          {/if}
        </div>
        {#if !loggedIn}
          <button class="btn preset-outlined-surface-300-700 self-start" onclick={login}>
            {m.app_login()}
          </button>
        {:else if projects === null}
          {#if projectsError}
            <p class="text-xs text-error-500">{projectsError}</p>
          {:else}
            <p class="text-xs text-muted">{m.app_loading_projects()}</p>
          {/if}
        {:else}
          <!-- Each project with its sessions (newest first) -->
          <ul class="flex flex-col gap-2">
            {#each projects as p (p.id)}
              <li class="card flex flex-col gap-1 border border-border p-2">
                <div class="flex items-center gap-2">
                  <span class="min-w-0 flex-1 truncate font-medium">{p.name}</span>
                  <span class="text-xs text-muted">{formatDateTime(new Date(p.updated_at * 1000))}</span>
                  <button class="btn btn-sm hover:preset-tonal text-xs" onclick={() => rename(p)}>{m.app_rename()}</button>
                  <button class="btn btn-sm hover:preset-tonal-error text-xs" onclick={() => remove(p)}>{m.app_delete()}</button>
                </div>
                <ul class="flex flex-col">
                  {#each p.sessions as s (s.key)}
                    <li>
                      <a
                        class="flex items-center gap-2 rounded px-2 py-1 text-sm hover:preset-tonal"
                        href="/s/{s.key}"
                        onclick={(e) => { e.preventDefault(); go(`/s/${s.key}`); }}
                      >
                        <span class="size-2.5 shrink-0 rounded-full" style="background: {s.color}" aria-hidden="true"></span>
                        <span class="min-w-0 flex-1 truncate">{s.name}</span>
                        <span class="text-xs text-muted">{formatDateTime(new Date(s.updated_at * 1000))}</span>
                      </a>
                    </li>
                  {/each}
                </ul>
              </li>
            {:else}
              <li class="text-muted">{m.app_no_projects()}</li>
            {/each}
          </ul>
          <button class="btn preset-filled-primary-500 self-start" onclick={create}>{m.app_new_project()}</button>
        {/if}
      </section>

      {#if error}<p class="text-sm text-red-400">{error}</p>{/if}
    </main>
  {/if}
</div>
{/key}
<Paused />
<Toaster />
<Dialogs />
