import type { AbsoluteFov, Fov, FovChoice, FovTransform, RelativeFov, Vec3 } from "../types";

export type Mat3 = [Vec3, Vec3, Vec3];

const rad = (deg: number) => (deg * Math.PI) / 180;

/** Rotation matrix for `rotation_deg`: about x first, then y, then z (R = Rz·Ry·Rx), as on the server and in v3. */
export function rotationMatrix([ax, ay, az]: Vec3): Mat3 {
  const [cx, sx, cy, sy, cz, sz] = [Math.cos(rad(ax)), Math.sin(rad(ax)), Math.cos(rad(ay)), Math.sin(rad(ay)), Math.cos(rad(az)), Math.sin(rad(az))];
  return [
    [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
    [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
    [-sy, cy * sx, cy * cx],
  ];
}

export function apply(m: Mat3, v: Vec3): Vec3 {
  return [
    m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
    m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
    m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
  ];
}

/** Matrix product a·b. */
export function multiply(a: Mat3, b: Mat3): Mat3 {
  const r = (i: number, j: number) => a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j];
  return [
    [r(0, 0), r(0, 1), r(0, 2)],
    [r(1, 0), r(1, 1), r(1, 2)],
    [r(2, 0), r(2, 1), r(2, 2)],
  ];
}

const deg = (r: number) => (r * 180) / Math.PI;

/** `rotation_deg` (about x, then y, then z) of a rotation matrix; the inverse of `rotationMatrix`.
 * In gimbal lock (y = ±90°) the x angle is 0. */
export function eulerFromMatrix(m: Mat3): Vec3 {
  const sy = Math.max(-1, Math.min(1, -m[2][0]));
  const ay = Math.asin(sy);
  if (Math.abs(sy) > 1 - 1e-9) return [0, deg(ay), deg(Math.atan2(-m[0][1], m[1][1]))];
  return [deg(Math.atan2(m[2][1], m[2][2])), deg(ay), deg(Math.atan2(m[1][0], m[0][0]))];
}

/** The rotation `rotation_deg` followed by a turn of `angle` degrees about world axis
 * `axis` (0: x, 1: y, 2: z), as `rotation_deg` again. */
export function rotateAboutWorldAxis(rotation: Vec3, axis: 0 | 1 | 2, angle: number): Vec3 {
  const turn: Vec3 = [0, 0, 0];
  turn[axis] = angle;
  return eulerFromMatrix(multiply(rotationMatrix(turn), rotationMatrix(rotation)));
}

/** Index of the box axis (0: x, 1: y, 2: z of the FOV) that points most along world axis `world`. */
export function boxAxisAlong(rotation: Vec3, world: 0 | 1 | 2): 0 | 1 | 2 {
  const row = rotationMatrix(rotation)[world].map(Math.abs);
  return row.indexOf(Math.max(...row)) as 0 | 1 | 2;
}

/** Box point in FOV coordinates (mm, relative to the center) → world mm. */
export function fovToWorld(fov: Fov, local: Vec3): Vec3 {
  const r = apply(rotationMatrix(fov.rotation_deg), local);
  return [r[0] + fov.center_mm[0], r[1] + fov.center_mm[1], r[2] + fov.center_mm[2]];
}

/** The 8 corners of the FOV box in world mm. */
export function fovCorners(fov: Fov): Vec3[] {
  const [hx, hy, hz] = fov.size_mm.map((s) => s / 2);
  const out: Vec3[] = [];
  for (const z of [-hz, hz]) for (const y of [-hy, hy]) for (const x of [-hx, hx]) out.push(fovToWorld(fov, [x, y, z]));
  return out;
}

const CUBE_TRIS = [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 3, 2, 6, 3, 6, 7, 0, 3, 7, 0, 7, 4, 1, 5, 6, 1, 6, 2];

/**
 * Wireframe mesh of the FOV box (world mm): a thin square tube along each of
 * the 12 edges, plus a cross in the central slice plane (as in v3; none for `crossMm` 0).
 */
export function fovMesh(fov: Fov, edgeMm = 0.8, crossMm = 0.4): { pts: Float32Array; tris: Uint32Array } {
  const pts: number[] = [];
  const tris: number[] = [];
  const [hx, hy, hz] = fov.size_mm.map((s) => s / 2);
  const tube = (min: Vec3, max: Vec3) => {
    const base = pts.length / 3;
    const corners: Vec3[] = [
      [min[0], min[1], min[2]], [max[0], min[1], min[2]], [max[0], max[1], min[2]], [min[0], max[1], min[2]],
      [min[0], min[1], max[2]], [max[0], min[1], max[2]], [max[0], max[1], max[2]], [min[0], max[1], max[2]],
    ];
    for (const c of corners) pts.push(...fovToWorld(fov, c));
    for (const i of CUBE_TRIS) tris.push(base + i);
  };
  const edges = (t: number, zs: number[]) => {
    for (const z of zs) {
      for (const y of [-hy, hy]) tube([-hx, y - t, z - t], [hx, y + t, z + t]);
      for (const x of [-hx, hx]) tube([x - t, -hy, z - t], [x + t, hy, z + t]);
    }
  };
  const e = edgeMm / 2;
  edges(e, [-hz, hz]);
  for (const x of [-hx, hx]) for (const y of [-hy, hy]) tube([x - e, y - e, -hz], [x + e, y + e, hz]);
  if (crossMm <= 0) return { pts: new Float32Array(pts), tris: new Uint32Array(tris) };
  const c = crossMm / 2;
  edges(c, [0]);
  tube([-hx, -c, -c], [hx, c, c]);
  tube([-c, -hy, -c], [c, hy, c]);
  return { pts: new Float32Array(pts), tris: new Uint32Array(tris) };
}

// --- The user's FoV: relative (a transform of the sequence's own) or absolute (a box) ---
// As the server's (fov.py); the transform is T(x) = scale · R · x + position.

/** The sequence's own FoV size when it is not known (yet): as the server's default. */
export const DEFAULT_BASE_MM: Vec3 = [200, 200, 100];
/** Ratios of a box to the base FoV that differ by more than this are not uniform. */
const UNIFORM_TOL = 1e-6;
export const MIN_SCALE = 0.01;
export const MAX_SCALE = 100;

const round6 = (v: number) => Math.round(v * 1e6) / 1e6 + 0;

/** The sequence's own FoV: at the isocentre, in its own axes. */
export function baseBox(size: Vec3): Fov {
  return { center_mm: [0, 0, 0], rotation_deg: [0, 0, 0], size_mm: [...size] as Vec3 };
}

/** T(box): a box of the untransformed sequence (its base FoV, an FoE) as the transform moves it. */
export function transformBox(t: FovTransform, box: Fov): Fov {
  const r = rotationMatrix(t.rotation_deg);
  const c = apply(r, box.center_mm);
  return {
    center_mm: c.map((v, i) => round6(t.scale * v + t.position_mm[i])) as Vec3,
    rotation_deg: eulerFromMatrix(multiply(r, rotationMatrix(box.rotation_deg))),
    size_mm: box.size_mm.map((s) => round6(t.scale * s)) as Vec3,
  };
}

/** The uniform scale from the base FoV to `size`: the geometric mean of the ratios, and
 * whether they differ per axis (then the mean stands in for them). */
export function scaleOf(size: Vec3, base: Vec3): { scale: number; nonUniform: boolean } {
  const ratios = size.map((s, i) => s / base[i]);
  const scale = Math.cbrt(ratios[0] * ratios[1] * ratios[2]);
  return { scale, nonUniform: Math.max(...ratios) / Math.min(...ratios) - 1 > UNIFORM_TOL };
}

/** The transform the sequence is loaded with for the user's FoV. */
export function transformOf(choice: FovChoice, base: Vec3): { transform: FovTransform; nonUniform: boolean } {
  if (choice.mode === "relative") return { transform: choice.transform, nonUniform: false };
  const { scale, nonUniform } = scaleOf(choice.box.size_mm, base);
  return { transform: { position_mm: choice.box.center_mm, rotation_deg: choice.box.rotation_deg, scale }, nonUniform };
}

/** The user's FoV as a box: an absolute one as it is, a relative one T(base FoV). */
export function boxOf(choice: FovChoice, base: Vec3): Fov {
  return choice.mode === "absolute" ? choice.box : transformBox(choice.transform, baseBox(base));
}

/** The user's FoV in another mode, the same box where it can be (relative from a
 * box of another shape: the geometric mean of its scale, `nonUniform`). */
export function withMode(choice: FovChoice, mode: FovChoice["mode"], base: Vec3): { fov: FovChoice; nonUniform: boolean } {
  if (mode === choice.mode) return { fov: choice, nonUniform: false };
  if (mode === "absolute") return { fov: { mode: "absolute", box: boxOf(choice, base) } satisfies AbsoluteFov, nonUniform: false };
  const { transform, nonUniform } = transformOf(choice, base);
  const scale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, transform.scale));
  return { fov: { mode: "relative", transform: { ...transform, scale } } satisfies RelativeFov, nonUniform };
}

/** The user's FoV after its box was edited (dragged in the viewer): absolute, the box;
 * relative, its centre and rotation, and a size as the geometric mean of the scale. */
export function withBox(choice: FovChoice, change: Partial<Fov>, base: Vec3): { fov: FovChoice; nonUniform: boolean } {
  if (choice.mode === "absolute") return { fov: { mode: "absolute", box: { ...choice.box, ...change } }, nonUniform: false };
  const t = choice.transform;
  let scale = t.scale;
  let nonUniform = false;
  if (change.size_mm) {
    ({ scale, nonUniform } = scaleOf(change.size_mm, base));
    scale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, scale));
  }
  return {
    fov: {
      mode: "relative",
      transform: { position_mm: change.center_mm ?? t.position_mm, rotation_deg: change.rotation_deg ?? t.rotation_deg, scale },
    },
    nonUniform,
  };
}

/** A box grown by `factor` per axis about its centre (the Field of Crop in mode "fov"). */
export function grown(box: Fov, factor: Vec3): Fov {
  return { ...box, size_mm: box.size_mm.map((s, i) => s * factor[i]) as Vec3 };
}
