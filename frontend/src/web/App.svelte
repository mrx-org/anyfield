<script lang="ts">
  // Standalone web app: `/` is the projects tool once you are logged in, otherwise
  // a login button and the info (legal notice), which need no login. `/s/{key}` opens
  // a session: without a login the page goes to log in first and comes back.
  import Info from "@lucide/svelte/icons/info";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import { onMount } from "svelte";
  import { AnyfieldClient } from "../lib/client/anyfield";
  import { LoginRedirect, McpHttpTransport } from "../lib/client/mcp-http";
  import Home from "../lib/components/home/Home.svelte";
  import Workspace from "../lib/components/workspace/Workspace.svelte";
  import { LocalSelection } from "../lib/state/local.svelte";
  import ToolFrame from "../lib/components/ToolFrame.svelte";
  import Dialogs from "../lib/components/Dialogs.svelte";
  import InfoDialog from "../lib/components/InfoDialog.svelte";
  import Paused from "../lib/components/Paused.svelte";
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
  /** A call went through (a token, or the local test server): the user's settings
   * load and a session page starts. */
  let authorized = $state(false);
  let authorizing = false;
  let showInfo = $state(false);

  const sessionKey = $derived(path.match(/^\/s\/([^/]+)/)?.[1] ?? null);
  let store = $state<SessionStore | null>(null);
  // The projects tool on `/`: opening a session stays on this page
  const projectsSel = new LocalSelection(client);
  projectsSel.navigate = (key) => go(`/s/${key}`);

  // The session this page shows: named in every tool call, for its log
  $effect(() => bindSession(client, sessionKey));

  // A session page: log in first (the browser leaves and comes back here), then start
  $effect(() => {
    if (!ready || !sessionKey || authorized) return;
    void authorize();
  });

  $effect(() => {
    if (!sessionKey || !authorized) return;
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
    if (!listed.error) {
      phase = "in";
      void authorize();
    } else if (listed.error !== new LoginRedirect().message) {
      error = listed.error;
      phase = "out";
    }
  }

  /** Make sure of a login (see `ensureLogin`), then load the user's settings. */
  async function authorize() {
    if (authorized || authorizing) return;
    authorizing = true;
    try {
      await transport.ensureLogin();
    } catch (e) {
      if (!(e instanceof LoginRedirect)) error = e instanceof Error ? e.message : String(e);
      return;
    } finally {
      authorizing = false;
    }
    authorized = true;
    void loadPrefs(client, true);
  }

  function login() {
    if (phase === "checking") return;
    phase = "checking";
    void confirmLogin();
  }

  function logout() {
    transport.logout();
    client.forgetUser();
    authorized = false;
    store = null;
    phase = "out";
    go("/");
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
      // This browser's settings; the user's once logged in (`authorize`)
      await loadPrefs(client, true, false);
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
  {#if sessionKey && store}
    <!-- The workspace fills the page. Home, from its user button, is the way back to `/`. -->
    <main class="min-h-0 flex-1">
      {#key store}<Workspace sel={store} onlogout={logout} onhome={() => go("/")} />{/key}
    </main>
  {:else if sessionKey}
    <!-- On the way to the login, or back from it -->
    <main class="flex flex-1 flex-col items-center justify-center gap-2 p-6" aria-busy={!error}>
      {#if error}
        <p class="text-center text-sm text-red-400">{error}</p>
      {:else}
        <LoaderCircle class="size-6 animate-spin text-muted" aria-hidden="true" />
        <p class="text-sm text-muted">{m.app_logging_in()}</p>
      {/if}
    </main>
  {:else}
    <main class="mx-auto flex w-full max-w-xl flex-col items-center gap-2 p-6">
      <h1 class="font-dongle text-center text-8xl leading-none text-text">anyfield</h1>
      <ToolFrame name="home" class="w-full">
        {#if phase === "in"}
          <Home sel={projectsSel} onlogout={logout} onhome={() => go("/")} />
        {:else}
          <div class="flex min-h-36 items-center justify-center gap-2 p-6">
            <button
              class="btn preset-outlined-surface-300-700"
              onclick={login}
              disabled={phase === "checking"}
              aria-busy={phase === "checking"}
            >
              {#if phase === "checking"}<LoaderCircle class="size-4 animate-spin" aria-hidden="true" />{/if}
              {phase === "checking" ? m.app_logging_in() : m.app_login()}
            </button>
            <button
              type="button"
              class="btn-icon hover:preset-tonal"
              onclick={() => (showInfo = true)}
              aria-haspopup="dialog"
              aria-label={m.info_title()}
              title={m.info_title()}
            >
              <Info class="size-4" aria-hidden="true" />
            </button>
          </div>
          <InfoDialog bind:open={showInfo} />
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
