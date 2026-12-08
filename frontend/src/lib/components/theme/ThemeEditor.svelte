<script lang="ts">
  // The theme editor: the user's own theme ("custom", lib/customtheme.ts) from a
  // built-in one, changed value by value: base colours (their shades made from them),
  // fonts, font size, spacing, corners, borders and shadow. Every change shows at once
  // on the whole page and is kept shortly after (the user's settings, like the theme
  // choice); a value set back takes the base theme's again. Light and dark are not
  // edited apart: the same palettes serve both (the page's light/dark switch shows
  // either). Download and upload as theme.json. `sel` is not used: the theme is the
  // user's, not the session's.
  import Download from "@lucide/svelte/icons/download";
  import RotateCcw from "@lucide/svelte/icons/rotate-ccw";
  import Upload from "@lucide/svelte/icons/upload";
  import { FileUpload } from "@skeletonlabs/skeleton-svelte";
  import { onDestroy } from "svelte";
  import { m } from "../../../paraglide/messages.js";
  import {
    FONTS,
    LIMITS,
    PALETTES,
    SHADES,
    SHADOWS,
    parseCustomTheme,
    type CustomTheme,
    type FontName,
    type NumberKey,
    type Palette,
    type Shadow,
  } from "../../customtheme";
  import { askConfirm } from "../../dialog.svelte";
  import { formatNumber } from "../../i18n.svelte";
  import { changePrefs, CUSTOM, DEFAULT_THEME, prefs, previewPrefs, THEMES } from "../../settings.svelte";
  import type { Selection } from "../../state/selection";
  import { cssRgba, theme } from "../../theme.svelte";
  import { toaster } from "../../toast";
  import SliderInput from "../SliderInput.svelte";

  let { sel }: { sel: Selection } = $props();

  const active = $derived(prefs.settings.theme === CUSTOM);
  /** The custom theme, or a new one on the theme shown now. */
  const ct = $derived<CustomTheme>(
    prefs.settings.custom_theme ?? {
      base: prefs.settings.theme && prefs.settings.theme !== CUSTOM ? prefs.settings.theme : DEFAULT_THEME,
    },
  );

  const COLOR_LABELS: Record<Palette, () => string> = {
    primary: m.theme_color_primary,
    secondary: m.theme_color_secondary,
    tertiary: m.theme_color_tertiary,
    success: m.theme_color_success,
    warning: m.theme_color_warning,
    error: m.theme_color_error,
    surface: m.theme_color_surface,
  };
  const FONT_LABELS: Record<FontName, () => string> = {
    system: m.theme_font_system,
    neo_grotesque: m.theme_font_neo_grotesque,
    humanist: m.theme_font_humanist,
    geometric: m.theme_font_geometric,
    rounded: m.theme_font_rounded,
    industrial: m.theme_font_industrial,
    transitional: m.theme_font_transitional,
    old_style: m.theme_font_old_style,
    slab: m.theme_font_slab,
    mono: m.theme_font_mono,
  };
  const NUMBERS: { key: NumberKey; label: () => string; unit: string }[] = [
    { key: "spacing", label: m.theme_spacing, unit: "rem" },
    { key: "radius_base", label: m.theme_radius_base, unit: "rem" },
    { key: "radius_container", label: m.theme_radius_container, unit: "rem" },
    { key: "border_width", label: m.theme_border_width, unit: "px" },
  ];
  /** The CSS variable a number sets (to show the base theme's value where it is not set). */
  const NUMBER_VARS: Record<NumberKey, string> = {
    text_scaling: "--text-scaling",
    spacing: "--spacing",
    radius_base: "--radius-base",
    radius_container: "--radius-container",
    border_width: "--default-border-width",
  };

  /** What the page shows now (the custom value or the base theme's), read from <html>. */
  const shown = $derived.by(() => {
    void theme.version;
    const style = getComputedStyle(document.documentElement);
    const numbers = Object.fromEntries(
      Object.entries(NUMBER_VARS).map(([k, v]) => [k, parseFloat(style.getPropertyValue(v)) || 0]),
    ) as Record<NumberKey, number>;
    const colors = Object.fromEntries(
      PALETTES.map((p) => [p, toHex(cssRgba(style.getPropertyValue(`--color-${p}-500`).trim() || "#000"))]),
    ) as Record<Palette, string>;
    return { numbers, colors };
  });

  function toHex([r, g, b]: [number, number, number, number]): string {
    return "#" + [r, g, b].map((v) => Math.round(v * 255).toString(16).padStart(2, "0")).join("");
  }

  // Shown at once, kept once the user pauses (a dragged slider sends many values)
  let saveTimer: ReturnType<typeof setTimeout> | undefined;
  function save() {
    clearTimeout(saveTimer);
    saveTimer = undefined;
    void changePrefs({ theme: CUSTOM, custom_theme: prefs.settings.custom_theme });
  }
  function edit(next: CustomTheme, now = false) {
    previewPrefs({ theme: CUSTOM, custom_theme: next });
    clearTimeout(saveTimer);
    if (now) save();
    else saveTimer = setTimeout(save, 600);
  }
  onDestroy(() => {
    if (saveTimer) save();
  });

  const set = (patch: Partial<CustomTheme>) => edit({ ...ct, ...patch });
  const setColor = (p: Palette, hex: string | null) => set({ colors: { ...ct.colors, [p]: hex } });

  async function resetAll() {
    if (await askConfirm({ title: m.theme_reset_all(), message: m.theme_reset_all_confirm(), danger: true }))
      edit({ base: ct.base }, true);
  }

  async function download() {
    try {
      await sel.client.downloadText("theme.json", "application/json", JSON.stringify(ct, null, 2) + "\n");
    } catch (e) {
      toaster.error({ title: m.theme_not_downloaded(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  async function upload(file: File | undefined) {
    if (!file) return;
    try {
      edit(parseCustomTheme(JSON.parse(await file.text()), THEMES), true);
      toaster.success({ title: m.theme_uploaded() });
    } catch (e) {
      toaster.error({ title: m.theme_not_uploaded(), description: e instanceof Error ? e.message : String(e) });
    }
  }

  const fontKnown = (v: string | null | undefined) => !v || Object.values(FONTS).includes(v as never);
</script>

{#snippet reset(isSet: boolean, onreset: () => void)}
  <button
    type="button"
    class="btn-icon btn-icon-sm hover:preset-tonal {isSet ? '' : 'invisible'}"
    aria-label={m.theme_reset()}
    title={m.theme_reset()}
    onclick={onreset}
  >
    <RotateCcw class="size-3.5" aria-hidden="true" />
  </button>
{/snippet}

{#snippet fontRow(key: "font_base" | "font_heading", label: string)}
  <span>{label}</span>
  <select
    class="select py-0.5 text-xs"
    aria-label={label}
    value={ct[key] ?? ""}
    onchange={(e) => set({ [key]: e.currentTarget.value || null })}
  >
    <option value="">{m.theme_font_inherit()}</option>
    {#each Object.entries(FONTS) as [name, stack] (name)}
      <option value={stack} style="font-family: {stack}">{FONT_LABELS[name as FontName]()}</option>
    {/each}
    {#if !fontKnown(ct[key])}<option value={ct[key]}>{ct[key]}</option>{/if}
  </select>
  {@render reset(!!ct[key], () => set({ [key]: null }))}
{/snippet}

<div class="flex flex-col gap-3 p-2 text-xs text-text">
  <div class="flex flex-wrap items-center gap-1">
    <label class="flex items-center gap-1">
      <span class="text-muted">{m.theme_base()}</span>
      <select class="select w-auto py-0.5 text-xs" value={ct.base} onchange={(e) => edit({ ...ct, base: e.currentTarget.value }, true)}>
        {#each THEMES as t (t)}<option value={t}>{t}</option>{/each}
      </select>
    </label>
    <span class="flex-1"></span>
    <button type="button" class="btn btn-sm hover:preset-tonal text-xs" onclick={download}>
      <Download class="size-4" aria-hidden="true" />
      {m.theme_download()}
    </button>
    <!-- Only the picker of Skeleton's FileUpload, behind a plain button; emptied after each file -->
    <FileUpload class="w-auto" accept="application/json,.json" maxFiles={1}>
      <FileUpload.Context>
        {#snippet children(api)}
          <button type="button" class="btn btn-sm hover:preset-tonal text-xs" onclick={() => api().openFilePicker()}>
            <Upload class="size-4" aria-hidden="true" />
            {m.theme_upload()}
          </button>
          <FileUpload.HiddenInput
            onchange={(e: Event & { currentTarget: HTMLInputElement }) => {
              void upload(e.currentTarget.files?.[0]);
              api().clearFiles();
            }}
          />
        {/snippet}
      </FileUpload.Context>
    </FileUpload>
    <button type="button" class="btn btn-sm hover:preset-tonal text-xs" onclick={resetAll}>
      <RotateCcw class="size-4" aria-hidden="true" />
      {m.theme_reset_all()}
    </button>
  </div>

  {#if !active}
    <div class="flex flex-wrap items-center gap-2 rounded-base bg-panel px-2 py-1">
      <span class="flex-1 text-muted">{m.theme_inactive()}</span>
      <button type="button" class="btn btn-sm preset-filled-primary-500 text-xs" onclick={() => edit(ct, true)}>
        {m.theme_use()}
      </button>
    </div>
  {/if}

  <section class="flex flex-col gap-1">
    <h3 class="font-semibold">{m.theme_section_colors()}</h3>
    <div class="grid grid-cols-[auto_auto_1fr_auto] items-center gap-x-2 gap-y-1">
      {#each PALETTES as p (p)}
        <span>{COLOR_LABELS[p]()}</span>
        <input
          type="color"
          class="h-6 w-10 cursor-pointer rounded-base border border-border bg-transparent"
          aria-label={COLOR_LABELS[p]()}
          value={ct.colors?.[p] ?? shown.colors[p]}
          oninput={(e) => setColor(p, e.currentTarget.value)}
        />
        <div class="flex h-5 min-w-0 overflow-hidden rounded-base" aria-hidden="true">
          {#each SHADES as s (s)}<span class="flex-1" style="background: var(--color-{p}-{s})"></span>{/each}
        </div>
        {@render reset(!!ct.colors?.[p], () => setColor(p, null))}
      {/each}
    </div>
  </section>

  <section class="flex flex-col gap-1">
    <h3 class="font-semibold">{m.theme_section_type()}</h3>
    <div class="grid grid-cols-[auto_1fr_auto] items-center gap-x-2 gap-y-1">
      {@render fontRow("font_base", m.theme_font_base())}
      {@render fontRow("font_heading", m.theme_font_heading())}
      <span>{m.theme_text_scaling()}</span>
      <SliderInput
        label={m.theme_text_scaling()}
        {...LIMITS.text_scaling}
        value={ct.text_scaling ?? shown.numbers.text_scaling}
        onchange={(v) => v !== undefined && set({ text_scaling: v })}
      />
      {@render reset(ct.text_scaling != null, () => set({ text_scaling: null }))}
    </div>
  </section>

  <section class="flex flex-col gap-1">
    <h3 class="font-semibold">{m.theme_section_shape()}</h3>
    <div class="grid grid-cols-[auto_1fr_auto] items-center gap-x-2 gap-y-1">
      {#each NUMBERS as n (n.key)}
        <span>{n.label()} <span class="text-muted">({n.unit})</span></span>
        <SliderInput
          label={n.label()}
          {...LIMITS[n.key]}
          value={ct[n.key] ?? shown.numbers[n.key]}
          onchange={(v) => v !== undefined && set({ [n.key]: v })}
        />
        {@render reset(ct[n.key] != null, () => set({ [n.key]: null }))}
      {/each}
      <span>{m.theme_shadow()}</span>
      <select
        class="select py-0.5 text-xs"
        aria-label={m.theme_shadow()}
        value={ct.shadow ?? "xl"}
        onchange={(e) => set({ shadow: e.currentTarget.value as Shadow })}
      >
        {#each SHADOWS as s (s)}<option value={s}>{s === "none" ? m.theme_shadow_none() : s}</option>{/each}
      </select>
      {@render reset(!!ct.shadow, () => set({ shadow: null }))}
    </div>
    <p class="text-muted">
      {m.theme_spacing_hint({ value: formatNumber((shown.numbers.spacing / 0.25) * 100, 0) })}
    </p>
  </section>

  <div class="flex justify-end">
    <div class="card shadow-overlay border border-border bg-bg px-3 py-2">{m.theme_shadow_preview()}</div>
  </div>
</div>
