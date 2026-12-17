import { describe, expect, it } from "vitest";
import { DEFAULT_STATE } from "./patch";
import { MAX_RECENT_NIFTIS, niftiLabel, recentPatch, withRecent } from "./niftis";

const n = (i: number) => ({ url: `https://gw.test/files/${i}`, title: `r${i}`, phase_url: null });

describe("recent NIfTIs", () => {
  it("puts the newest in front, each URL once, at most the cap", () => {
    expect(withRecent([n(1), n(2), n(3)], n(2))).toEqual([n(2), n(1), n(3)]);
    const many = Array.from({ length: MAX_RECENT_NIFTIS }, (_, i) => n(i));
    const r = withRecent(many, n(99));
    expect(r).toHaveLength(MAX_RECENT_NIFTIS);
    expect(r[0]).toEqual(n(99));
    expect(r.at(-1)).toEqual(n(MAX_RECENT_NIFTIS - 2));
  });

  it("patches only when the front changes", () => {
    const state = { ...DEFAULT_STATE, niftis: [n(1), n(2)] };
    expect(recentPatch(state, n(1))).toBeNull();
    expect(recentPatch(state, n(2))).toEqual({ niftis: [n(2), n(1)] });
    expect(recentPatch(state, { ...n(1), title: "other" })).toEqual({ niftis: [{ ...n(1), title: "other" }, n(2)] });
  });

  it("keeps the phantom (url null) like a NIfTI, once", () => {
    const phantom = { url: null, title: "", phase_url: null };
    expect(withRecent([n(1), phantom, n(2)], phantom)).toEqual([phantom, n(1), n(2)]);
    expect(recentPatch({ ...DEFAULT_STATE, niftis: [phantom] }, phantom)).toBeNull();
  });

  it("keeps a complex image's phase with its magnitude", () => {
    const phase = "https://gw.test/files/p";
    const state = { ...DEFAULT_STATE, niftis: [n(1)] };
    expect(withRecent([], { url: n(1).url, title: "x" })).toEqual([{ url: n(1).url, title: "x", phase_url: null }]);
    expect(recentPatch(state, { ...n(1), phase_url: phase })).toEqual({ niftis: [{ ...n(1), phase_url: phase }] });
  });

  it("names a NIfTI by its file without extension, a title of its own quoted", () => {
    expect(niftiLabel({ url: "https://gw/files/abc", title: "prot-0001-magnitude.nii.gz" })).toEqual({
      text: "prot-0001-magnitude",
      quoted: false,
    });
    expect(niftiLabel({ url: "https://gw/files/abc", title: "TSE axial, 0°" })).toEqual({ text: "TSE axial, 0°", quoted: true });
    expect(niftiLabel({ url: "https://gw/x/brain.nii", title: "" })).toEqual({ text: "brain", quoted: false });
  });
});
