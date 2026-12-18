import { describe, expect, it } from "vitest";
import { AnyfieldClient } from "../client/anyfield";
import { MockTransport } from "../client/mock";
import type { ScanGrid, State, StatePatch } from "../types";
import { LocalSelection } from "./local.svelte";
import { niftiName } from "./maps.svelte";
import { composePatch, diffPatch, mergePatch, replacePatch } from "./patch";
import { phantomPatch } from "../phantom";
import { SessionStore } from "./session.svelte";

const setup = () => {
  const t = new MockTransport();
  return { t, store: new SessionStore(new AnyfieldClient(t), "mock-key", { commitMs: 20 }) };
};

describe("SessionStore", () => {
  it("loads and then polls with known_rev", async () => {
    const { t, store } = setup();
    await store.refresh();
    expect(store.server?.rev).toBe(1);
    await store.refresh();
    expect(t.calls.at(-1)?.args.known_rev).toBe(1);
  });

  it("sees changes made by someone else", async () => {
    const { t, store } = setup();
    await store.refresh();
    await t.callTool("move_fov", { session_key: "mock-key", delta_mm: [0, 0, 10] }); // e.g. the AI
    await store.refresh();
    expect(store.state?.fov.mode === "relative" && store.state.fov.transform.position_mm).toEqual([0, 0, 10]);
  });

  it("applies edits at once and throttles commits", async () => {
    const { t, store } = setup();
    await store.refresh();
    const position = (s: State | null | undefined) => (s?.fov.mode === "relative" ? s.fov.transform.position_mm : null);
    for (let i = 1; i <= 20; i++) store.patch({ fov: { transform: { position_mm: [i, 0, 0] } } });
    expect(position(store.state)).toEqual([20, 0, 0]); // optimistic
    expect(store.state?.fov.mode === "relative" && store.state.fov.transform.scale).toBe(1); // merged, not replaced
    await store.settled();
    const commits = t.calls.filter((c) => c.name === "patch_state");
    expect(commits.length).toBeLessThan(5);
    expect((commits.at(-1)?.args.patch as { fov: { transform: { position_mm: number[] } } }).fov.transform.position_mm).toEqual([20, 0, 0]);
    expect(position(store.server?.state)).toEqual([20, 0, 0]);
    expect(store.pending).toBeNull();
  });

  it("pending edits win over a stale poll", async () => {
    const { store } = setup();
    await store.refresh();
    store.patch({ matrix: [64, 64, 1] });
    await store.refresh();
    expect(store.state?.matrix).toEqual([64, 64, 1]);
    await store.settled();
  });

  it("selects a phantom and goes back to the default", async () => {
    const { store } = setup();
    await store.refresh();
    store.patch({ phantom: { collection: "demo-001", name: "shapes.json" }, view: { property: "T1" } });
    await store.settled();
    expect(store.server?.state.phantom?.name).toBe("shapes.json");
    expect(store.server?.state.view.property).toBe("T1");
    store.patch({ phantom: null });
    expect(store.state?.phantom).toBeNull();
    await store.settled();
    expect(store.server?.state.phantom).toBeNull();
  });

  it("reports unknown keys", async () => {
    const store = new SessionStore(new AnyfieldClient(new MockTransport()), "nope");
    await store.refresh();
    expect(store.error).toMatch(/Unknown session key/);
  });
});

describe("LocalSelection", () => {
  it("changes only locally and reports every change", () => {
    const t = new MockTransport();
    const seen: string[] = [];
    const sel = new LocalSelection(new AnyfieldClient(t), undefined, (s) => seen.push(s.phantom?.name ?? "default"));
    sel.patch({ phantom: { collection: "c", name: "p.json" } });
    expect(sel.state.phantom?.name).toBe("p.json");
    expect(sel.sessionKey).toBeNull();
    expect(seen).toEqual(["p.json"]);
    expect(t.calls).toEqual([]);
  });
});

describe("mergePatch", () => {
  it("follows RFC 7386", () => {
    expect(mergePatch({ a: 1, b: { c: 2, d: 3 } }, { b: { c: null, e: 4 }, f: [1] })).toEqual({ a: 1, b: { d: 3, e: 4 }, f: [1] });
  });

  it("another mode drops the old one's fields, as on the server", () => {
    const sim = { name: "S", mode: "simulate", foc: { mode: "foe" } };
    expect(mergePatch({ c: sim }, { c: { mode: "dry_run" } })).toEqual({ c: { name: "S", mode: "dry_run" } });
  });

  it("another mode replaces the fields of the old one through replacePatch", () => {
    const rel = { mode: "relative", transform: { scale: 2 } };
    const abs = { mode: "absolute", box: { size_mm: [1, 2, 3] } };
    expect(replacePatch(rel, abs)).toEqual({ mode: "absolute", transform: null, box: { size_mm: [1, 2, 3] } });
    expect(mergePatch({ fov: rel }, { fov: replacePatch(rel, abs) })).toEqual({ fov: abs });
  });
});

