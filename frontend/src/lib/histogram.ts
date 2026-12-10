/** Histogram of `values` between `min` and `max` in `bins` bins, as log10(count + 1)
 * scaled to 0..1 (the highest bin is 1). Values outside the range count in the first or
 * last bin; values that are not finite are skipped. Of more than `maxSamples` values,
 * every n-th is counted. `scale` turns a stored value into the shown one (NIfTI slope). */
export function logHistogram(
  values: ArrayLike<number>,
  min: number,
  max: number,
  bins = 256,
  maxSamples = 2_000_000,
  scale: (v: number) => number = (v) => v,
): Float32Array {
  const counts = new Float32Array(bins);
  if (!bins) return counts;
  const perBin = bins / (max - min || 1);
  const step = Math.max(1, Math.ceil(values.length / maxSamples));
  for (let i = 0; i < values.length; i += step) {
    const v = scale(values[i]);
    if (!Number.isFinite(v)) continue;
    const b = Math.floor((v - min) * perBin);
    counts[b < 0 ? 0 : b >= bins ? bins - 1 : b]++;
  }
  let top = 0;
  for (let i = 0; i < bins; i++) {
    counts[i] = Math.log10(counts[i] + 1);
    if (counts[i] > top) top = counts[i];
  }
  if (top) for (let i = 0; i < bins; i++) counts[i] /= top;
  return counts;
}

/** Smallest and largest finite value of `values` (all of them, unlike NiiVue's
 * `global_min`/`global_max`, which see only the middle half of each axis); null if
 * there is none. `scale` as in `logHistogram`. */
export function valueRange(values: ArrayLike<number>, scale: (v: number) => number = (v) => v): [number, number] | null {
  let lo = Infinity;
  let hi = -Infinity;
  for (let i = 0; i < values.length; i++) {
    const v = scale(values[i]);
    if (!Number.isFinite(v)) continue;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  return lo <= hi ? [lo, hi] : null;
}

/** How far the histogram reaches beyond the values (10 %). */
const HIST_MARGIN = 1.1;

/**
 * The histogram's axis and the window to start with, for values in [min, max]: from 0
 * (or to 0) on the side without values, else from the values on, the axis 10 % beyond.
 * - 0 ≤ min: axis [0, 1.1 max], window [0, max]
 * - min < 0 < max: axis [1.1 min, 1.1 max], window [min, max]
 * - max ≤ 0: axis [1.1 min, 0], window [min, 0]
 * Values all 0 (nothing to span): [0, 1] for both.
 */
export function defaultView(min: number, max: number): { axis: [number, number]; window: [number, number] } {
  const window: [number, number] = min >= 0 ? [0, max] : max <= 0 ? [min, 0] : [min, max];
  const axis: [number, number] = [Math.min(0, HIST_MARGIN * min), Math.max(0, HIST_MARGIN * max)];
  if (window[0] === window[1]) return { axis: [0, 1], window: [0, 1] };
  return { axis, window };
}

/** `axis` widened to hold `window`. */
export function widen(axis: [number, number], window: [number, number]): [number, number] {
  return [Math.min(axis[0], window[0]), Math.max(axis[1], window[1])];
}

/**
 * Smallest and largest finite value in the voxel box from `start` to `end` (both
 * corners included, in any order), read with `value(x, y, z)`; null if there is none
 * or all are equal (nothing to window).
 */
export function boxRange(
  start: ArrayLike<number>,
  end: ArrayLike<number>,
  value: (x: number, y: number, z: number) => number,
): [number, number] | null {
  const [x0, x1] = [Math.min(start[0], end[0]), Math.max(start[0], end[0])];
  const [y0, y1] = [Math.min(start[1], end[1]), Math.max(start[1], end[1])];
  const [z0, z1] = [Math.min(start[2], end[2]), Math.max(start[2], end[2])];
  let lo = Infinity;
  let hi = -Infinity;
  for (let z = z0; z <= z1; z++)
    for (let y = y0; y <= y1; y++)
      for (let x = x0; x <= x1; x++) {
        const v = value(x, y, z);
        if (!Number.isFinite(v)) continue;
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
  return lo < hi ? [lo, hi] : null;
}
