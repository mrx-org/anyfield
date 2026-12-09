<script lang="ts">
  // Standalone web app: `/` is the projects tool once you are logged in, otherwise
  // only a login button. `/s/{key}` opens a session (the key is enough, no login).
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import { onMount } from "svelte";
  import { AnyfieldClient } from "../lib/client/anyfield";
  import { LoginRedirect, McpHttpTransport } from "../lib/client/mcp-http";
  import Home from "../lib/components/home/Home.svelte";
  import Workspace from "../lib/components/workspace/Workspace.svelte";
  import { LocalSelection } from "../lib/state/local.svelte";
  import ToolFrame from "../lib/components/ToolFrame.svelte";
  import Dialogs from "../lib/components/Dialogs.svelte";
  import Paused from "../lib/components/Paused.svelte";
  import ServerStatus from "../lib/components/ServerStatus.svelte";
  import Toaster from "../lib/components/Toaster.svelte";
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

  const sessionKey = $derived(path.match(/^\/s\/([^/]+)/)?.[1] ?? null);
  let store = $state<SessionStore | null>(null);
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
    {/if}
    <div class="ml-auto"><ServerStatus {client} /></div>
  </header>

  {#if sessionKey && store}
    <!-- The workspace: the session's tools in panels. Home opens from its user button. -->
    <main class="min-h-0 flex-1 p-1">
      <ToolFrame name="workspace" class="h-full">
        {#key store}<Workspace sel={store} onlogout={logout} />{/key}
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
