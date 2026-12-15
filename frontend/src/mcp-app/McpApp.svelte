<script lang="ts">
  // Shell of every anyfield MCP App: connects to the host and binds `tool` to a
  // Selection. With a `session_key` in the tool call: the session (shared with
  // the website and the AI). Without: a local selection; every change updates
  // the chat's model context, and "In den Chat" sends the choice as a message.
  // No frame of its own and `prefersBorder: false` (backend): the chat's card is the
  // frame. The host's safe-area insets (mobile) become padding. Every app offers
  // fullscreen (`availableDisplayModes`); a button asks for it where the host allows
  // it (the workspace has its own in its bar).
  // The app is as tall as its content: the SDK reports that height to the host
  // (`ui/notifications/size-changed`, autoResize). Only a height or maxHeight the
  // host gives (`containerDimensions`) limits it; then the content scrolls inside.
  // Language, colour theme, light/dark, chat colours: the user's settings
  // (get_user_settings), else the chat's language and light/dark, the browser's, English.
  import { App, applyHostFonts, applyHostStyleVariables, type McpUiHostContext } from "@modelcontextprotocol/ext-apps";
  import { onDestroy, type Component } from "svelte";
  import { AnyfieldClient } from "../lib/client/anyfield";
  import { McpAppTransport } from "../lib/client/mcp-app";
  import Maximize2 from "@lucide/svelte/icons/maximize-2";
  import Minimize2 from "@lucide/svelte/icons/minimize-2";
  import Dialogs from "../lib/components/Dialogs.svelte";
  import Paused from "../lib/components/Paused.svelte";
  import ServerStatus from "../lib/components/ServerStatus.svelte";
  import Toaster from "../lib/components/Toaster.svelte";
  import { LocalSelection } from "../lib/state/local.svelte";
  import type { Selection } from "../lib/state/selection";
  import { SessionStore } from "../lib/state/session.svelte";
  import type { Session, State } from "../lib/types";
  import { bindSession, reportUncaughtErrors } from "../lib/events";
  import { i18n } from "../lib/i18n.svelte";
  import { applyPrefs, chatTheme, loadPrefs, prefs } from "../lib/settings.svelte";
  import { m } from "../paraglide/messages.js";

  let {
    name,
    toolName,
    tool,
    summary,
  }: {
    name: string;
    /** Shown on the frame: the MCP tool that opens this app, without `open_`. */
    toolName: string;
    /** Gets the Selection and the tool call's other arguments as props (its options). */
    tool: Component<{ sel: Selection } & Record<string, unknown>>;
    /** What goes back to the chat without a session; none: the tool needs no footer
     * (e.g. the file tools, which talk to the chat themselves). */
    summary?: (state: State, options: Record<string, unknown>) => string;
  } = $props();

  // svelte-ignore state_referenced_locally
  const app = new App({ name, version: "0.1.0" }, { availableDisplayModes: ["inline", "fullscreen"] });
  // Everything towards the chat goes through the transport, as in the components
  // svelte-ignore state_referenced_locally
  const transport = new McpAppTransport(app, name, toolName);
  const client = new AnyfieldClient(transport);
  // Errors the app does not catch go to the session's log
  reportUncaughtErrors();
  let sel = $state<Selection | null>(null);
  /** The tool call's arguments but the session key: options of the tool (e.g. mode). */
  let options = $state<Record<string, unknown>>({});
  /** The workspace's arrangement: the one `open_workspace` normalized and returned
   * (wins over the raw argument), then the user's changes without a session. Kept
   * here, so a new language (which renders the tool anew) does not reset it. */
  let openedLayout = $state<unknown>(undefined);
  /** The options with the current arrangement: what the summary describes. */
  const current = $derived(openedLayout !== undefined ? { ...options, layout: openedLayout } : options);
  let error = $state<string | null>(null);
  let sent = $state(false);
  let container = $state<McpUiHostContext["containerDimensions"]>(undefined);
  let insets = $state<McpUiHostContext["safeAreaInsets"]>(undefined);
  let fullscreen = $state({ available: false, active: false });
  /** ServerStatus shows a notice: the bar above the tool is needed. */
  const starting = $derived(client.status.anyfield === "starting" || client.status.gateway === "starting");
  /** The workspace has its own fullscreen button in its bar. */
  const fullscreenButton = $derived(fullscreen.available && toolName !== "workspace");
  /** The host's limit on our height and its safe area, as inline style ("" = as tall as the content). */
  const sizeStyle = $derived(
    [
      container && "height" in container
        ? `height: ${container.height}px`
        : container?.maxHeight
          ? `max-height: ${container.maxHeight}px`
          : "",
      insets
        ? `padding: ${insets.top}px ${insets.right}px ${insets.bottom}px ${insets.left}px`
        : "",
    ]
      .filter(Boolean)
      .join("; "),
  );

  async function toggleFullscreen() {
    try {
      await transport.setFullscreen(!fullscreen.active);
    } catch {
      // the host said no: the button stays as it is
    }
    fullscreen = transport.fullscreen();
  }

  applyPrefs();

  function openSession(key: string) {
    if (sel?.sessionKey === key) return;
    if (sel instanceof SessionStore) sel.stop();
    // Named in every tool call, for the session's log
    bindSession(client, key);
    const store = new SessionStore(client, key);
    // The history tool switches sessions: in the chat, this app shows the other one
    store.navigate = openSession;
    store.start();
    sel = store;
  }

  function openLocal(initial?: State) {
    if (sel instanceof LocalSelection) {
      if (initial) sel.state = structuredClone(initial);
      return;
    }
    sel = new LocalSelection(client, initial, (state) => {
      sent = false;
      if (!summary) return;
      transport.setChatContext(summary(state, current)).catch(() => {});
    });
  }

  /** Without a session the workspace reports its arrangement here (with one it stores it). */
  function onlayout(layout: unknown) {
    openedLayout = layout;
    sent = false;
    if (sel?.state && summary) transport.setChatContext(summary(sel.state, current)).catch(() => {});
  }

  async function sendToChat() {
    if (!sel?.state || !summary) return;
    try {
      await transport.sendToChat(summary(sel.state, current));
      sent = true;
    } catch {
      sent = false;
    }
  }

  // Register before connect(): the host may send these right after the handshake.
  // Without a session the local selection starts from the tool result's state (e.g.
  // the phantom the preview was opened for), so it opens only once that arrives.
  app.ontoolinput = (params) => {
    const { session_key: _, ...rest } = params.arguments ?? {};
    options = rest;
    const key = params.arguments?.session_key;
    if (typeof key === "string" && key) openSession(key);
  };
  app.ontoolresult = (result) => {
    const r = result.structuredContent as (Partial<Session> & { state?: State; layout?: unknown }) | undefined;
    if (result.isError) {
      error = result.content?.map((c) => ("text" in c ? c.text : "")).join("\n") || "Error";
    } else if (r?.key) {
      if (r && "layout" in r) openedLayout = r.layout;
      openSession(r.key);
      if (sel instanceof SessionStore) sel.accept(r as Session);
    } else {
      if (r && "layout" in r) openedLayout = r.layout;
      openLocal(r?.state);
    }
  };
  // The chat's language and light/dark (used where the user's settings leave them open)
  // and, where it sends them, its colours and fonts (with the setting "chat colours").
  function applyHost(ctx: Partial<McpUiHostContext> | undefined) {
    if (!ctx) return;
    if (ctx.locale !== undefined || ctx.theme !== undefined) {
      prefs.host = {
        locale: ctx.locale ?? prefs.host.locale,
        dark: ctx.theme ? ctx.theme === "dark" : prefs.host.dark,
      };
      applyPrefs();
    }
    // The chat's colours: only used with the setting "chat colours" (app.css, chat-theme)
    if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
    if (ctx.styles?.css?.fonts && chatTheme()) applyHostFonts(ctx.styles.css.fonts);
    if (ctx.containerDimensions) container = ctx.containerDimensions;
    if (ctx.safeAreaInsets) insets = ctx.safeAreaInsets;
    if (ctx.availableDisplayModes || ctx.displayMode) fullscreen = transport.fullscreen();
  }
  app.onhostcontextchanged = applyHost;
  app.connect().then(
    () => {
      applyHost(app.getHostContext());
      void loadPrefs(client, false);
    },
    (e) => (error = String(e)),
  );

  onDestroy(() => {
    if (sel instanceof SessionStore) sel.stop();
  });

  const Tool = $derived(tool);
