// Pauses the live updates when nobody uses the page, so anyfield on Modal can stop
// when idle (any poll keeps it running). After `idleMs` without input (pointer,
// keys, wheel, focus, the tab becoming visible) the page is `asleep`: every poll
// started with `poll` stops; the next input wakes it and polls at once. A change
// from someone else (e.g. the AI) counts as activity too (`touch`). One per page or
// MCP App (each app is its own page); `Paused.svelte` shows it.
// `poll` and `touch` read `asleep` untracked: an effect that starts a poll (the page's
// SessionStore) must not run again, with an empty session, whenever it changes.

import { untrack } from "svelte";

export const IDLE_MS = 5 * 60_000;

const EVENTS = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart", "focus"] as const;

export interface PollOptions {
  /** Run `fn` right away (default), else only after the first interval. */
  immediate?: boolean;
}

export class Activity {
  asleep = $state(false);
  /** Whether anything polls: only then is a pause worth showing. */
  watching = $state(false);

  private last: number;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private wakers = new Set<() => void>();
  private listening = false;

  constructor(
    private idleMs = IDLE_MS,
    private now: () => number = Date.now,
  ) {
    this.last = now();
  }

  /** Somebody uses the page (or something changed): stay awake, or wake up. */
  touch = (): void =>
    untrack(() => {
      this.last = this.now();
      if (!this.asleep) return;
      this.asleep = false;
      this.schedule(this.idleMs);
      for (const wake of [...this.wakers]) wake();
    });

  /** Run `fn` every `ms()` while awake (after it finished), and at once on waking.
   * Returns the function that stops it. */
  poll(fn: () => unknown, ms: () => number, opts: PollOptions = {}): () => void {
    return untrack(() => this.startPoll(fn, ms, opts));
  }

  private startPoll(fn: () => unknown, ms: () => number, { immediate = true }: PollOptions): () => void {
    let stopped = false;
    let running = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const next = () => {
      if (!stopped && !this.asleep && !timer) timer = setTimeout(run, ms());
    };
    const run = async () => {
      timer = null;
      if (stopped || this.asleep || running) return;
      running = true;
      try {
        await fn();
      } catch {
        // The caller shows its errors
      } finally {
        running = false;
      }
      next();
    };
    const wake = () => {
      if (timer) clearTimeout(timer);
      timer = null;
      void run();
    };
    this.wakers.add(wake);
    this.update();
    if (immediate) void run();
    else next();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
      this.wakers.delete(wake);
      this.update();
    };
  }

  private update() {
    this.watching = this.wakers.size > 0;
    if (this.watching) this.listen();
    else this.unlisten();
  }

  private onVisibility = () => {
    if (document.visibilityState === "visible") this.touch();
  };

  private listen() {
    if (this.listening) return;
    this.listening = true;
    this.last = this.now();
    this.asleep = false;
    if (typeof window !== "undefined") {
      for (const e of EVENTS) window.addEventListener(e, this.touch, { capture: true, passive: true });
      document.addEventListener("visibilitychange", this.onVisibility);
    }
    this.schedule(this.idleMs);
  }

  private unlisten() {
    if (!this.listening) return;
    this.listening = false;
    this.asleep = false;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (typeof window !== "undefined") {
      for (const e of EVENTS) window.removeEventListener(e, this.touch, { capture: true });
      document.removeEventListener("visibilitychange", this.onVisibility);
    }
  }

  private schedule(ms: number) {
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.timer = null;
      if (!this.listening) return;
      const idle = this.now() - this.last;
      if (idle >= this.idleMs) this.asleep = true;
      else this.schedule(this.idleMs - idle);
    }, ms);
  }
}

/** The page's (or app's). */
export const activity = new Activity();
