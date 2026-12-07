// What the composing worker does, also usable on the page: load a phantom's bifti .zip
// (by URL, the last few kept) and combine its tissues (compose.ts).
import { loadPhantomFromZip, type Phantom } from "@mrx-org/bifti";
import { composeNifti, type ComposedNifti } from "./compose";

export interface ComposeRequest {
  id: number;
  /** The phantom's bifti .zip (get_phantom_zip). */
  url: string;
  /** null: all. */
  tissues: string[] | null;
  property: string;
}

export type ComposeResponse = { id: number; ok: true; result: ComposedNifti } | { id: number; ok: false; error: string };

/** Phantoms kept loaded (each ~ tens of MB): the current one and the one before. */
const KEEP = 2;

export class ComposeHandler {
  private phantoms = new Map<string, Promise<Phantom>>();

  constructor(private fetchZip: (url: string) => Promise<ArrayBuffer> = defaultFetch) {}

  private phantom(url: string): Promise<Phantom> {
    let p = this.phantoms.get(url);
    if (p) {
      // Most recently used last
      this.phantoms.delete(url);
      this.phantoms.set(url, p);
      return p;
    }
    p = this.fetchZip(url).then((zip) => loadPhantomFromZip(zip, { onWarning: () => {} }));
    p.catch(() => this.phantoms.delete(url));
    this.phantoms.set(url, p);
    while (this.phantoms.size > KEEP) this.phantoms.delete(this.phantoms.keys().next().value!);
    return p;
  }

  async handle(req: ComposeRequest): Promise<ComposeResponse> {
    try {
      const phantom = await this.phantom(req.url);
      return { id: req.id, ok: true, result: composeNifti(phantom, req.tissues, req.property) };
    } catch (e) {
      return { id: req.id, ok: false, error: e instanceof Error ? e.message : String(e) };
    }
  }
}

async function defaultFetch(url: string): Promise<ArrayBuffer> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`Loading the phantom failed (${r.status} ${r.statusText})`);
  return r.arrayBuffer();
}
