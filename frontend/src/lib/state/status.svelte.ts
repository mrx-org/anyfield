// Whether anyfield or the MRX gateway is starting, for the notice in the header.
// Both run on Modal and stop when idle; the next call then waits for a container.
// Only while a call has been waiting for `slowMs` is the server asked
// (get_server_status): no answer in time means anyfield itself is starting, an
// answer tells whether the gateway is. Asking also wakes the gateway: `wake` does
// that once when a page or app opens.

export type ServerState = "ok" | "starting";

export interface StatusAnswer {
  gateway: "running" | "starting" | "idle" | "unknown";
}

export class ServerStatus {
  anyfield = $state<ServerState>("ok");
  gateway = $state<ServerState>("ok");

  private pending = new Map<number, number>();
  private next = 0;
  private lastAnswer = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private asking = false;

  constructor(
    private ask: () => Promise<StatusAnswer>,
    private slowMs = 1500,
    private pollMs = 2000,
    private now: () => number = Date.now,
  ) {}

  /** `call` (a tool call), counted while it waits. */
  track<T>(call: Promise<T>): Promise<T> {
    const id = ++this.next;
    this.pending.set(id, this.now());
    this.schedule(this.slowMs);
    const done = () => {
      this.pending.delete(id);
      this.lastAnswer = this.now();
      this.anyfield = "ok";
      if (!this.pending.size) this.settle();
    };
    call.then(done, done);
    return call;
  }

  /** Ask once (wakes the gateway); errors do not matter. */
  wake(): void {
    this.ask().then(
      () => (this.lastAnswer = this.now()),
      () => {},
    );
  }

  private settle() {
    this.anyfield = "ok";
    this.gateway = "ok";
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  private schedule(ms: number) {
    if (this.timer) return;
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.check();
    }, ms);
  }

  private async check() {
    if (!this.pending.size || this.asking) return;
    const oldest = Math.min(...this.pending.values());
    const waited = this.now() - oldest;
    if (waited < this.slowMs) return this.schedule(this.slowMs - waited);
    this.asking = true;
    const slow = setTimeout(() => {
      // No answer from anyfield since the call started: it is starting
      if (this.lastAnswer < oldest) this.anyfield = "starting";
    }, this.slowMs);
    try {
      const r = await this.ask();
      this.lastAnswer = this.now();
      this.anyfield = "ok";
      if (this.pending.size) this.gateway = r.gateway === "starting" || r.gateway === "idle" ? "starting" : "ok";
    } catch {
      // Unknown: leave it as it is
    } finally {
      clearTimeout(slow);
      this.asking = false;
    }
    if (this.pending.size) this.schedule(this.pollMs);
  }
}
