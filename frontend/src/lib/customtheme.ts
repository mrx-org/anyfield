// The user's own theme ("custom"): a built-in Skeleton theme as base, with some of its
// values changed. Applied as CSS variables on <html> (settings.svelte.ts), so the
// whole UI follows at once. A colour is one base colour per palette: its 11 shades
// (50..950) are made here in OKLCH (OKLab's lightness, chroma and hue), the 500 being
// the base colour itself. Pure: no DOM. The backend checks the same form
// (settings.CustomTheme); download and upload as theme.json.

export const PALETTES = ["primary", "secondary", "tertiary", "success", "warning", "error", "surface"] as const;
export type Palette = (typeof PALETTES)[number];
export const SHADES = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950] as const;
export const SHADOWS = ["none", "sm", "md", "lg", "xl", "2xl"] as const;
export type Shadow = (typeof SHADOWS)[number];

/** The values that can be changed; a missing one or null: as the base theme. */
export interface CustomTheme {
  /** The built-in theme it starts from. */
  base: string;
  /** Base colour per palette, "#rrggbb". */
  colors?: Partial<Record<Palette, string | null>>;
  /** CSS font stacks for text and headings. */
  font_base?: string | null;
  font_heading?: string | null;
  /** Factor on every font size. */
  text_scaling?: number | null;
  /** The spacing unit in rem (Skeleton: 0.25): every padding, margin and gap is a multiple of it. */
  spacing?: number | null;
  /** Corners of buttons, inputs (base) and cards, dialogs (container), in rem. */
  radius_base?: number | null;
  radius_container?: number | null;
  /** Width of borders in px. */
  border_width?: number | null;
  /** Shadow of dialogs, popups and toasts. */
  shadow?: Shadow | null;
}

/** The ranges of the numbers (also what an uploaded theme may have). */
export const LIMITS = {
  text_scaling: { min: 0.75, max: 1.5, step: 0.01 },
  spacing: { min: 0.1, max: 0.4, step: 0.005 },
  radius_base: { min: 0, max: 2, step: 0.05 },
  radius_container: { min: 0, max: 2, step: 0.05 },
  border_width: { min: 0, max: 4, step: 0.5 },
} as const;
export type NumberKey = keyof typeof LIMITS;

/** Shadow strengths: Tailwind's shadow-* values. xl is the default (app.css). */
export const SHADOW_CSS: Record<Shadow, string> = {
  none: "none",
  sm: "0 1px 3px 0 rgb(0 0 0 / 0.1), 0 1px 2px -1px rgb(0 0 0 / 0.1)",
  md: "0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1)",
  lg: "0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)",
  xl: "0 20px 25px -5px rgb(0 0 0 / 0.1), 0 8px 10px -6px rgb(0 0 0 / 0.1)",
  "2xl": "0 25px 50px -12px rgb(0 0 0 / 0.25)",
};

/** Font stacks to choose from (system fonts only: an MCP App may not load web fonts). */
export const FONTS = {
  system: "system-ui, sans-serif",
  neo_grotesque: "Inter, Roboto, 'Helvetica Neue', 'Arial Nova', 'Nimbus Sans', Arial, sans-serif",
  humanist: "Seravek, 'Gill Sans Nova', Ubuntu, Calibri, 'DejaVu Sans', source-sans-pro, sans-serif",
  geometric: "Avenir, Montserrat, Corbel, 'URW Gothic', source-sans-pro, sans-serif",
  rounded: "ui-rounded, 'Hiragino Maru Gothic ProN', Quicksand, Comfortaa, Manjari, 'Arial Rounded MT', Calibri, sans-serif",
  industrial: "Bahnschrift, 'DIN Alternate', 'Franklin Gothic Medium', 'Nimbus Sans Narrow', sans-serif-condensed, sans-serif",
  transitional: "Charter, 'Bitstream Charter', 'Sitka Text', Cambria, serif",
  old_style: "'Iowan Old Style', 'Palatino Linotype', 'URW Palladio L', P052, serif",
  slab: "Rockwell, 'Rockwell Nova', 'Roboto Slab', 'DejaVu Serif', 'Sitka Small', serif",
  mono: "ui-monospace, 'Cascadia Code', 'Source Code Pro', Menlo, Consolas, 'DejaVu Sans Mono', monospace",
} as const;
export type FontName = keyof typeof FONTS;

