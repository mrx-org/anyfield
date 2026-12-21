// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { m } from "../../../paraglide/messages.js";
import type { AnyfieldClient } from "../../client/anyfield";
import { LocalSelection } from "../../state/local.svelte";
import { DEFAULT_STATE } from "../../state/patch";
import { DAY, Resource } from "../../state/resource.svelte";
import Wiki from "./Wiki.svelte";

// force-graph draws on a canvas, which jsdom lacks: every setter gives the chart back
const chart = vi.hoisted(() => ({ calls: {} as Record<string, unknown> }));
vi.mock("force-graph", () => ({
  default: class {
    constructor() {
      const proxy: object = new Proxy(this, {
        get: (_, name) => (value: unknown) => {
          chart.calls[String(name)] = value;
          return proxy;
        },
      });
      return proxy;
    }
  },
}));

// jsdom lays nothing out: every image is in view, elements have no size to observe
beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(private seen: (e: unknown[]) => void) {}
      observe(target: Element) {
        this.seen([{ isIntersecting: true, target }]);
      }
      unobserve() {}
      disconnect() {}
    },
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const NOTES: Record<string, object> = {
  "AGENTS.md": { title: "AGENTS", content: "Start at [[TSE]].", link_map: { TSE: "Sequences/TSE.md" }, links: ["Sequences/TSE.md"], backlinks: [] },
  "Sequences/TSE.md": {
    title: "TSE",
    status: "ai-draft",
    properties: { status: "ai-draft", tags: ["echo", "fast"], source: "[[AGENTS]]" },
    content: "Many echoes.\n\n![[blur.png]]",
    link_map: { "blur.png": "Images/blur.png", AGENTS: "AGENTS.md" },
    links: ["Images/blur.png"],
    backlinks: ["AGENTS.md"],
  },
};

function wiki() {
  const resource = (value: unknown) => new Resource(async () => ({ value }), null, "k", { maxAge: DAY, persist: false }).ensure();
  const files = new Map<string, unknown>();
  const setChatContext = vi.fn(async (_text: string) => {});
  const listing = resource({
    folder: "",
    folders: ["Sequences"],
    notes: Object.entries(NOTES).map(([path, n]) => ({ path, ...n })),
    files: [],
  });
  const graph = resource({
    nodes: Object.entries(NOTES).map(([path, n]) => ({ path, kind: "note", ...n })),
    edges: [{ source: "AGENTS.md", target: "Sequences/TSE.md" }],
    missing: [],
  });
  const client = {
    transport: { setChatContext },
    openLink: vi.fn(),
    wikiFiles: () => listing,
    wikiGraph: () => graph,
    wikiFile: (path: string) => {
      if (!files.has(path)) files.set(path, resource({ path, ...NOTES[path] }));
      return files.get(path);
    },
    wikiImage: vi.fn(async () => "data:image/png;base64,AA=="),
  };
  return { ...client, sel: new LocalSelection(client as unknown as AnyfieldClient, structuredClone(DEFAULT_STATE)) };
}

const tab = (name: string) => screen.getByRole("radio", { name });
const header = () => screen.getByRole("button", { name: new RegExp(m.wiki_header()) });

it("opens a file of the tree in the reading view, and tells the chat", async () => {
  const w = wiki();
  render(Wiki, { sel: w.sel });
  await fireEvent.click(await screen.findByText("TSE"));
  await screen.findByText("Many echoes.");
  expect((tab(m.wiki_read()) as HTMLInputElement).checked).toBe(true);
  await waitFor(() => expect(w.transport.setChatContext).toHaveBeenCalledWith(expect.stringContaining("Sequences/TSE.md")));
  // Its image is loaded by path
  expect(w.wikiImage).toHaveBeenCalledWith("Images/blur.png");
  await waitFor(() => expect(screen.getByAltText("blur.png").getAttribute("src")).toMatch(/^data:/));
});

it("has the header, links and backlinks folded in above the note", async () => {
  render(Wiki, { sel: wiki().sel, path: "Sequences/TSE.md" });
  await screen.findByText("Many echoes.");
  expect(header().getAttribute("aria-expanded")).toBe("false");
  await fireEvent.click(header());
  await waitFor(() => expect(header().getAttribute("aria-expanded")).toBe("true"));
  expect(screen.getByText("fast")).toBeTruthy();
  // A backlink opens its note, and the header stays open
  await fireEvent.click(screen.getByTitle("AGENTS.md"));
  await screen.findByText(/Start at/);
  expect(header().getAttribute("aria-expanded")).toBe("true");
});

it("follows links between notes, back and forward", async () => {
  render(Wiki, { sel: wiki().sel });
  // Reading without a chosen note begins with the wiki's entry
  await fireEvent.click(tab(m.wiki_read()));
  await screen.findByText(/Start at/);
  await fireEvent.click(document.querySelector("article a[data-note]")!);
  await screen.findByText("Many echoes.");
  await fireEvent.click(screen.getByRole("button", { name: m.wiki_back() }));
  await screen.findByText(/Start at/);
  await fireEvent.click(screen.getByRole("button", { name: m.wiki_forward() }));
  await screen.findByText("Many echoes.");
});

it("opens a note of the graph", async () => {
  render(Wiki, { sel: wiki().sel });
  await fireEvent.click(tab(m.wiki_graph()));
  await screen.findByRole("img", { name: m.wiki_graph() });
  const { nodes } = chart.calls.graphData as { nodes: { path: string }[] };
  (chart.calls.onNodeClick as (p: unknown) => void)(nodes.find((n) => n.path === "Sequences/TSE.md"));
  await screen.findByText("Many echoes.");
});