</script>

<div class="flex w-full flex-col" style={sizeStyle}>
  {#if fullscreenButton || starting}<div class="flex items-center justify-end gap-1">
    <ServerStatus {client} />
    {#if fullscreenButton}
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
  </div>{/if}
  <div class="flex min-h-0 min-w-0 flex-1 flex-col">
    {#if sel}
      <!-- Messages read the locale when called: a new language renders the tool anew -->
      {#key i18n.locale}<div class="min-h-0 min-w-0 flex-1 overflow-y-auto"><Tool {sel} {...current} {onlayout} /></div>{/key}
      {#if !sel.sessionKey && summary}
        <footer class="flex items-center gap-2 border-t border-border bg-panel px-3 py-2 text-xs">
          <span class="min-w-0 flex-1 truncate text-muted" title={sel.state ? summary(sel.state, current) : ""}>
            {sel.state ? summary(sel.state, current) : ""}
          </span>
          <button class="btn btn-sm preset-filled-primary-500 shrink-0" onclick={sendToChat}>
            {sent ? m.mcp_sent() : m.mcp_send()}
          </button>
        </footer>
      {/if}
    {:else}
      <p class="p-4 text-sm text-muted">{error ?? m.mcp_waiting()}</p>
    {/if}
  </div>
</div>
<Paused />
<Toaster />
<Dialogs grow />
