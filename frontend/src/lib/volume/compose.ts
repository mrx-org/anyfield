// The phantom as a viewer sees it: its tissues combined into one map per property,
// as the gateway's bifti_get_property_maps does, but here, in the browser, for the
// tissues chosen (state field `tissues`):
// - PD (`density`): the sum of the tissue densities, rho = sum_i rho_i
// - T1, T2, T2', ADC, dB0: the density weighted mean sum_i rho_i x_i / rho (0 where rho
//   is 0); infinite values (bifti's default for T1, T2, T2') count as 0
// - B1+, B1-: the magnitude of each tissue's channel mean, density weighted; only if
//   some tissue has other values than bifti's default 1
// Pure: runs in the Web Worker (compose.worker.ts) or, where none can start, on the page.
import { isVolume, scannerAffine, type Phantom, type PropertyValue, type Tissue } from "@mrx-org/bifti";
import { niftiBytes } from "./nifti";

export interface PropertyInfo {
  key: string;
  label: string;
  unit: string;
}

/** The properties in display order, as the gateway names them (get_phantom_maps). */
export const PROPERTIES: PropertyInfo[] = [
  { key: "density", label: "PD", unit: "a.u." },
  { key: "T1", label: "T1", unit: "s" },
  { key: "T2", label: "T2", unit: "s" },
  { key: "T2dash", label: "T2'", unit: "s" },
  { key: "ADC", label: "ADC", unit: "10⁻³ mm²/s" },
  { key: "dB0", label: "dB0", unit: "Hz" },
  { key: "B1plus", label: "B1+", unit: "rel" },
  { key: "B1minus", label: "B1−", unit: "rel" },
];

const B1 = { B1plus: "B1tx", B1minus: "B1rx" } as const;
type Scalar = "T1" | "T2" | "T2dash" | "ADC" | "dB0";

/** One combined map: values (x fastest) on the phantom's grid and its value range. */
export interface Composed {
  property: PropertyInfo;
  data: Float32Array;
  /** 2nd and 98th percentile where the chosen tissues are (rho > 0), as numpy's; [0, 1] if nowhere. */
  range: [number, number];
}

/** The properties a phantom has: all but B1+/B1- where every tissue has the default 1. */
export function availableProperties(phantom: Phantom): PropertyInfo[] {
  const uniformOne = (channels: PropertyValue[]) => channels.every((c) => c === 1);
  return PROPERTIES.filter((p) => !(p.key in B1) || !phantom.tissues.every((t) => uniformOne(t[B1[p.key as keyof typeof B1]])));
}

/** The tissues of `names` the phantom has (null: all). */
export function chosenTissues(phantom: Phantom, names: string[] | null): Tissue[] {
  if (!names) return phantom.tissues;
  const set = new Set(names);
  return phantom.tissues.filter((t) => set.has(t.name));
}

const finite = (x: number) => (Number.isFinite(x) ? x : 0);

/** Per voxel the magnitude of the channel mean (a number if no channel is a map). */
function channelMeanMagnitude(channels: PropertyValue[], n: number): number | Float64Array {
  if (!channels.length) return 1;
  if (channels.every((c) => !isVolume(c))) return Math.abs(channels.reduce<number>((a, c) => a + (c as number), 0) / channels.length);
  const re = new Float64Array(n);
  const im = new Float64Array(n);
  for (const c of channels) {
    if (isVolume(c)) {
      for (let i = 0; i < n; i++) re[i] += c.data[i];
      if (c.imag) for (let i = 0; i < n; i++) im[i] += c.imag[i];
    } else {
      for (let i = 0; i < n; i++) re[i] += c;
    }
  }
  const k = channels.length;
  for (let i = 0; i < n; i++) re[i] = Math.hypot(re[i] / k, im[i] / k);
  return re;
}

function value(t: Tissue, key: string, n: number): number | ArrayLike<number> {
  if (key in B1) return channelMeanMagnitude(t[B1[key as keyof typeof B1]], n);
  const v = t[key as Scalar];
  return isVolume(v) ? v.data : v;
}

/** numpy's default (linear) percentile of sorted values. */
function percentile(sorted: Float64Array, p: number): number {
  const h = ((sorted.length - 1) * p) / 100;
  const lo = Math.floor(h);
  const hi = Math.min(lo + 1, sorted.length - 1);
  return sorted[lo] + (h - lo) * (sorted[hi] - sorted[lo]);
}

/**
 * The map of `key` combined over the tissues `names` (null: all; names the phantom
 * lacks are left out). A key the phantom has not shows PD.
 */
export function compose(phantom: Phantom, names: string[] | null, key: string): Composed {
  const property = availableProperties(phantom).find((p) => p.key === key) ?? PROPERTIES[0];
  const [nx, ny, nz] = phantom.grid.shape;
  const n = nx * ny * nz;
  const rho = new Float64Array(n);
  const sum = new Float64Array(n);
  const density = property.key === "density";
  for (const t of chosenTissues(phantom, names)) {
    const d = t.density.data;
    if (d.length !== n) throw new Error(`Tissue ${t.name}: density has ${d.length} voxels, the grid ${n}`);
    for (let i = 0; i < n; i++) rho[i] += d[i];
    if (density) continue;
    const x = value(t, property.key, n);
    if (typeof x === "number") {
      const f = finite(x);
      for (let i = 0; i < n; i++) sum[i] += d[i] * f;
    } else {
      for (let i = 0; i < n; i++) sum[i] += d[i] * finite(x[i]);
    }
  }
  const data = new Float32Array(n);
  let inside = 0;
  for (let i = 0; i < n; i++) {
    data[i] = density ? rho[i] : rho[i] > 0 ? sum[i] / rho[i] : 0;
    if (rho[i] > 0) inside++;
  }
  let range: [number, number] = [0, 1];
  if (inside) {
    const values = new Float64Array(inside);
    for (let i = 0, j = 0; i < n; i++) if (rho[i] > 0) values[j++] = data[i];
    values.sort();
    range = [percentile(values, 2), percentile(values, 98)];
  }
  return { property, data, range };
}

/** What the viewer gets: the combined map as NIfTI bytes (scanner frame, like the gateway's maps). */
export interface ComposedNifti {
  bytes: ArrayBuffer;
  property: PropertyInfo;
  range: [number, number];
  /** The properties the phantom has. */
  properties: PropertyInfo[];
  /** All its tissues (in the order of its JSON). */
  tissues: string[];
  shape: [number, number, number];
}

export function composeNifti(phantom: Phantom, names: string[] | null, key: string): ComposedNifti {
  const c = compose(phantom, names, key);
  const affine = scannerAffine(phantom, phantom.grid);
  return {
    bytes: niftiBytes(c.data, phantom.grid.shape, affine, c.range),
    property: c.property,
    range: c.range,
    properties: availableProperties(phantom),
    tissues: phantom.tissues.map((t) => t.name),
    shape: [...phantom.grid.shape],
  };
}
