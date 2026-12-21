// The wiki (Wiki.svelte) without its UI: the file tree, the graph's data and
// labels (force-graph lays it out and draws it, WikiGraph.svelte).
import type { WikiGraph, WikiListing } from "./types";
import { fileTitle, folderOf, topFolder } from "./wiki-paths";

export interface WikiNode {
  /** Path of the folder or file. */
  id: string;
  name: string;
  /** A folder's; a file has none. */
  children?: WikiNode[];
}

/** The files as a tree, folders first, by name. With a `query` only files that have it
 * in their title or path. Folders without files are left out. */
export function wikiTree(listing: WikiListing, query = ""): WikiNode[] {
  const q = query.trim().toLowerCase();
  const root: WikiNode = { id: "", name: "", children: [] };
  const folders = new Map([["", root]]);
  const folder = (path: string): WikiNode => {
    let node = folders.get(path);
    if (!node) {
      node = { id: path, name: fileTitle(path), children: [] };
      folders.set(path, node);
      folder(folderOf(path)).children!.push(node);
    }
    return node;
  };
  const files = [
    ...listing.notes.map((n) => ({ id: n.path, name: n.title || fileTitle(n.path) })),
    ...listing.files.map((f) => ({ id: f.path, name: fileTitle(f.path) })),
  ];
  for (const f of files) if (`${f.name}\n${f.id}`.toLowerCase().includes(q)) folder(folderOf(f.id)).children!.push(f);
  for (const { children } of folders.values()) {
    children!.sort((a, b) => Number(!a.children) - Number(!b.children) || a.name.localeCompare(b.name));
  }
  return root.children!;
}

/** Every folder of a tree. */
export const folderIds = (nodes: WikiNode[]): string[] =>
  nodes.flatMap((n) => (n.children ? [n.id, ...folderIds(n.children)] : []));

/** A point of the graph; force-graph adds its place. */
export interface GraphPoint {
  path: string;
  title: string;
  /** Top-level folder. */
  folder: string;
  note: boolean;
  /** Files linked with it, in either direction. */
  neighbours: Set<string>;
  x?: number;
  y?: number;
}

export interface GraphLine {
  source: string | GraphPoint;
  target: string | GraphPoint;
}

/** The graph as force-graph takes it: one line per pair of linked files, whichever links
 * to the other. `files`: with the files that notes link to (images), else only notes. */
export function graphData(graph: WikiGraph, files = false): { nodes: GraphPoint[]; links: GraphLine[] } {
  const points = new Map<string, GraphPoint>();
  for (const n of graph.nodes) {
    const note = n.kind === "note";
    if (!note && !files) continue;
    points.set(n.path, { path: n.path, title: n.title || fileTitle(n.path), folder: topFolder(n.path), note, neighbours: new Set() });
  }
  const links: GraphLine[] = [];
  for (const e of graph.edges) {
    const a = points.get(e.source);
    const b = points.get(e.target);
    if (!a || !b || a === b || a.neighbours.has(b.path)) continue;
    a.neighbours.add(b.path);
    b.neighbours.add(a.path);
    links.push({ source: a.path, target: b.path });
  }
  return { nodes: [...points.values()], links };
}

/** force-graph draws a point with the area `value`, times this. */
export const POINT_SIZE = 2.2;
export const pointValue = (p: GraphPoint): number => (p.note ? 4 + p.neighbours.size : 2);
export const pointRadius = (p: GraphPoint): number => Math.sqrt(pointValue(p)) * POINT_SIZE;

/** Which points get their label at scale `k`: labels keep their size on the screen, so
 * where they would overlap the point with more links wins (`first`: before all). */
export function visibleLabels(points: GraphPoint[], k: number, first: Set<string> = new Set(), fontSize = 11): Set<string> {
  const rank = (p: GraphPoint) => (first.has(p.path) ? 1e6 : 0) + (p.note ? 1e3 : 0) + p.neighbours.size;
  const placed: { x0: number; x1: number; y: number }[] = [];
  const shown = new Set<string>();
  for (const p of [...points].sort((a, b) => rank(b) - rank(a))) {
    const half = (p.title.length * fontSize * 0.55) / 2 + 2;
    const x = (p.x ?? 0) * k;
    const box = { x0: x - half, x1: x + half, y: ((p.y ?? 0) + pointRadius(p)) * k };
    if (placed.some((o) => o.x0 < box.x1 && box.x0 < o.x1 && Math.abs(o.y - box.y) < fontSize * 1.2)) continue;
    placed.push(box);
    shown.add(p.path);
  }
  return shown;
}
