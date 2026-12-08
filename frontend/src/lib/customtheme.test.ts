import { describe, expect, it } from "vitest";
import { hexToOklch, paletteVars, parseCustomTheme, shades, themeVars } from "./customtheme";

const THEMES = ["cerberus", "rose"];

describe("hexToOklch", () => {
  it("converts sRGB to OKLCH", () => {
    expect(hexToOklch("#ffffff").l).toBeCloseTo(1, 3);
    expect(hexToOklch("#000000").l).toBeCloseTo(0, 3);
    expect(hexToOklch("#808080").c).toBeLessThan(1e-3);
    // Pure red: L 0.628, C 0.258, h 29.2 (as CSS Color 4)
    const red = hexToOklch("#ff0000");
    expect(red.l).toBeCloseTo(0.628, 2);
    expect(red.c).toBeCloseTo(0.258, 2);
    expect(red.h).toBeCloseTo(29.2, 0);
  });
});

describe("shades", () => {
  it("runs from light to dark with the base colour at 500", () => {
    const base = hexToOklch("#3b82f6");
    const s = shades(base, "primary");
    expect(s).toHaveLength(11);
    for (let i = 1; i < s.length; i++) expect(s[i].l).toBeLessThan(s[i - 1].l);
    expect(s[5].l).toBeCloseTo(base.l, 5);
    expect(s[5].c).toBeCloseTo(base.c, 5);
    expect(s[0].c).toBeLessThan(base.c);
    expect(s.every((x) => x.h === base.h)).toBe(true);
  });

  it("keeps a very light or dark base colour off the ends", () => {
    const s = shades(hexToOklch("#fefefe"), "primary");
    expect(s[5].l).toBe(0.8);
    expect(s[0].l).toBeGreaterThan(s[5].l);
  });

  it("reaches further for the surface", () => {
    const base = hexToOklch("#777777");
    expect(shades(base, "surface")[0].l).toBeGreaterThan(shades(base, "primary")[0].l);
    expect(shades(base, "surface")[10].l).toBeLessThan(shades(base, "primary")[10].l);
  });
});

describe("paletteVars", () => {
  it("sets shades and contrast text as a Skeleton theme does", () => {
    const v = paletteVars("primary", "#3b82f6");
    expect(v["--color-primary-500"]).toMatch(/^oklch\(/);
    expect(v["--color-primary-contrast-dark"]).toBe("var(--color-primary-950)");
    expect(v["--color-primary-contrast-50"]).toBe("var(--color-primary-contrast-dark)");
    expect(v["--color-primary-contrast-950"]).toBe("var(--color-primary-contrast-light)");
  });
});

describe("themeVars", () => {
  it("sets only what is changed", () => {
    expect(themeVars({ base: "cerberus" })).toEqual({});
    const v = themeVars({ base: "cerberus", spacing: 0.2, border_width: 0, shadow: "none", font_base: "serif" });
    expect(v).toEqual({
      "--spacing": "0.2rem",
      "--default-border-width": "0px",
      "--shadow-overlay": "none",
      "--typo-base--font-family": "serif",
    });
    expect(Object.keys(themeVars({ base: "cerberus", colors: { error: "#ff0000" } }))).toHaveLength(24);
  });
});

describe("parseCustomTheme", () => {
  it("takes a full theme and drops what is not set", () => {
    const t = parseCustomTheme(
      { base: "rose", colors: { primary: "#AABBCC", error: null }, spacing: 0.2, shadow: "sm", font_heading: null },
      THEMES,
    );
    expect(t).toEqual({ base: "rose", colors: { primary: "#aabbcc" }, spacing: 0.2, shadow: "sm" });
  });

  it("refuses what is no theme", () => {
    for (const bad of [
      null,
      [],
      { base: "neon" },
      { base: "rose", extra: 1 },
      { base: "rose", colors: { brand: "#000000" } },
      { base: "rose", colors: { primary: "red" } },
      { base: "rose", spacing: 5 },
      { base: "rose", spacing: "0.2" },
      { base: "rose", shadow: "huge" },
      { base: "rose", font_base: "x; } body { display: none" },
    ]) {
      expect(() => parseCustomTheme(bad, THEMES), JSON.stringify(bad)).toThrow();
    }
  });
});
