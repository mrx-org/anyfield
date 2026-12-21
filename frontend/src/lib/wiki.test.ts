import { describe, expect, it } from "vitest";
import type { WikiGraph, WikiListing } from "./types";
import { folderIds, graphData, visibleLabels, wikiTree } from "./wiki";
import { parentFolders, topFolder, wikiPlace } from "./wiki-paths";

const listing = {
  folder: "",
  folders: ["Physics", "Physics/Echoes", "Empty"],
  notes: [
    { path: "AGENTS.md", title: "AGENTS" },
    { path: "Physics/T2.md", title: "T2" },
    { path: "Physics/Echoes/Spin echo.md", title: "Spin echo" },
  ],
  files: [{ path: "Physics/blur.png" }],
} as unknown as WikiListing;

describe("wikiTree", () => {
  it("nests files in their folders, folders first, without empty ones", () => {
    const tree = wikiTree(listing);
    expect(tree.map((n) => n.name)).toEqual(["Physics", "AGENTS"]);
    expect(tree[0].children!.map((n) => n.name)).toEqual(["Echoes", "blur.png", "T2"]);
    expect(folderIds(tree)).toEqual(["Physics", "Physics/Echoes"]);
  });

  it("keeps the files that match, with their folders", () => {
    expect(folderIds(wikiTree(listing, "spin"))).toEqual(["Physics", "Physics/Echoes"]);
    expect(wikiTree(listing, "nothing")).toEqual([]);
  });
});

const graph = {
  nodes: [
    { path: "A/1.md", title: "One", kind: "note" },
    { path: "A/2.md", title: "Two", kind: "note" },
    { path: "B/3.md", title: "Three", kind: "note" },
    { path: "B/i.png", title: "i.png", kind: "attachment" },
  ],
  edges: [
    { source: "A/1.md", target: "A/2.md" },
    { source: "A/2.md", target: "A/1.md" },
    { source: "A/1.md", target: "B/3.md" },
    { source: "B/3.md", target: "B/i.png" },
  ],
} as unknown as WikiGraph;

describe("the graph", () => {
  it("has one line per pair of notes, images only when asked", () => {
    const { nodes, links } = graphData(graph);
    expect(nodes.map((p) => p.path)).toEqual(["A/1.md", "A/2.md", "B/3.md"]);
    expect(links).toEqual([
      { source: "A/1.md", target: "A/2.md" },
      { source: "A/1.md", target: "B/3.md" },
    ]);
    expect([...nodes[0].neighbours]).toEqual(["A/2.md", "B/3.md"]);
    expect(graphData(graph, true).nodes).toHaveLength(4);
  });

  it("drops labels that would overlap, the note with more links wins", () => {
    const points = graphData(graph).nodes.map((p, i) => ({ ...p, x: 50 * i, y: 0 }));
    expect(visibleLabels(points, 10).size).toBe(3);
    expect([...visibleLabels(points, 0.001)]).toEqual(["A/1.md"]);
    expect([...visibleLabels(points, 0.001, new Set(["B/3.md"]))]).toEqual(["B/3.md"]);
  });
});

it("takes paths apart", () => {
  expect(wikiPlace("Sequences/TSE.md#Code")).toEqual({ path: "Sequences/TSE.md", heading: "Code" });
  expect(wikiPlace("TSE.md")).toEqual({ path: "TSE.md", heading: null });
  expect(parentFolders("a/b/c.md")).toEqual(["a", "a/b"]);
  expect([topFolder("a/b/c.md"), topFolder("c.md")]).toEqual(["a", ""]);
});
