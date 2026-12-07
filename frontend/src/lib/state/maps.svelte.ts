import type { AnyfieldClient } from "../client/anyfield";
import type { PhantomChoice, PhantomMaps, ScanGrid, ViewVolume } from "../types";

/**
 * The display maps of the chosen phantom (loaded on demand from the gateway, not
 * part of the state). With a grid: the maps resliced onto the planned scan grid.
 */
export class MapsLoader {
  maps = $state<PhantomMaps | null>(null);
  loading = $state(false);
  error = $state<string | null>(null);
  private id: string | null = null;

  constructor(private client: AnyfieldClient) {}

  /** Load the maps of `phantom` (on `grid`, of `tissues` only) unless they are already loaded or loading. */
  load(phantom: PhantomChoice | null, grid?: ScanGrid, tissues?: string[] | null): void {
    const id = JSON.stringify([phantom, grid ?? null, tissues ?? null]);
    if (id === this.id) return;
    this.id = id;
    this.loading = true;
    this.error = null;
    this.client.getPhantomMaps(phantom, grid && $state.snapshot(grid), tissues && [...tissues]).then(
      (m) => {
        if (this.id !== id) return;
        this.maps = m;
        this.loading = false;
      },
      (e) => {
        if (this.id !== id) return;
        this.maps = null;
        this.loading = false;
        this.error = e instanceof Error ? e.message : String(e);
      },
    );
  }
}

/** File name for NiiVue, which tells the format by its extension (gateway URLs end in the hash). */
export function niftiName(url: string): string {
  const last = url.split("/").pop() || "map";
  return /\.nii(\.gz)?$/.test(last) ? last : `${last}.nii.gz`;
}

/** The map of `property` (else the first one, PD) as a volume for the viewer. */
export function mapsVolume(maps: PhantomMaps | null, property: string): ViewVolume | null {
  const p = maps?.properties.find((x) => x.key === property) ?? maps?.properties[0];
  return p ? { id: p.url, url: p.url, name: niftiName(p.url), range: p.range, label: p.label, unit: p.unit } : null;
}
