import { describe, expect, it } from "vitest";
import { DEFAULT_STATE } from "./patch";
import { MAX_RECENT_NIFTIS, recentPatch, withRecent } from "./niftis";

const n = (i: number) => ({ url: `https://gw.test/files/${i}`, title: `r${i}` });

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
    const phantom = { url: null, title: "" };
    expect(withRecent([n(1), phantom, n(2)], phantom)).toEqual([phantom, n(1), n(2)]);
    expect(recentPatch({ ...DEFAULT_STATE, niftis: [phantom] }, phantom)).toBeNull();
  });
});
