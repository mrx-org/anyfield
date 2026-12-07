// The page's side of the composing worker: one worker per page, shared by every
// viewer (the phantom is loaded once). Where no worker can start (e.g. a host's
// sandbox forbids it), the same code runs on the page.
import ComposeWorker from "./compose.worker?worker&inline";
import type { ComposedNifti } from "./compose";
import { ComposeHandler, type ComposeRequest, type ComposeResponse } from "./handler";

type Pending = { req: ComposeRequest; resolve: (r: ComposedNifti) => void; reject: (e: Error) => void };

export class Composer {
  private worker: Worker | null = null;
  private local: ComposeHandler | null = null;
  private pending = new Map<number, Pending>();
  private next = 1;

  constructor() {
    try {
      this.worker = new ComposeWorker();
      this.worker.onmessage = (e: MessageEvent<ComposeResponse>) => this.settle(e.data);
      // The worker did not start (or died): what it had runs on the page
      this.worker.onerror = (e) => {
        e.preventDefault();
        this.worker?.terminate();
        this.worker = null;
        for (const p of this.pending.values()) void this.runLocally(p.req);
      };
    } catch {
      this.worker = null;
    }
  }

  /** The map of `property` combined over `tissues` (null: all) of the phantom at `url`. */
  compose(url: string, tissues: string[] | null, property: string): Promise<ComposedNifti> {
    const req: ComposeRequest = { id: this.next++, url, tissues: tissues && [...tissues], property };
    return new Promise((resolve, reject) => {
      this.pending.set(req.id, { req, resolve, reject });
      if (this.worker) this.worker.postMessage(req);
      else void this.runLocally(req);
    });
  }

  private async runLocally(req: ComposeRequest) {
    this.local ??= new ComposeHandler();
    this.settle(await this.local.handle(req));
  }

  private settle(res: ComposeResponse) {
    const p = this.pending.get(res.id);
    if (!p) return;
    this.pending.delete(res.id);
    if (res.ok) p.resolve(res.result);
    else p.reject(new Error(res.error));
  }
}

let shared: Composer | null = null;

/** The page's composer (started on first use). */
export const composer = () => (shared ??= new Composer());
