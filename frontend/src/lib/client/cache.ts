// Where the client keeps tool answers between page loads: localStorage, under one
// prefix with a version (a new one drops the old entries). In an MCP App on
// claude.ai storage works too, but per chat: a new chat starts empty. Without
// storage (blocked, private mode) it keeps them in memory. Never throws.

/** A cached answer and when it was fetched (ms since the epoch). */
export interface CacheEntry<T = unknown> {
  t: number;
  v: T;
}

export interface CacheStore {
  get<T>(key: string): CacheEntry<T> | null;
  set(key: string, entry: CacheEntry): void;
  /** Forget every entry whose key starts with `prefix`. */
  drop(prefix: string): void;
}

const PREFIX = "anyfield.cache.v1.";

export class MemoryCache implements CacheStore {
  private entries = new Map<string, CacheEntry>();

  get<T>(key: string): CacheEntry<T> | null {
    return (this.entries.get(key) as CacheEntry<T> | undefined) ?? null;
  }

  set(key: string, entry: CacheEntry): void {
    this.entries.set(key, entry);
  }

  drop(prefix: string): void {
    for (const k of [...this.entries.keys()]) if (k.startsWith(prefix)) this.entries.delete(k);
  }
}

export class LocalCache implements CacheStore {
  /** Also in memory: parsing every read again is not needed, and a failed write still counts. */
  private memory = new MemoryCache();

  constructor(private storage: Storage) {}

  get<T>(key: string): CacheEntry<T> | null {
    const hit = this.memory.get<T>(key);
    if (hit) return hit;
    try {
      const raw = this.storage.getItem(PREFIX + key);
      if (!raw) return null;
      const entry = JSON.parse(raw) as CacheEntry<T>;
      if (typeof entry?.t !== "number") return null;
      this.memory.set(key, entry);
      return entry;
    } catch {
      return null;
    }
  }

  set(key: string, entry: CacheEntry): void {
    this.memory.set(key, entry);
    const raw = JSON.stringify(entry);
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        this.storage.setItem(PREFIX + key, raw);
        return;
      } catch {
        // Full: make room (the older half of our entries) and try once more
        if (attempt === 0) this.evictOldest();
      }
    }
  }

  drop(prefix: string): void {
    this.memory.drop(prefix);
    for (const k of this.ownKeys()) if (k.startsWith(PREFIX + prefix)) this.remove(k);
  }

  private ownKeys(): string[] {
    try {
      return Array.from({ length: this.storage.length }, (_, i) => this.storage.key(i) ?? "").filter((k) =>
        k.startsWith(PREFIX),
      );
    } catch {
      return [];
    }
  }

  private remove(k: string) {
    try {
      this.storage.removeItem(k);
    } catch {
      // not there
    }
  }

  private evictOldest() {
    const aged = this.ownKeys().map((k) => {
      try {
        return { k, t: (JSON.parse(this.storage.getItem(k) ?? "{}") as CacheEntry).t ?? 0 };
      } catch {
        return { k, t: 0 };
      }
    });
    aged.sort((a, b) => a.t - b.t);
    for (const { k } of aged.slice(0, Math.ceil(aged.length / 2))) this.remove(k);
  }
}

/** localStorage where it works, else memory. */
export function browserCache(): CacheStore {
  try {
    const probe = `${PREFIX}probe`;
    localStorage.setItem(probe, "1");
    localStorage.removeItem(probe);
    return new LocalCache(localStorage);
  } catch {
    return new MemoryCache();
  }
}