const HEX = /^#[0-9a-f]{6}$/i;
const FONT = /^[A-Za-z0-9_ ,'".-]{1,300}$/;

export interface Oklch {
  l: number;
  c: number;
  h: number;
}

/** "#rrggbb" in OKLCH (via linear sRGB and OKLab). */
export function hexToOklch(hex: string): Oklch {
  const n = parseInt(hex.slice(1), 16);
  const lin = (v: number) => {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const r = lin((n >> 16) & 255);
  const g = lin((n >> 8) & 255);
  const b = lin(n & 255);
  const l_ = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m_ = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s_ = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l_ + 0.793617785 * m_ - 0.0040720468 * s_;
  const A = 1.9779984951 * l_ - 2.428592205 * m_ + 0.4505937099 * s_;
  const B = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.808675766 * s_;
  const c = Math.hypot(A, B);
  const h = c < 1e-4 ? 0 : ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360;
  return { l: L, c, h };
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** The 11 shades (50..950) from a base colour: lightness from nearly white to dark,
 * with the base colour's own at 500 (kept off the very ends); less chroma towards the
 * ends, the hue as it is. Surface (backgrounds, text) reaches further to both ends. */
export function shades(base: Oklch, palette: Palette): Oklch[] {
  const surface = palette === "surface";
  const [top, bottom] = surface ? [0.985, 0.17] : [0.97, 0.25];
  const mid = clamp(base.l, 0.4, 0.8);
  return SHADES.map((_, i) => {
    const t = Math.abs(i - 5) / 5;
    const l = i < 5 ? mid + (top - mid) * t : mid - (mid - bottom) * t;
    const keep = i < 5 ? 0.25 : 0.5;
    return { l, c: Math.min(base.c, 0.37) * (1 - (1 - keep) * t ** 1.5), h: base.h };
  });
}

/** Text on a shade: dark (the 950) on light shades, light (the 50) on dark ones. */
export const darkText = (shade: Oklch) => shade.l >= 0.6;

export const oklchCss = ({ l, c, h }: Oklch) => `oklch(${l.toFixed(3)} ${c.toFixed(3)} ${h.toFixed(1)})`;

/** The CSS variables for a palette, as in a Skeleton theme. */
export function paletteVars(palette: Palette, hex: string): Record<string, string> {
  const p = `--color-${palette}`;
  const vars: Record<string, string> = {
    [`${p}-contrast-dark`]: `var(${p}-950)`,
    [`${p}-contrast-light`]: `var(${p}-50)`,
  };
  shades(hexToOklch(hex), palette).forEach((s, i) => {
    vars[`${p}-${SHADES[i]}`] = oklchCss(s);
    vars[`${p}-contrast-${SHADES[i]}`] = `var(${p}-contrast-${darkText(s) ? "dark" : "light"})`;
  });
  return vars;
}

/** Every CSS variable the custom theme sets on <html> (the base theme gives the rest). */
export function themeVars(t: CustomTheme): Record<string, string> {
  const vars: Record<string, string> = {};
  for (const p of PALETTES) {
    const hex = t.colors?.[p];
    if (hex) Object.assign(vars, paletteVars(p, hex));
  }
  if (t.font_base) vars["--typo-base--font-family"] = t.font_base;
  if (t.font_heading) vars["--typo-heading--font-family"] = t.font_heading;
  if (t.text_scaling != null) vars["--text-scaling"] = String(t.text_scaling);
  if (t.spacing != null) vars["--spacing"] = `${t.spacing}rem`;
  if (t.radius_base != null) vars["--radius-base"] = `${t.radius_base}rem`;
  if (t.radius_container != null) vars["--radius-container"] = `${t.radius_container}rem`;
  if (t.border_width != null) vars["--default-border-width"] = `${t.border_width}px`;
  if (t.shadow) vars["--shadow-overlay"] = SHADOW_CSS[t.shadow];
  return vars;
}

/** A custom theme from any JSON (an uploaded theme.json, stored settings): checked,
 * without the values that are not set. `themes`: the base themes there are. Throws
 * an Error (English, for the user and the AI) when it is not one. */
export function parseCustomTheme(raw: unknown, themes: readonly string[]): CustomTheme {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new Error("A theme is a JSON object.");
  const o = raw as Record<string, unknown>;
  const known = new Set(["base", "colors", "font_base", "font_heading", "shadow", ...Object.keys(LIMITS)]);
  const unknown = Object.keys(o).filter((k) => !known.has(k));
  if (unknown.length) throw new Error(`Unknown fields: ${unknown.join(", ")}.`);
  if (typeof o.base !== "string" || !themes.includes(o.base)) throw new Error(`base: one of ${themes.join(", ")}.`);
  const t: CustomTheme = { base: o.base };
  if (o.colors != null) {
    if (typeof o.colors !== "object" || Array.isArray(o.colors)) throw new Error("colors: an object.");
    const colors: Partial<Record<Palette, string>> = {};
    for (const [k, v] of Object.entries(o.colors)) {
      if (!(PALETTES as readonly string[]).includes(k)) throw new Error(`colors: unknown palette ${k}.`);
      if (v == null) continue;
      if (typeof v !== "string" || !HEX.test(v)) throw new Error(`colors.${k}: a colour as #rrggbb.`);
      colors[k as Palette] = v.toLowerCase();
    }
    if (Object.keys(colors).length) t.colors = colors;
  }
  for (const k of ["font_base", "font_heading"] as const) {
    const v = o[k];
    if (v == null) continue;
    if (typeof v !== "string" || !FONT.test(v)) throw new Error(`${k}: a CSS font list (letters, spaces, quotes, commas).`);
    t[k] = v;
  }
  for (const k of Object.keys(LIMITS) as NumberKey[]) {
    const v = o[k];
    if (v == null) continue;
    const { min, max } = LIMITS[k];
    if (typeof v !== "number" || !(v >= min && v <= max)) throw new Error(`${k}: a number from ${min} to ${max}.`);
    t[k] = v;
  }
  if (o.shadow != null) {
    if (!(SHADOWS as readonly unknown[]).includes(o.shadow)) throw new Error(`shadow: one of ${SHADOWS.join(", ")}.`);
    t.shadow = o.shadow as Shadow;
  }
  return t;
}
