import { describe, expect, it } from "vitest";
import { LocalCache, MemoryCache } from "../client/cache";
import { DAY, Resource, type Loaded } from "./resource.svelte";

const tick = () => new Promise((r) => setTimeout(r, 0));

/** A loader answering from a list; records whether each call asked past the caches. */
function loader<T>(answers: Loaded<T>[]) {
  const calls: boolean[] = [];
  const load = async (refresh: boolean) => {
    calls.push(refresh);
    const a = answers.shift();
    if (!a) throw new Error("gateway down");
    return a;
  };
  return { load, calls };
}

describe("Resource", () => {
  it("loads when nothing is known and keeps it", async () => {
    const cache = new MemoryCache();
    const { load, calls } = loader([{ value: 1, fetchedAt: 1000 }]);
    const r = new Resource(load, cache, "k", { maxAge: DAY, persist: true }, () => 2000);
    expect(await r.value()).toBe(1);
    expect(calls).toEqual([false]);
    expect(cache.get("k")).toEqual({ t: 1000, v: 1 });
  });

  it("shows what is kept at once and loads only when it is old", async () => {
    const cache = new MemoryCache();
    cache.set("k", { t: 0, v: "old" });
    const young = loader<string>([]);
    const r1 = new Resource(young.load, cache, "k", { maxAge: DAY, persist: true }, () => 1000).ensure();
    expect(r1.data).toBe("old");
    expect(young.calls).toEqual([]);

    const old = loader([{ value: "new" }]);
    const r2 = new Resource(old.load, cache, "k", { maxAge: DAY, persist: true }, () => 2 * DAY).ensure();
    expect(r2.data).toBe("old");
    expect(r2.refreshing).toBe(true);
    await tick();
    expect(r2.data).toBe("new");
    expect(r2.refreshing).toBe(false);
  });

  it("asks again past the caches after a stale answer", async () => {
    const { load, calls } = loader([
      { value: "last known", fetchedAt: 1, stale: true },
      { value: "fresh", fetchedAt: 5 },
    ]);
    const r = new Resource(load, null, "k", { maxAge: DAY, persist: false });
    expect(await r.value()).toBe("last known");
    await tick();
    expect(r.data).toBe("fresh");
    expect(calls).toEqual([false, true]);
  });

  it("keeps the data on an error and forces on refresh", async () => {
    const { load, calls } = loader([{ value: 1 }]);
    const r = new Resource(load, null, "k", { maxAge: DAY, persist: false });
    await r.value();
    await r.refresh();
    expect(r.data).toBe(1);
    expect(r.error).toBe("gateway down");
    expect(calls).toEqual([false, true]);
  });

  it("rejects the value when the first load fails", async () => {
    const r = new Resource(loader<number>([]).load, null, "k", { maxAge: DAY, persist: false });
    await expect(r.value()).rejects.toThrow("gateway down");
  });
});

describe("LocalCache", () => {
  it("keeps entries in storage and drops by prefix", () => {
    const data = new Map<string, string>();
    const storage = {
      get length() {
        return data.size;
      },
      key: (i: number) => [...data.keys()][i] ?? null,
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
      removeItem: (k: string) => void data.delete(k),
      clear: () => data.clear(),
    } as Storage;
    new LocalCache(storage).set("u:files", { t: 1, v: [1] });
    new LocalCache(storage).set("catalog", { t: 1, v: [2] });
    const fresh = new LocalCache(storage);
    expect(fresh.get("u:files")).toEqual({ t: 1, v: [1] });
    fresh.drop("u:");
    expect(new LocalCache(storage).get("u:files")).toBeNull();
    expect(new LocalCache(storage).get("catalog")).toEqual({ t: 1, v: [2] });
  });

  it("shows an edit at once, turns until the server's list is in, then shows that", async () => {
    const { load, calls } = loader([{ value: [1] }, { value: [1, 3] }]);
    const r = new Resource(load, null, "k", { maxAge: DAY, persist: false });
    expect(await r.value()).toEqual([1]);
    let finish!: () => void;
    const edit = new Promise<void>((resolve) => (finish = resolve));
    const done = r.optimistic((d) => [...d, 2], edit);
    expect(r.data).toEqual([1, 2]);
    expect(r.refreshing).toBe(true);
    finish();
    await done;
    expect(r.data).toEqual([1, 3]);
    expect(r.refreshing).toBe(false);
    expect(calls).toEqual([false, true]);
  });

  it("loads again after a failed edit and passes its error on", async () => {
    const { load } = loader([{ value: [1] }, { value: [1] }]);
    const r = new Resource(load, null, "k", { maxAge: DAY, persist: false });
    await r.value();
    await expect(r.optimistic((d) => [...d, 2], Promise.reject(new Error("refused")))).rejects.toThrow("refused");
    expect(r.data).toEqual([1]);
    expect(r.refreshing).toBe(false);
  });
});
