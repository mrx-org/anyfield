<script lang="ts">
  // The AI chat (website, with a session): messages go to a Cursor Cloud Agent that
  // works in this session through anyfield's MCP tools (lib/agent.ts, backend agent.py),
  // so its changes show up in the other tools like the user's own. Answers stream in;
  // the agent's tool calls are compact rows that open to show their arguments and
  // result. Enter sends, Shift+Enter is a new line. One run at a time: while the agent
  // works, the button stops it.
  // The chats belong to the session (state `chats`, transcripts in the CAS: save_chat
  // after every answer, get_chat), so every browser of the session sees them; a chat
  // another browser writes to is loaded again. The Cursor API key stays in this browser:
  // reading a chat needs none, writing in it does.
  import Bot from "@lucide/svelte/icons/bot";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import KeyRound from "@lucide/svelte/icons/key-round";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import Send from "@lucide/svelte/icons/send";
  import Square from "@lucide/svelte/icons/square";
  import SquarePen from "@lucide/svelte/icons/square-pen";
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
    type Model,
  } from "../../agent";
  import { askConfirm, askText } from "../../dialog.svelte";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";
  import type { Chat } from "../../types";
  import Markdown from "../Markdown.svelte";

  let { sel }: { sel: Selection } = $props();

  const session = $derived(sel.sessionKey);
  // svelte-ignore state_referenced_locally
  const agents = new AgentClient(sel.client.transport, cursorKey.get);
  // Only the website has a login to hand on (Transport.bearer); a chat (MCP App) has its own AI
  // svelte-ignore state_referenced_locally
  const available = !!sel.client.transport.bearer;

  const chats = $derived<Chat[]>(sel.state?.chats ?? []);
  let hasKey = $state(!!cursorKey.get());
  /** The chat shown: its agent; null: a new chat (no message yet). */
  let agentId = $state<string | null>(null);
  let items = $state<ChatItem[]>([]);
  /** The transcript shown (its hash in the CAS), to notice when another browser wrote to it. */
  let shownSha: string | null = null;
  let loading = $state(false);
  let model = $state<string | null>(chatPrefs.model());
  let models = $state<Model[]>([]);
  let text = $state("");
  let run = $state<{ id: string; abort: AbortController } | null>(null);
  let list = $state<HTMLElement>();

  // Once the session is loaded: take over a chat this browser kept before chats were in
  // the session, then show the chat last open here (or the newest)
  let started = false;
  $effect(() => {
    if (!session || !sel.state || started) return;
    started = true;
    void start(session, sel.state.chats);
  });

  async function start(key: string, known: Chat[]) {
    const old = legacyChat(key);
    if (old && !known.some((c) => c.agent_id === old.agentId)) {
      try {
        await sel.client.saveChat(key, old.agentId, forSaving(old.items), chatTitle(old.items));
        chatPrefs.setCurrent(key, old.agentId);
        await sel.refresh?.();
      } catch {
        // stays in this browser; tried again next time
        return void open(known.at(-1)?.agent_id ?? null);
      }
    }
    if (old) forgetLegacyChat(key);
    const now = sel.state?.chats ?? known;
    const want = chatPrefs.current(key);
    open(want === "" ? null : want && now.some((c) => c.agent_id === want) ? want : (now.at(-1)?.agent_id ?? null));
  }

  // The chat shown changed elsewhere (another browser, undo): load it again
  $effect(() => {
    const entry = chats.find((c) => c.agent_id === agentId);
    if (!entry || run || entry.sha256 === shownSha) return;
    void load(entry);
  });

  function open(id: string | null) {
    if (run || !session) return;
    agentId = id;
    items = [];
    shownSha = null;
    chatPrefs.setCurrent(session, id ?? "");
    const entry = chats.find((c) => c.agent_id === id);
    if (entry) void load(entry);
  }

  async function load(entry: Chat) {
    if (!session) return;
    shownSha = entry.sha256;
    loading = true;
    try {
      const chat = await sel.client.getChat(session, entry.agent_id);
      if (agentId === entry.agent_id && !run) items = chat.items as ChatItem[];
    } catch (e) {
      shownSha = null;
      toaster.error({ title: m.chat_not_loaded(), description: e instanceof Error ? e.message : String(e) });
    } finally {
      loading = false;
    }
  }

  /** Store the chat in the session (after every answer). */
  async function persist(key: string, id: string) {
    if (!items.length) return;
    try {
      const saved = await sel.client.saveChat(key, id, forSaving($state.snapshot(items)), chatTitle(items));
      if (agentId === id) shownSha = saved.sha256;
      void sel.refresh?.();
    } catch (e) {
      toaster.error({ title: m.chat_not_saved(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  // The models to choose from for a new chat, once there is a key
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

  async function enterKey(): Promise<boolean> {
    const key = await askText({
      title: m.chat_key_title(),
      message: m.chat_key_message(),
      input: "",
      placeholder: m.chat_key_placeholder(),
      confirm: m.chat_key_save(),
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
    items = [...items, { kind: "user", text: message }];
    let id = agentId;
    try {
      let runId: string;
      if (id) {
        runId = await agents.send(id, message);
      } else {
        const created = await agents.create(briefing(key, message), model);
        id = agentId = created.agentId;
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
      await sel.client.deleteChat(key, id);
      await sel.refresh?.();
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
        disabled={!!run}
        value={agentId ?? ""}
        onchange={(e) => open(e.currentTarget.value || null)}
      >
        <option value="">{m.chat_new()}</option>
        {#each [...chats].reverse() as chat (chat.agent_id)}
          <option value={chat.agent_id}>{chat.title || m.chat_untitled()}</option>
        {/each}
        {#if agentId && !chats.some((c) => c.agent_id === agentId)}
          <option value={agentId}>{chatTitle(items) || m.chat_untitled()}</option>
        {/if}
      </select>
      {#if !agentId}
        <select
          class="select select-sm w-auto max-w-40 text-xs"
          aria-label={m.chat_model()}
          title={m.chat_model()}
          disabled={!hasKey || !!run}
          value={model ?? ""}
          onchange={(e) => {
            model = e.currentTarget.value || null;
            chatPrefs.setModel(model);
          }}
        >
          <option value="">{m.chat_model_default()}</option>
          {#each models as mod (mod.id)}
            <option value={mod.id}>{mod.displayName ?? mod.id}</option>
          {/each}
          {#if model && !models.some((mod) => mod.id === model)}
            <option value={model}>{model}</option>
          {/if}
        </select>
      {/if}
      <span class="flex-1"></span>
      {#if loading}<LoaderCircle class="size-4 animate-spin text-muted" aria-hidden="true" />{/if}
      <button type="button" class="btn-icon btn-icon-sm hover:preset-tonal" title={m.chat_key_title()} aria-label={m.chat_key_title()} onclick={enterKey}>
        <KeyRound class="size-4" aria-hidden="true" />
      </button>
      <button
        type="button"
        class="btn-icon btn-icon-sm hover:preset-tonal"
        title={m.chat_new()}
        aria-label={m.chat_new()}
        disabled={!!run || !agentId}
        onclick={() => open(null)}
      >
        <SquarePen class="size-4" aria-hidden="true" />
      </button>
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
        <div class="m-auto flex max-w-sm flex-col items-center gap-2 text-center text-muted">
          <Bot class="size-8" aria-hidden="true" />
          <p>{m.chat_empty()}</p>
          {#if hasKey}
            <p class="text-xs">
              {m.chat_key_stored()}
              <button type="button" class="anchor" onclick={forgetKey}>{m.chat_key_forget()}</button>
            </p>
          {:else}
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

    <div class="flex items-end gap-2 border-t border-surface-200-800 p-2">
      <textarea
        bind:value={text}
        class="textarea max-h-40 min-h-10 flex-1 resize-y"
        rows="2"
        placeholder={m.chat_placeholder()}
        aria-label={m.chat_placeholder()}
        onkeydown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
            e.preventDefault();
            void send();
          }
        }}
      ></textarea>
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
{/if}
