// A tool answer that shows at once and stays up to date (stale-while-revalidate).
// What was loaded before (this page, or kept in the browser: client/cache.ts) shows
// right away; it is loaded again only when there is none, when it is older than
// `maxAge`, or when asked (`refresh`, the update button). The server may answer with
// its last known answer while the gateway starts (`stale`): then this asks again,
// past every cache, and `refreshing` stays on until the fresh one is in.
// An edit shows at once (`optimistic`): the change is applied to what is shown, the
// edit runs, then it loads again; `refreshing` is on all the while.
import type { CacheStore } from "../client/cache";

export interface Loaded<T> {
  value: T;
  /** When the server fetched it (ms since the epoch); default: now. */
  fetchedAt?: number;
  /** The server's last known answer, a fresh one is on its way. */
  stale?: boolean;
}

/** `refresh`: past every cache (the server's too). */
export type Loader<T> = (refresh: boolean) => Promise<Loaded<T>>;

export interface Policy {
  /** Older than this (ms): loaded again in the background. Infinity: never by itself. */
  maxAge: number;
  /** Kept in the browser (else only for this page). */
  persist: boolean;
}

/** What an update button needs of a resource. */
export interface Refreshable {
  readonly refreshing: boolean;
  readonly error: string | null;
  readonly fetchedAt: number | null;
  refresh(force?: boolean): Promise<void>;
}

export const MINUTE = 60_000;
export const HOUR = 60 * MINUTE;
export const DAY = 24 * HOUR;

export class Resource<T> implements Refreshable {
  data = $state<T | undefined>(undefined);
  /** When `data` was fetched (ms since the epoch). */
  fetchedAt = $state<number | null>(null);
  /** Loading, or an edit under way (`optimistic`). */
  get refreshing(): boolean {
    return this.loading || this.edits > 0;
  }
  private loading = $state(false);
  private edits = $state(0);
  /** The last load failed (`data`, if any, is older). */
  error = $state<string | null>(null);

  private started = false;
  private running: Promise<void> | null = null;
  private runningForced = false;
  private waiting: { resolve: (v: T) => void; reject: (e: unknown) => void }[] = [];

  constructor(
    private load: Loader<T>,
    private store: CacheStore | null,
    readonly key: string,
    private policy: Policy,
    private now: () => number = Date.now,
  ) {}

  /** Show what is known; load in the background as the policy says. Idempotent. */
  ensure(): this {
    if (this.started) return this;
    this.started = true;
    const hit = this.policy.persist ? this.store?.get<T>(this.key) : null;
    if (hit) {
      this.data = hit.v;
      this.fetchedAt = hit.t;
    }
    if (this.data === undefined || this.now() - (this.fetchedAt ?? 0) > this.policy.maxAge) void this.refresh(false);
    return this;
  }

  /** Load again; `force`: past every cache. Joins a load under way (a forced one
   * follows an unforced one). */
  refresh(force = true): Promise<void> {
    this.started = true;
    if (this.running && (this.runningForced || !force)) return this.running;
    const before = this.running ?? Promise.resolve();
    this.runningForced = force;
    this.loading = true;
    const run: Promise<void> = before
      .then(() => this.run(force))
      .finally(() => {
        // The last one queued: done
        if (this.running === run) {
          this.running = null;
          this.runningForced = false;
          this.loading = false;
        }
      });
    this.running = run;
    return run;
  }

  /** The value: what is known at once, else the first load's. */
  value(): Promise<T> {
    this.ensure();
    if (this.data !== undefined) return Promise.resolve(this.data);
    if (!this.running && this.error) void this.refresh(false);
    return new Promise((resolve, reject) => this.waiting.push({ resolve, reject }));
  }

  /** Show `change` of what is shown at once, wait for `edit` (the server doing it),
   * then load again past every cache: the server has the last word, also when the
   * edit fails (its error comes out here). */
  async optimistic(change: (data: T) => T, edit: Promise<unknown>): Promise<void> {
    if (this.data !== undefined) this.data = change(this.data);
    this.edits++;
    try {
      await edit;
    } finally {
      // A load under way may have started before the edit: one more after it
      await this.running;
      await this.refresh(true).finally(() => this.edits--);
    }
  }

  /** Forget it (e.g. the sources changed): the next `ensure` loads anew. */
  reset() {
    this.started = false;
    this.data = undefined;
    this.fetchedAt = null;
    this.error = null;
  }

  private async run(force: boolean) {
    try {
      let got = await this.load(force);
      this.accept(got);
      // The server's last known answer: now the fresh one, waiting for the gateway
      if (got.stale && !force) {
        got = await this.load(true);
        this.accept(got);
      }
      this.error = null;
    } catch (e) {
      this.error = e instanceof Error ? e.message : String(e);
      const waiting = this.data === undefined ? this.waiting.splice(0) : [];
      for (const w of waiting) w.reject(e);
    }
  }

  private accept(got: Loaded<T>) {
    const t = got.fetchedAt ?? this.now();
    // An older answer than the one shown (e.g. stale after fresh) does not replace it
    if (this.data !== undefined && this.fetchedAt !== null && t < this.fetchedAt) return;
    this.data = got.value;
    this.fetchedAt = t;
    if (this.policy.persist) this.store?.set(this.key, { t, v: got.value });
    for (const w of this.waiting.splice(0)) w.resolve(got.value);
  }
}