describe("AnyfieldClient", () => {
  it("caches phantom maps per phantom", async () => {
    const t = new MockTransport();
    const c = new AnyfieldClient(t);
    const p = { collection: "c", name: "p.json" };
    await c.getPhantomMaps(p);
    await c.getPhantomMaps(p);
    await c.getPhantomMaps(null);
    expect(t.calls.filter((x) => x.name === "get_phantom_maps").length).toBe(2);
  });

  it("reslices onto the scan grid, uncached", async () => {
    const t = new MockTransport();
    const c = new AnyfieldClient(t);
    const grid = { fov: { center_mm: [0, 0, 0], rotation_deg: [0, 0, 0], size_mm: [200, 200, 5] }, matrix: [128, 128, 1] } as ScanGrid;
    const m = await c.getPhantomMaps(null, grid);
    await c.getPhantomMaps(null, grid);
    const calls = t.calls.filter((x) => x.name === "get_phantom_maps");
    expect(calls.length).toBe(2);
    expect(calls[0].args).toEqual({ fov: grid.fov, matrix: [128, 128, 1] });
    expect(m.default).toBe(true);
  });
});

describe("niftiName", () => {
  it("gives gateway URLs (a bare hash) a NIfTI extension", () => {
    expect(niftiName("https://gw.test/files/abc123")).toBe("abc123.nii.gz");
    expect(niftiName("https://x.test/a/T1.nii.gz")).toBe("T1.nii.gz");
  });
});

describe("phantom kinds", () => {
  const cas = { sha256: "a".repeat(64), name: "mine.zip" };

  it("composes patches and keeps their nulls", () => {
    const p = composePatch<StatePatch>({ phantom: phantomPatch({ collection: "c", name: "p.json" }) }, {
      phantom: phantomPatch(cas),
    });
    expect(p).toEqual({ phantom: { sha256: cas.sha256, name: "mine.zip", collection: null } });
    expect(composePatch<StatePatch>({ phantom: null }, { view: { property: "T1" } })).toEqual({
      phantom: null,
      view: { property: "T1" },
    });
  });

  it("switches a session from a catalog to a CAS phantom and back", async () => {
    const { t, store } = setup();
    await store.refresh();
    store.patch({ phantom: phantomPatch({ collection: "c", name: "p.json" }) });
    store.patch({ phantom: phantomPatch(cas) }); // before the first commit: both in one patch
    expect(store.state?.phantom).toEqual(cas);
    await store.settled();
    expect(t.sessions.get("mock-key")?.state.phantom).toEqual(cas);

    store.patch({ phantom: phantomPatch({ collection: "c", name: "p.json" }) });
    await store.settled();
    expect(t.sessions.get("mock-key")?.state.phantom).toEqual({ collection: "c", name: "p.json" });
  });

  it("asks the gateway for a CAS phantom's maps by its hash", async () => {
    const t = new MockTransport();
    const maps = await new AnyfieldClient(t).getPhantomMaps(cas);
    expect(t.calls.at(-1)?.args).toEqual({ sha256: cas.sha256 });
    expect(maps.default).toBe(false);
  });
});

describe("tissues", () => {
  it("asks for the maps of some tissues and caches them apart from all", async () => {
    const t = new MockTransport();
    const client = new AnyfieldClient(t);
    await client.getPhantomMaps(null, undefined, ["WM", "GM"]);
    expect(t.calls.at(-1)?.args).toEqual({ tissues: ["WM", "GM"] });
    await client.getPhantomMaps(null, undefined, ["GM", "WM"]); // same set: cached
    await client.getPhantomMaps(null);
    expect(t.calls.filter((c) => c.name === "get_phantom_maps")).toHaveLength(2);
    expect(t.calls.at(-1)?.args).toEqual({});
  });
});

describe("diffPatch", () => {
  const from = { a: 1, o: { x: 1, y: [1, 2] }, n: null, gone: { z: 1 } };

  it("is empty for the same object", () => {
    expect(diffPatch(from, structuredClone(from))).toEqual({});
  });

  it("holds changed values, whole arrays and nulls for removed fields", () => {
    const to = { a: 2, o: { x: 1, y: [1, 3] }, n: null };
    expect(diffPatch(from, to)).toEqual({ a: 2, o: { y: [1, 3] }, gone: null });
  });

  it("sends an object over null whole and null over an object", () => {
    expect(diffPatch(from, { ...from, n: { q: 1 }, o: null })).toEqual({ n: { q: 1 }, o: null });
  });

  it("turns `from` into `to` with mergePatch", () => {
    const to = { a: 1, o: { x: 5 }, n: { k: [1] } };
    expect(mergePatch(from, diffPatch(from, to))).toEqual(to);
  });
});

describe("SessionStore.commit", () => {
  it("sends the patch and takes the server's answer", async () => {
    const { store } = setup();
    await store.refresh();
    await store.commit({ matrix: [64, 64, 1] }, 1);
    expect(store.server?.rev).toBe(2);
    expect(store.state?.matrix).toEqual([64, 64, 1]);
  });

  it("rejects when the session has changed since", async () => {
    const { t, store } = setup();
    await store.refresh();
    await t.callTool("move_fov", { session_key: "mock-key", delta_mm: [0, 0, 10] });
    await expect(store.commit({ matrix: [64, 64, 1] }, 1)).rejects.toThrow(/Conflict/);
    expect(store.error).toBeNull();
  });
});
