<script lang="ts">
  // The AI chat (website, with a session): messages go to a Cursor Cloud Agent that
  // works in this session through anyfield's MCP tools (lib/agent.ts, backend agent.py),
  // so its changes show up in the other tools like the user's own. Answers stream in;
  // the agent's tool calls are compact rows that open to show their arguments and
  // result. Enter sends, Shift+Enter is a new line. One run at a time: while the agent
  // works, the button stops it. The model (with its settings) is chosen beside the button
  // (ModelMenu), also during a chat; each message keeps the model it was sent with, so a
  // chat opened again shows the model it runs on.
  // The chats are kept by anyfield, per user and session like the layout (list_chats,
  // save_chat after every answer, get_chat), so they open again in any browser; the list
  // is read again when the page gets the focus back, and a chat another browser wrote to
  // is loaded again. The Cursor API key stays in this browser: reading a chat needs
  // none, writing in it does. "Open in Cursor" shows the agent on Cursor's site.
  import Sparkles from "@lucide/svelte/icons/sparkles";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import ExternalLink from "@lucide/svelte/icons/external-link";
  import KeyRound from "@lucide/svelte/icons/key-round";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import Plus from "@lucide/svelte/icons/plus";
  import Send from "@lucide/svelte/icons/send";
  import Square from "@lucide/svelte/icons/square";
  import Trash2 from "@lucide/svelte/icons/trash-2";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import Wrench from "@lucide/svelte/icons/wrench";
  import { onDestroy, tick } from "svelte";
  import { m } from "../../../paraglide/messages.js";
  import {
    AgentClient,
    AgentError,
    applyEvent,
    briefing,
    type ChatItem,
    chatPrefs,
    chatTitle,
    cursorKey,
    forgetLegacyChat,
    forSaving,
    legacyChat,
  } from "../../agent";
  import { type Model, type ModelRef, refOf, resolve } from "../../chat-models";
  import { askConfirm, askText } from "../../dialog.svelte";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";
  import type { ChatEntry } from "../../types";
  import Markdown from "../Markdown.svelte";
  import ModelMenu from "./ModelMenu.svelte";

  let { sel }: { sel: Selection } = $props();

  const session = $derived(sel.sessionKey);
  // svelte-ignore state_referenced_locally
  const agents = new AgentClient(sel.client.transport, cursorKey.get);
  // Only the website has a login to hand on (Transport.bearer); a chat (MCP App) has its own AI
  // svelte-ignore state_referenced_locally
  const available = !!sel.client.transport.bearer;

  /** This user's chats in the session, oldest first. */
  let chats = $state<ChatEntry[]>([]);
  let hasKey = $state(!!cursorKey.get());
  /** The chat shown: its agent; null: a new chat (no message yet). */
  let agentId = $state<string | null>(null);
  const current = $derived(chats.find((c) => c.agent_id === agentId) ?? null);
  /** The agent's page at Cursor, when the list does not have it (yet). */
  let agentUrl = $state<string | null>(null);
  const url = $derived(current?.url ?? agentUrl);
  let items = $state<ChatItem[]>([]);
  /** The save shown (`updated`), to notice when another browser wrote to the chat. */
  let shownUpdated: number | null = null;
  let loading = $state(false);
  /** The model for the next message: the chat's last one, in a new chat the one last chosen. */
  let model = $state<ModelRef | null>(chatPrefs.model());
  let models = $state<Model[]>([]);
  const choice = $derived(resolve(models, model));
  let text = $state("");
  let run = $state<{ id: string; abort: AbortController } | null>(null);
  let list = $state<HTMLElement>();
  let input = $state<HTMLTextAreaElement>();

  /** Lines the input grows to before it scrolls. */
  const INPUT_LINES = 8;
  /** The input as tall as its text, up to INPUT_LINES lines, then it scrolls. */
  function fitInput(el: HTMLTextAreaElement) {
    const css = getComputedStyle(el);
    const line = parseFloat(css.lineHeight) || parseFloat(css.fontSize) * 1.5;
    const border = parseFloat(css.borderTopWidth) + parseFloat(css.borderBottomWidth);
    const max = INPUT_LINES * line + parseFloat(css.paddingTop) + parseFloat(css.paddingBottom) + border;
    el.style.height = "auto";
    const height = el.scrollHeight + border;
    el.style.height = `${Math.min(height, max)}px`;
    el.style.overflowY = height > max ? "auto" : "hidden";
  }

  // Again with every change of the text, and when the panel gets wider or narrower
  $effect(() => {
    void text;
    if (input) fitInput(input);
  });
  $effect(() => {
    const el = input;
    if (!el) return;
    let width = el.clientWidth;
    const observer = new ResizeObserver(() => {
      if (el.clientWidth === width) return; // its own height changed
      width = el.clientWidth;
      fitInput(el);
    });
    observer.observe(el);
    return () => observer.disconnect();
  });

  // At first: the list, a chat this browser kept before chats were kept by anyfield (taken
  // over once), then the chat last open here (or the newest)
  let started = false;
  $effect(() => {
    if (!session || started) return;
    started = true;
    void start(session);
  });

  async function start(key: string) {
    await reloadList(key, true);
    const old = legacyChat(key);
    if (old && !chats.some((c) => c.agent_id === old.agentId)) {
      try {
        chats = (await sel.client.saveChat(key, old.agentId, forSaving(old.items), chatTitle(old.items))).chats;
        chatPrefs.setCurrent(key, old.agentId);
        forgetLegacyChat(key);
      } catch {
        // stays in this browser; tried again next time
      }
    } else if (old) {
      forgetLegacyChat(key);
    }
    const want = chatPrefs.current(key);
    open(want === "" ? null : want && chats.some((c) => c.agent_id === want) ? want : (chats.at(-1)?.agent_id ?? null));
  }

  async function reloadList(key: string, report = false) {
    try {
      chats = (await sel.client.listChats(key)).chats;
    } catch (e) {
      if (report) toaster.error({ title: m.chat_not_loaded(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  // Another browser may have written meanwhile: read the list again when the page gets the focus
  $effect(() => {
    const key = session;
    if (!key) return;
    const onFocus = () => {
      if (!run) void reloadList(key);
    };
    addEventListener("focus", onFocus);
    return () => removeEventListener("focus", onFocus);
  });

  // The chat shown is loaded, and again when it was saved elsewhere
  $effect(() => {
    const entry = current;
    if (!entry || run || entry.updated === shownUpdated) return;
    void load(entry);
  });

  // The agent's page at Cursor for a chat the list has none for
  $effect(() => {
    const id = agentId;
    if (!id || current?.url || agentUrl || !hasKey) return;
    agents
      .url(id)
      .then((u) => {
        if (agentId === id) agentUrl = u;
      })
      .catch(() => {}); // no link then
  });

  function open(id: string | null) {
    if (run || !session) return;
    agentId = id;
    agentUrl = null;
    items = [];
    model = chatPrefs.model(); // until the chat is loaded
    shownUpdated = null;
    chatPrefs.setCurrent(session, id ?? "");
  }

  async function load(entry: ChatEntry) {
    if (!session) return;
    shownUpdated = entry.updated;
    loading = true;
    try {
      const chat = await sel.client.getChat(session, entry.agent_id);
      if (agentId === entry.agent_id && !run) {
        items = chat.items as ChatItem[];
        model = lastModel(items) ?? model;
      }
    } catch (e) {
      toaster.error({ title: m.chat_not_loaded(), description: e instanceof Error ? e.message : String(e) });
    } finally {
      loading = false;
    }
  }

  /** The model of the chat's last message that names one. */
  function lastModel(list: ChatItem[]): ModelRef | null {
    for (let i = list.length - 1; i >= 0; i--) {
      const item = list[i];
      if (item.kind === "user" && item.model) return item.model;
    }
    return null;
  }

  /** Let anyfield keep the chat (after every answer). */
  async function persist(key: string, id: string) {
    if (!items.length) return;
    try {
      const saved = await sel.client.saveChat(key, id, forSaving($state.snapshot(items)), chatTitle(items), agentUrl);
      if (agentId === id) shownUpdated = saved.chats.find((c) => c.agent_id === id)?.updated ?? shownUpdated;
      chats = saved.chats;
    } catch (e) {
      toaster.error({ title: m.chat_not_saved(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  // The models to choose from, once there is a key
  $effect(() => {
    if (!hasKey || !available || models.length) return;
    agents
      .models()
      .then((list) => (models = list))
      .catch(() => {}); // the default model works without the list
  });

  // Follow the end of the chat
  $effect(() => {
    void items.length;
    void items.at(-1);
    void tick().then(() => {
      if (list) list.scrollTop = list.scrollHeight;
    });
  });

  onDestroy(() => run?.abort.abort());

  /** The key shortened to show which one is set: "grok_fd7…aeab". */
  const shortKey = (key: string) => (key.length > 14 ? `${key.slice(0, 8)}…${key.slice(-4)}` : "…");

  async function enterKey(): Promise<boolean> {
    const key = await askText({
      title: m.chat_key_title(),
      message: m.chat_key_message(),
      input: "",
      placeholder: hasKey ? m.chat_key_replace({ key: shortKey(cursorKey.get() ?? "") }) : m.chat_key_placeholder(),
      confirm: m.chat_key_save(),
      ...(hasKey ? { extra: { label: m.chat_key_delete(), run: forgetKey } } : {}),
    });
    if (!key) return false;
    cursorKey.set(key);
    hasKey = true;
    models = [];
    return true;
  }

  function forgetKey() {
    cursorKey.forget();
    hasKey = false;
    models = [];
  }

  async function send() {
    const message = text.trim();
    const key = session;
    if (!message || run || !key || loading) return;
    if (!cursorKey.get() && !(await enterKey())) return;
    const abort = new AbortController();
    run = { id: "", abort };
    text = "";
    const ref = choice ? refOf(choice) : model;
    items = [...items, { kind: "user", text: message, ...(ref ? { model: ref } : {}) }];
    let id = agentId;
    try {
      let runId: string;
      if (id) {
        runId = await agents.send(id, message, ref);
      } else {
        const created = await agents.create(briefing(key, message), ref);
        id = agentId = created.agentId;
        agentUrl = created.url;
        chatPrefs.setCurrent(key, id);
        runId = created.runId;
        void persist(key, id); // in the list at once
      }
      run = { id: runId, abort };
      for await (const ev of agents.stream(id, runId, abort.signal)) {
        items = applyEvent(items, ev);
      }
    } catch (e) {
      if (!abort.signal.aborted) fail(e);
    } finally {
      run = null;
      if (id) await persist(key, id);
    }
  }

  function fail(e: unknown) {
    if (e instanceof AgentError && e.code === "agent_busy") {
      toaster.warning({ title: m.chat_busy() });
      return;
    }
    if (e instanceof AgentError && e.status === 401 && e.code !== "no_key") {
      // Cursor refused the key (anyfield's own login would have sent the page to log in)
      toaster.error({ title: m.chat_key_rejected(), description: e.message });
      return;
    }
    const message = e instanceof AgentError && e.status === 404 && agentId ? m.chat_agent_gone() : e instanceof Error ? e.message : String(e);
    items = [...items, { kind: "error", text: message }];
  }

  async function stop() {
    const current = run;
    if (!current || !agentId) return;
    current.abort.abort();
    if (current.id) await agents.cancel(agentId, current.id).catch(() => {});
  }

  async function remove() {
    const key = session;
    const id = agentId;
    if (!key || !id || run) return;
    if (!(await askConfirm({ title: m.chat_delete_title(), message: m.chat_delete_message(), confirm: m.chat_delete(), danger: true })))
      return;
    try {
      chats = (await sel.client.deleteChat(key, id)).chats;
      open(null);
    } catch (e) {
      toaster.error({ title: m.chat_not_saved(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  const json = (value: unknown) => {
    const s = typeof value === "string" ? value : JSON.stringify(value, null, 2);
    return s && s.length > 4000 ? `${s.slice(0, 4000)} …` : s;
  };
</script>

{#if !session}
  <p class="p-2 text-xs text-muted">{m.workspace_needs_session({ tool: "chat" })}</p>
{:else if !available}
  <p class="p-2 text-sm text-muted">{m.chat_only_website()}</p>
{:else}
  <div class="flex h-full min-h-0 flex-col text-sm">
    <div class="flex items-center gap-2 border-b border-surface-200-800 px-2 py-1">
      <select
        class="select select-sm w-auto min-w-0 max-w-64 flex-1 text-xs"
        aria-label={m.chat_list()}
        disabled={!!run || (!chats.length && !agentId)}
        value={agentId ?? ""}
        onchange={(e) => open(e.currentTarget.value || null)}
      >
        <!-- A new chat is started with the button beside, not chosen here -->
        {#if !agentId}<option value="" hidden>{m.chat_new()}</option>{/if}
        {#each [...chats].reverse() as chat (chat.agent_id)}
          <option value={chat.agent_id}>{chat.title || m.chat_untitled()}</option>
        {/each}
        {#if agentId && !chats.some((c) => c.agent_id === agentId)}
          <option value={agentId}>{chatTitle(items) || m.chat_untitled()}</option>
        {/if}
      </select>
      <button
        type="button"
        class="btn-icon btn-icon-sm hover:preset-tonal"
        title={m.chat_new()}
        aria-label={m.chat_new()}
        disabled={!!run || !agentId}
        onclick={() => open(null)}
      >
        <Plus class="size-4" aria-hidden="true" />
      </button>
      <span class="flex-1"></span>
      {#if loading}<LoaderCircle class="size-4 animate-spin text-muted" aria-hidden="true" />{/if}
      {#if url}
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          class="btn-icon btn-icon-sm hover:preset-tonal"
          title={m.chat_open_cursor()}
          aria-label={m.chat_open_cursor()}
          onclick={(e) => {
            const open = sel.client.openLink;
            if (open) {
              e.preventDefault();
              void open(url);
            }
          }}
        >
          <ExternalLink class="size-4" aria-hidden="true" />
        </a>
      {/if}
      <button
        type="button"
        class="btn-icon btn-icon-sm hover:preset-tonal"
        title={m.chat_delete()}
        aria-label={m.chat_delete()}
        disabled={!!run || !chats.some((c) => c.agent_id === agentId)}
        onclick={remove}
      >
        <Trash2 class="size-4" aria-hidden="true" />
      </button>
    </div>

    <div bind:this={list} class="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto p-2">
      {#if !items.length && !loading}
        <div class="m-auto flex max-w-sm flex-col items-center gap-4 text-center text-muted">
          <Sparkles class="size-8" aria-hidden="true" />
          <p>{m.chat_empty()}</p>
          {#if !hasKey}
            <button type="button" class="btn btn-sm preset-tonal" onclick={enterKey}>
              <KeyRound class="size-4" aria-hidden="true" />
              {m.chat_key_enter()}
            </button>
          {/if}
          <p class="text-xs">{m.chat_privacy()}</p>
        </div>
      {/if}
      {#each items as item, i (i)}
        {#if item.kind === "user"}
          <div class="max-w-[85%] self-end whitespace-pre-wrap rounded-container preset-tonal-primary px-3 py-2">{item.text}</div>
        {:else if item.kind === "assistant"}
          <Markdown source={item.text} openLink={sel.client.openLink} class="max-w-full" />
        {:else if item.kind === "tool"}
          <details class="group text-xs text-muted">
            <summary class="flex cursor-pointer list-none items-center gap-1">
              <ChevronRight class="size-3 transition-transform group-open:rotate-90" aria-hidden="true" />
              {#if item.done}
                <Wrench class="size-3" aria-hidden="true" />
              {:else}
                <LoaderCircle class="size-3 animate-spin" aria-hidden="true" />
              {/if}
              <span class="font-mono">{item.name}</span>
            </summary>
            {#if item.args !== undefined}
              <pre class="pre mt-1 max-h-48 overflow-auto text-[11px]">{json(item.args)}</pre>
            {/if}
            {#if item.result !== undefined}
              <pre class="pre mt-1 max-h-48 overflow-auto text-[11px]">{json(item.result)}</pre>
            {/if}
          </details>
        {:else}
          <p class="flex items-start gap-1 text-error-600-400">
            <TriangleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span class="whitespace-pre-wrap">{item.text}</span>
          </p>
        {/if}
      {/each}
      {#if run && items.at(-1)?.kind !== "assistant"}
        <p class="flex items-center gap-1 text-xs text-muted">
          <LoaderCircle class="size-3 animate-spin" aria-hidden="true" />
          {run.id ? m.chat_working() : agentId ? m.chat_sending() : m.chat_starting()}
        </p>
      {/if}
    </div>

    <div class="flex flex-col gap-1 border-t border-surface-200-800 p-2">
      <textarea
        bind:this={input}
        bind:value={text}
        class="textarea resize-none"
        rows="1"
        placeholder={m.chat_placeholder()}
        aria-label={m.chat_placeholder()}
        onkeydown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
            e.preventDefault();
            void send();
          }
        }}
      ></textarea>
      <div class="flex items-center gap-2">
        <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" title={m.chat_key_title()} aria-label={m.chat_key_title()} onclick={enterKey}>
          <KeyRound class="size-4" aria-hidden="true" />
        </button>
        <span class="flex-1"></span>
        <ModelMenu
          {models}
          {choice}
          disabled={!!run}
          onlocked={hasKey ? undefined : () => void enterKey()}
          onchange={(c) => {
            model = refOf(c);
            chatPrefs.setModel(model);
          }}
        />
        {#if run}
          <button type="button" class="btn-icon preset-tonal-error" title={m.chat_stop()} aria-label={m.chat_stop()} onclick={stop}>
            <Square class="size-4" aria-hidden="true" />
          </button>
        {:else}
          <button
            type="button"
            class="btn-icon preset-filled-primary-500"
            title={m.chat_send()}
            aria-label={m.chat_send()}
            disabled={!text.trim()}
            onclick={send}
          >
            <Send class="size-4" aria-hidden="true" />
          </button>
        {/if}
      </div>
    </div>
  </div>
{/if}
