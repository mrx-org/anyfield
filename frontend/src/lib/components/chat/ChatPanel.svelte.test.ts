// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { m } from "../../../paraglide/messages.js";
import { dialogs } from "../../dialog.svelte";
import { DEFAULT_STATE } from "../../state/patch";
import type { Selection } from "../../state/selection";
import type { Chat, State } from "../../types";
import ChatPanel from "./ChatPanel.svelte";

const SHA = (n: number) => String(n).repeat(64).slice(0, 64);
const TRANSCRIPTS: Record<string, unknown[]> = {
  "bc-old": [{ kind: "user", text: "Erste Frage" }, { kind: "assistant", text: "Alte Antwort" }],
  "bc-new": [{ kind: "user", text: "Zweite Frage" }, { kind: "assistant", text: "Neue Antwort" }],
};

function setup(chats: Chat[]) {
  let state = $state<State>({ ...structuredClone(DEFAULT_STATE), chats });
  const client = {
    transport: { bearer: async () => null, callTool: async () => ({}) },
    openLink: undefined,
    getChat: vi.fn(async (_key: string, id: string) => ({ agent_id: id, title: "", items: TRANSCRIPTS[id] })),
    saveChat: vi.fn(async (_key: string, id: string, _items: unknown[], title: string) => {
      state = { ...state, chats: [...state.chats.filter((c) => c.agent_id !== id), { agent_id: id, sha256: SHA(9), title }] };
      return { sha256: SHA(9), rev: 2 };
    }),
    deleteChat: vi.fn(async (_key: string, id: string) => {
      state = { ...state, chats: state.chats.filter((c) => c.agent_id !== id) };
      return { rev: 3 };
    }),
  };
  const sel = {
    client,
    get state() {
      return state;
    },
    error: null,
    sessionKey: "s1",
    rev: 1,
    patch: () => {},
    commit: async () => {},
    refresh: async () => {},
  } as unknown as Selection;
  render(ChatPanel, { sel });
  return { client, setChats: (c: Chat[]) => (state = { ...state, chats: c }) };
}

const OLD: Chat = { agent_id: "bc-old", sha256: SHA(1), title: "Erste Frage" };
const NEW: Chat = { agent_id: "bc-new", sha256: SHA(2), title: "Zweite Frage" };

beforeEach(() => localStorage.clear());

describe("ChatPanel: chats in the session", () => {
  it("opens the newest chat of the session", async () => {
    const { client } = setup([OLD, NEW]);
    expect(await screen.findByText("Neue Antwort")).toBeTruthy();
    expect(client.getChat).toHaveBeenCalledWith("s1", "bc-new");
  });

  it("opens the chat last open in this browser, and another from the list", async () => {
    localStorage.setItem("anyfield.chat.current.s1", "bc-old");
    setup([OLD, NEW]);
    expect(await screen.findByText("Alte Antwort")).toBeTruthy();
    await fireEvent.change(screen.getByLabelText(m.chat_list()), { target: { value: "bc-new" } });
    expect(await screen.findByText("Neue Antwort")).toBeTruthy();
    expect(localStorage.getItem("anyfield.chat.current.s1")).toBe("bc-new");
  });

  it("loads the chat again when another browser wrote to it", async () => {
    const { client, setChats } = setup([NEW]);
    await screen.findByText("Neue Antwort");
    TRANSCRIPTS["bc-new"] = [...TRANSCRIPTS["bc-new"], { kind: "assistant", text: "Von woanders" }];
    setChats([{ ...NEW, sha256: SHA(3) }]);
    expect(await screen.findByText("Von woanders")).toBeTruthy();
    expect(client.getChat).toHaveBeenCalledTimes(2);
  });

  it("takes over a chat this browser kept before, once", async () => {
    const items = [{ kind: "user", text: "Lokal" }, { kind: "assistant", text: "Aus dem Browser" }];
    localStorage.setItem("anyfield.chat.s1", JSON.stringify({ agentId: "bc-local", model: null, items }));
    TRANSCRIPTS["bc-local"] = items;
    const { client } = setup([OLD]);
    expect(await screen.findByText("Aus dem Browser")).toBeTruthy();
    expect(client.saveChat).toHaveBeenCalledWith("s1", "bc-local", items, "Lokal");
    expect(localStorage.getItem("anyfield.chat.s1")).toBeNull();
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
