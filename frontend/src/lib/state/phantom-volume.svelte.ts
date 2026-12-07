import type { AnyfieldClient } from "../client/anyfield";
import type { PropertyInfo } from "../volume/compose";
import { composer } from "../volume/composer";
import type { PhantomChoice, ViewVolume } from "../types";

/**
 * The chosen phantom as the viewer shows it: its tissues combined into the map of one
 * property, here in the browser (Web Worker) from the phantom's .zip on a coarser grid
 * (`get_phantom_zip`). Not part of the state. The volume shown stays until the next
 * one is there.
 */
export class PhantomVolume {
  volume = $state.raw<ViewVolume | null>(null);
  /** The properties the phantom has (for the dropdown). */
  properties = $state.raw<PropertyInfo[]>([]);
  /** How much coarser than the phantom's own grid (1: not). */
  coarsening = $state(1);
  loading = $state(false);
  error = $state<string | null>(null);
  private id: string | null = null;

  constructor(private client: AnyfieldClient) {}

  /** Show `property` of `phantom` (null: the default) over `tissues` (null: all). */
  load(phantom: PhantomChoice | null, tissues: string[] | null, property: string): void {
    const t = tissues?.length ? [...tissues].sort() : null;
    const id = JSON.stringify([phantom, t, property]);
    if (id === this.id) return;
    this.id = id;
    this.loading = true;
    this.error = null;
    void this.run(id, phantom && $state.snapshot(phantom), t, property);
  }

  private async run(id: string, phantom: PhantomChoice | null, tissues: string[] | null, property: string) {
    try {
      const zip = await this.client.getPhantomZip(phantom);
      if (this.id !== id) return;
      const c = await composer().compose(zip.url, tissues, property);
      if (this.id !== id) return;
      this.volume = {
        id,
        bytes: c.bytes,
        name: `${zip.sha256.slice(0, 12)}-${c.property.key}.nii`,
        range: c.range,
        label: c.property.label,
        unit: c.property.unit,
      };
      this.properties = c.properties;
      this.coarsening = zip.coarsening;
      this.loading = false;
    } catch (e) {
      if (this.id !== id) return;
      this.loading = false;
      this.error = e instanceof Error ? e.message : String(e);
    }
  }
}
