import { parseNifti, niftiVolume, type Affine, type Phantom, type Tissue, type Volume } from "@mrx-org/bifti";
import { describe, expect, it } from "vitest";
import { availableProperties, compose, composeNifti } from "./compose";
import { niftiBytes } from "./nifti";

const AFFINE: Affine = [
  [2, 0, 0, -3],
  [0, 2, 0, 0],
  [0, 0, 2, 0],
];
const vol = (data: number[]): Volume => ({ shape: [4, 1, 1], affine: AFFINE, data: Float32Array.from(data) });

function tissue(name: string, density: number[], props: Partial<Tissue> = {}): Tissue {
  return { name, density: vol(density), T1: Infinity, T2: Infinity, T2dash: Infinity, ADC: 0, dB0: 0, B1tx: [1], B1rx: [1], ...props };
}

const phantom = (tissues: Tissue[]): Phantom =>
  ({
    config: {} as Phantom["config"],
    tissues,
    grid: { shape: [4, 1, 1], affine: AFFINE },
    patientPosition: "FFS",
    scannerMatrix: [
      [1, 0, 0],
      [0, 1, 0],
      [0, 0, 1],
    ],
  }) as Phantom;

// Two tissues on four voxels: GM in 0..2, WM in 1..2, nothing in 3
const gm = tissue("GM", [1, 0.5, 1, 0], { T1: 1.5, dB0: vol([10, 10, 10, 10]) });
const wm = tissue("WM", [0, 0.5, 1, 0], { T1: 0.8, dB0: vol([-10, -10, -10, -10]) });
const p = phantom([gm, wm]);

describe("compose", () => {
  it("sums the densities", () => {
    expect([...compose(p, null, "density").data]).toEqual([1, 1, 2, 0]);
    expect([...compose(p, ["WM"], "density").data]).toEqual([0, 0.5, 1, 0]);
  });

  it("weights the other properties by density", () => {
    const t1 = compose(p, null, "T1");
    expect(t1.property.label).toBe("T1");
    expect([...t1.data].map((x) => Math.round(x * 1000) / 1000)).toEqual([1.5, 1.15, 1.15, 0]);
    expect([...compose(p, null, "dB0").data]).toEqual([10, 0, 0, 0]);
    expect([...compose(p, ["GM"], "dB0").data]).toEqual([10, 10, 10, 0]);
  });

  it("counts infinite values as 0 and ignores unknown tissues", () => {
    expect([...compose(p, null, "T2").data]).toEqual([0, 0, 0, 0]);
    expect([...compose(p, ["CSF"], "density").data]).toEqual([0, 0, 0, 0]);
    expect(compose(p, ["CSF"], "T1").range).toEqual([0, 1]);
  });

  it("takes the 2nd and 98th percentile where there is tissue", () => {
    const [lo, hi] = compose(p, null, "T1").range;
    expect(lo).toBeCloseTo(1.15);
    expect(hi).toBeCloseTo(1.15 + 0.96 * 0.35); // numpy: index 1.96 of [1.15, 1.15, 1.5]
  });

  it("leaves out B1 where it is the default and shows PD for what the phantom has not", () => {
    expect(availableProperties(p).map((x) => x.key)).toEqual(["density", "T1", "T2", "T2dash", "ADC", "dB0"]);
    expect(compose(p, null, "B1plus").property.key).toBe("density");
    const b1 = phantom([tissue("GM", [1, 1, 0, 0], { B1tx: [vol([0.5, 1, 1, 1]), vol([0.5, 0, 1, 1])] })]);
    expect(availableProperties(b1).map((x) => x.key)).toContain("B1plus");
    expect([...compose(b1, null, "B1plus").data]).toEqual([0.5, 0.5, 0, 0]);
  });

  it("writes a NIfTI in the scanner frame with the range as window", () => {
    const n = composeNifti(p, null, "T1");
    expect(n.tissues).toEqual(["GM", "WM"]);
    expect(n.shape).toEqual([4, 1, 1]);
    const nifti = parseNifti(n.bytes);
    const v = niftiVolume(nifti, 0);
    expect(v.shape).toEqual([4, 1, 1]);
    expect(v.affine).toEqual(AFFINE);
    expect(v.data[0]).toBeCloseTo(1.5);
  });
});

describe("niftiBytes", () => {
  it("reads back with the bifti reader", () => {
    const affine = [
      [0, -3, 0, 10],
      [1, 0, 0, -5],
      [0, 0, 2, 1],
    ];
    const data = Float32Array.from({ length: 24 }, (_, i) => i / 2);
    const v = niftiVolume(parseNifti(niftiBytes(data, [2, 3, 4], affine)), 0);
    expect(v.shape).toEqual([2, 3, 4]);
    expect(v.affine).toEqual(affine);
    expect([...v.data]).toEqual([...data]);
    expect(() => niftiBytes(data, [2, 2, 2], affine)).toThrow(/24 values/);
  });
});
