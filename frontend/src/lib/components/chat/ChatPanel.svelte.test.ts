// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { m } from "../../../paraglide/messages.js";
import { dialogs } from "../../dialog.svelte";
import { DEFAULT_STATE } from "../../state/patch";
import type { Selection } from "../../state/selection";
import type { ChatEntry } from "../../types";
import ChatPanel from "./ChatPanel.svelte";

const URL = "https://cursor.com/agents?id=bc-new";
let transcripts: Record<string, unknown[]>;

/** anyfield's chat tools on a list in memory (the store). */
function setup(initial: ChatEntry[]) {
  let chats = structuredClone(initial);
  let time = 100;
  const client = {
    transport: { bearer: async () => null, callTool: async () => ({}) },
    openLink: undefined,
    listChats: vi.fn(async () => ({ chats: structuredClone(chats) })),
    getChat: vi.fn(async (_key: string, id: string) => ({
      ...chats.find((c) => c.agent_id === id)!,
      items: transcripts[id],
    })),
    saveChat: vi.fn(async (_key: string, id: string, items: unknown[], title: string, url: string | null = null) => {
      transcripts[id] = items;
      const old = chats.find((c) => c.agent_id === id);
      const entry = { agent_id: id, title, url: url ?? old?.url ?? null, updated: ++time };
      chats = old ? chats.map((c) => (c === old ? entry : c)) : [...chats, entry];
      return { chats: structuredClone(chats) };
    }),
    deleteChat: vi.fn(async (_key: string, id: string) => {
      chats = chats.filter((c) => c.agent_id !== id);
      return { chats: structuredClone(chats) };
    }),
  };
  const sel = { client, state: structuredClone(DEFAULT_STATE), error: null, sessionKey: "s1", rev: 1 } as unknown as Selection;
  render(ChatPanel, { sel });
  /** Another browser saves the chat. */
  const elsewhere = (id: string, items: unknown[]) => {
    transcripts[id] = items;
    chats = chats.map((c) => (c.agent_id === id ? { ...c, updated: ++time } : c));
  };
  return { client, elsewhere };
}

const OLD: ChatEntry = { agent_id: "bc-old", title: "Erste Frage", url: null, updated: 1 };
const NEW: ChatEntry = { agent_id: "bc-new", title: "Zweite Frage", url: URL, updated: 2 };

beforeEach(() => {
  // jsdom has none (the input follows the panel's width with it)
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  localStorage.clear();
  transcripts = {
    "bc-old": [{ kind: "user", text: "Erste Frage" }, { kind: "assistant", text: "Alte Antwort" }],
    "bc-new": [{ kind: "user", text: "Zweite Frage" }, { kind: "assistant", text: "Neue Antwort" }],
  };
});

describe("ChatPanel: chats kept by anyfield", () => {
  it("opens the newest chat, with a link to it at Cursor", async () => {
    const { client } = setup([OLD, NEW]);
    expect(await screen.findByText("Neue Antwort")).toBeTruthy();
    expect(client.getChat).toHaveBeenCalledWith("s1", "bc-new");
    const link = screen.getByRole("link", { name: m.chat_open_cursor() });
    expect(link.getAttribute("href")).toBe(URL);
    expect(link.getAttribute("target")).toBe("_blank");
  });

  it("opens the chat last open in this browser, and another from the list", async () => {
    localStorage.setItem("anyfield.chat.current.s1", "bc-old");
    setup([OLD, NEW]);
    expect(await screen.findByText("Alte Antwort")).toBeTruthy();
    await fireEvent.change(screen.getByLabelText(m.chat_list()), { target: { value: "bc-new" } });
    expect(await screen.findByText("Neue Antwort")).toBeTruthy();
    expect(localStorage.getItem("anyfield.chat.current.s1")).toBe("bc-new");
  });

  it("loads the chat again when another browser saved it", async () => {
    const { client, elsewhere } = setup([NEW]);
    await screen.findByText("Neue Antwort");
    elsewhere("bc-new", [...transcripts["bc-new"], { kind: "assistant", text: "Von woanders" }]);
    window.dispatchEvent(new Event("focus"));
    expect(await screen.findByText("Von woanders")).toBeTruthy();
    expect(client.getChat).toHaveBeenCalledTimes(2);
  });

  it("takes over a chat this browser kept before, once", async () => {
    const items = [{ kind: "user", text: "Lokal" }, { kind: "assistant", text: "Aus dem Browser" }];
    localStorage.setItem("anyfield.chat.s1", JSON.stringify({ agentId: "bc-local", model: null, items }));
    const { client } = setup([OLD]);
    expect(await screen.findByText("Aus dem Browser")).toBeTruthy();
    expect(client.saveChat).toHaveBeenCalledWith("s1", "bc-local", items, "Lokal");
    expect(localStorage.getItem("anyfield.chat.s1")).toBeNull();
  });

  it("shows the model of the chat open, in a chat without one the one last chosen", async () => {
    const models = [
      { id: "default", displayName: "Auto", variants: [{ params: [], displayName: "Auto", isDefault: true }] },
      {
        id: "grok-4.7",
        displayName: "Grok 4.7",
        parameters: [{ id: "fast", displayName: "Fast", values: [{ value: "false" }, { value: "true" }] }],
        variants: [
          { params: [{ id: "fast", value: "false" }], displayName: "Grok 4.7" },
          { params: [{ id: "fast", value: "true" }], displayName: "Grok 4.7 Fast​", isDefault: true },
        ],
      },
    ];
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ items: models }))));
    localStorage.setItem("anyfield.cursor.key", "key");
    localStorage.setItem("anyfield.chat.current.s1", "bc-new");
    transcripts["bc-new"][0] = { kind: "user", text: "Zweite Frage", model: { id: "grok-4.7", params: [{ id: "fast", value: "true" }] } };
    setup([OLD, NEW]);
    const trigger = () => screen.getByRole("button", { name: m.chat_model() });
    await waitFor(() => expect(trigger().textContent).toMatch(/Grok 4\.7\s+Fast/));
    await fireEvent.change(screen.getByLabelText(m.chat_list()), { target: { value: "bc-old" } });
    await screen.findByText("Alte Antwort");
    await waitFor(() => expect(trigger().textContent).toContain("Auto"));
    vi.unstubAllGlobals();
  });

  it("deletes the chat shown, after asking", async () => {
    const { client } = setup([OLD]);
    await screen.findByText("Alte Antwort");
    await fireEvent.click(screen.getByRole("button", { name: m.chat_delete() }));
    await waitFor(() => expect(dialogs.current).not.toBeNull());
    dialogs.current!.resolve("");
    await waitFor(() => expect(client.deleteChat).toHaveBeenCalledWith("s1", "bc-old"));
    await waitFor(() => expect(screen.queryByText("Alte Antwort")).toBeNull());
    expect(localStorage.getItem("anyfield.chat.current.s1")).toBe("");
  });
});
