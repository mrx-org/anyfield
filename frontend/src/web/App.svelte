<script lang="ts">
  // Standalone web app: `/` is the projects tool once you are logged in, otherwise
  // only a login button. `/s/{key}` opens a session (the key is enough, no login).
  import Info from "@lucide/svelte/icons/info";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import X from "@lucide/svelte/icons/x";
  import { Dialog, Portal } from "@skeletonlabs/skeleton-svelte";
  import { onMount } from "svelte";
  import { AnyfieldClient } from "../lib/client/anyfield";
  import { LoginRedirect, McpHttpTransport } from "../lib/client/mcp-http";
  import SessionEditor from "../lib/components/session/SessionEditor.svelte";
  import FileManager from "../lib/components/files/FileManager.svelte";
  import FeedbackForm from "../lib/components/feedback/FeedbackForm.svelte";
  import Home from "../lib/components/home/Home.svelte";
  import InfoDialog from "../lib/components/InfoDialog.svelte";
  import Workspace from "../lib/components/workspace/Workspace.svelte";
  import { LocalSelection } from "../lib/state/local.svelte";
  import { TOOLS } from "../lib/tools";
  import ToolFrame from "../lib/components/ToolFrame.svelte";
  import Dialogs from "../lib/components/Dialogs.svelte";
  import Paused from "../lib/components/Paused.svelte";
  import ServerStatus from "../lib/components/ServerStatus.svelte";
  import Toaster from "../lib/components/Toaster.svelte";
  import { toaster } from "../lib/toast";
  import { SessionStore } from "../lib/state/session.svelte";
  import { bindSession, reportUncaughtErrors } from "../lib/events";
  import { i18n } from "../lib/i18n.svelte";
  import { applyPrefs, loadPrefs, prefs } from "../lib/settings.svelte";
  import { m } from "../paraglide/messages.js";

  const transport = new McpHttpTransport();
  const client = new AnyfieldClient(transport);
  // Errors the page does not catch go to the session's log
  reportUncaughtErrors();

  /** A token in this browser, or the page is the OAuth redirect and can finish it. */
  function authPending(): boolean {
    if (transport.loggedIn) return true;
    const params = new URLSearchParams(location.search);
    return params.has("code") && !!transport.auth.codeVerifierOrNull();
  }

  let path = $state(location.pathname);
  /** `checking`: a stored token or the return from the login is being confirmed.
   * `in`: list_projects answered. `out`: the login button. */
  let phase = $state<"out" | "checking" | "in">(authPending() ? "checking" : "out");
  /** The login redirect is handled (onMount): only then confirm a stored token. */
  let ready = $state(false);
  let error = $state<string | null>(null);
  let confirming = false;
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
  // The projects tool on `/`: opening a session stays on this page
  const projectsSel = new LocalSelection(client);
  projectsSel.navigate = (key) => go(`/s/${key}`);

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

  function go(to: string) {
    history.pushState(null, "", to);
    path = to;
  }

  // Home, with a token: confirm it (a refresh can take a moment) before the tool.
  // No token: leave the button; calling list_projects would send the browser to log in.
  $effect(() => {
    if (!ready || sessionKey || phase !== "checking" || !transport.loggedIn) return;
    void confirmLogin();
  });

  /** Ask for the projects. Success: show the tool. A redirect to the login stays on
   * the spinner. Anything else: the button again. On the local test server the call
   * succeeds without a token, so the click counts as logged in until reload. */
  async function confirmLogin() {
    if (confirming || phase === "in") return;
    confirming = true;
    error = null;
    const listed = client.projects();
    // Joins the load `projects()` just started, so the token is checked once
    await listed.refresh(false);
    confirming = false;
    if (!listed.error) phase = "in";
    else if (listed.error !== new LoginRedirect().message) {
      error = listed.error;
      phase = "out";
    }
  }

  function login() {
    if (phase === "checking") return;
    phase = "checking";
    void confirmLogin();
  }

  function logout() {
    transport.logout();
    client.forgetUser();
    phase = "out";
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
    void (async () => {
      try {
        await transport.completeLogin();
      } catch (e) {
        if (!(e instanceof LoginRedirect)) error = e instanceof Error ? e.message : String(e);
      }
      path = location.pathname;
      ready = true;
      // The code was not a login (or it failed): the spinner would never finish
      if (!transport.loggedIn && phase === "checking") phase = "out";
      // The settings: this browser's, then the user's (with a login)
      await loadPrefs(client, true);
    })();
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
    <main class="mx-auto flex w-full max-w-xl flex-col items-center gap-2 p-6">
      <h1 class="font-dongle text-center text-8xl leading-none text-text">anyfield</h1>
      <ToolFrame name="home" class="w-full">
        {#if phase === "in"}
          <Home sel={projectsSel} onlogout={logout} />
        {:else}
          <div class="flex min-h-36 items-center justify-center p-6">
            <button
              class="btn preset-outlined-surface-300-700"
              onclick={login}
              disabled={phase === "checking"}
              aria-busy={phase === "checking"}
            >
              {#if phase === "checking"}<LoaderCircle class="size-4 animate-spin" aria-hidden="true" />{/if}
              {phase === "checking" ? m.app_logging_in() : m.app_login()}
            </button>
          </div>
        {/if}
        {#if error}<p class="px-2 pb-2 text-center text-sm text-red-400">{error}</p>{/if}
      </ToolFrame>
    </main>
  {/if}
</div>
{/key}
<Paused />
<Toaster />
<Dialogs />
