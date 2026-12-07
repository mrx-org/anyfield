// A NIfTI-1 file (single .nii, float32, little endian) from a volume in memory, for
// the viewer (NiiVue reads it like one from a URL).

const HEADER = 348;
/** Header plus the 4 bytes of an empty extension: where the voxels start. */
const VOX_OFFSET = 352;
const FLOAT32 = 16;
const MM = 2;
/** sform_code: scanner-based anatomical coordinates. */
const SCANNER_ANAT = 1;

/**
 * NIfTI-1 bytes of `data` (x fastest) on a grid of `shape` voxels with the voxel to
 * world (mm) `affine` (upper 3 rows) as sform. Optionally the window `cal`.
 */
export function niftiBytes(
  data: Float32Array,
  shape: [number, number, number],
  affine: number[][],
  cal?: [number, number] | null,
): ArrayBuffer {
  const n = shape[0] * shape[1] * shape[2];
  if (data.length !== n) throw new Error(`niftiBytes: ${data.length} values for ${shape.join("×")} voxels`);
  const buf = new ArrayBuffer(VOX_OFFSET + data.byteLength);
  const v = new DataView(buf);
  v.setInt32(0, HEADER, true);
  [3, ...shape, 1, 1, 1, 1].forEach((d, i) => v.setInt16(40 + 2 * i, d, true));
  v.setInt16(70, FLOAT32, true);
  v.setInt16(72, 32, true); // bitpix
  const voxel = [0, 1, 2].map((j) => Math.hypot(affine[0][j], affine[1][j], affine[2][j]));
  [1, ...voxel, 0, 0, 0, 0].forEach((p, i) => v.setFloat32(76 + 4 * i, p, true));
  v.setFloat32(108, VOX_OFFSET, true);
  v.setFloat32(112, 1, true); // scl_slope
  v.setFloat32(116, 0, true); // scl_inter
  v.setUint8(123, MM); // xyzt_units
  if (cal) {
    v.setFloat32(124, cal[1], true); // cal_max
    v.setFloat32(128, cal[0], true); // cal_min
  }
  v.setInt16(254, SCANNER_ANAT, true); // sform_code (qform_code stays 0)
  for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) v.setFloat32(280 + 16 * r + 4 * c, affine[r][c], true);
  [0x6e, 0x2b, 0x31, 0].forEach((b, i) => v.setUint8(344 + i, b)); // "n+1\0"
  new Float32Array(buf, VOX_OFFSET, n).set(data);
  return buf;
}
