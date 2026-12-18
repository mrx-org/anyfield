// The models the AI chat can run on (Cursor's GET /v1/models) and the choice of one.
// A model has parameters (effort, context, fast, ...) and lists as variants the
// combinations of their values it offers, one of them the default. What is chosen is
// always a variant; changing one parameter picks the nearest variant with that value.

export interface ModelParameter {
  id: string;
  displayName?: string;
  values: { value: string; displayName?: string }[];
}

export interface ParamValue {
  id: string;
  value: string;
}

export interface ModelVariant {
  params: ParamValue[];
  displayName: string;
  isDefault?: boolean;
}

export interface Model {
  id: string;
  displayName?: string;
  aliases?: string[];
  parameters?: ModelParameter[];
  variants?: ModelVariant[];
}

/** What is sent to Cursor (and kept with the chat): a model and its parameters. */
export interface ModelRef {
  id: string;
  params?: ParamValue[];
}

/** A model with the variant chosen. */
export interface ModelChoice {
  model: Model;
  variant: ModelVariant;
}

/** Cursor's automatic routing. */
export const AUTO = "default";

/** Cursor's names carry zero-width spaces. */
export const clean = (name: string | undefined): string => (name ?? "").replace(/[​-‍﻿]/g, "").trim();

export const modelName = (model: Model): string => clean(model.displayName) || model.id;

/** The models that can be chosen: those with at least one variant. */
export const usable = (models: Model[]): Model[] => models.filter((m) => m.variants?.length);

export const defaultVariant = (model: Model): ModelVariant => model.variants!.find((v) => v.isDefault) ?? model.variants![0];

export const valueOf = (variant: ModelVariant, id: string): string | undefined => variant.params.find((p) => p.id === id)?.value;

export const isToggle = (p: ModelParameter): boolean =>
  p.values.length === 2 && p.values.every((v) => v.value === "true" || v.value === "false");

export const refOf = (choice: ModelChoice): ModelRef => ({
  id: choice.model.id,
  params: choice.variant.params.map((p) => ({ id: p.id, value: p.value })),
});

const sameParams = (a: ParamValue[], b: ParamValue[]) =>
  a.length === b.length && a.every((p) => b.some((q) => q.id === p.id && q.value === p.value));

/** The model and variant a stored choice names; its default variant if the parameters
 * fit none, Auto (or the first model) if the model is gone. null without models. */
export function resolve(models: Model[], ref: ModelRef | null): ModelChoice | null {
  const list = usable(models);
  const model =
    (ref && list.find((m) => m.id === ref.id || m.aliases?.includes(ref.id))) ?? list.find((m) => m.id === AUTO) ?? list[0];
  if (!model) return null;
  const params = model.id === ref?.id ? (ref.params ?? []) : null;
  const variant = (params && model.variants!.find((v) => sameParams(v.params, params))) || defaultVariant(model);
  return { model, variant };
}

/** How far `index` is from `from` in the order tried: same, one before, one after, two before, ... */
const rank = (from: number, index: number): number => {
  if (index < 0) return Number.MAX_SAFE_INTEGER;
  if (from < 0) return index;
  const d = index - from;
  return d === 0 ? 0 : d < 0 ? -2 * d - 1 : 2 * d;
};

/** The variant after setting parameter `id` to `value`: one with that value that changes
 * as few other parameters as possible; on a tie the earlier ones (in the model's order),
 * each as little as possible. `missing`: no variant has the value (the list is wrong),
 * then the nearest value is taken. */
export function choose(choice: ModelChoice, id: string, value: string): { variant: ModelVariant; missing: boolean } {
  const params = choice.model.parameters ?? [];
  const variants = choice.model.variants!;
  const missing = !variants.some((v) => valueOf(v, id) === value);
  const index = (p: ModelParameter, val: string | undefined) => p.values.findIndex((x) => x.value === val);
  // Most significant first: the parameter set by hand, then the others from the last to the first
  const order = [...params.filter((p) => p.id === id), ...params.filter((p) => p.id !== id).reverse()];
  const key = (v: ModelVariant): number[] => {
    const ranks = order.map((p) => rank(index(p, p.id === id ? value : valueOf(choice.variant, p.id)), index(p, valueOf(v, p.id))));
    return [ranks.filter((r) => r > 0).length, ...ranks];
  };
  const compare = (a: number[], b: number[]) => {
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] - b[i];
    return 0;
  };
  let best = variants[0];
  let bestKey = key(best);
  for (const v of variants.slice(1)) {
    const k = key(v);
    if (compare(k, bestKey) < 0) [best, bestKey] = [v, k];
  }
  return { variant: best, missing };
}

/** The models by the first word of their name (Auto apart), in the order of the list. */
export function groups(models: Model[]): { auto: Model | null; groups: { name: string; models: Model[] }[] } {
  const out: { name: string; models: Model[] }[] = [];
  let auto: Model | null = null;
  for (const model of usable(models)) {
    if (model.id === AUTO) {
      auto = model;
      continue;
    }
    const name = modelName(model).split(/[\s-]/)[0] || model.id;
    const group = out.find((g) => g.name === name);
    if (group) group.models.push(model);
    else out.push({ name, models: [model] });
  }
  return { auto, groups: out };
}

/** The model's name and what the variant sets ("Grok 4.7" + "High Fast"). Cursor's names
 * of variants mostly are the model's alone, so the rest is made of the values, as
 * Cursor shows it: switches by their name when on, the context not. */
export function label(model: Model, variant: ModelVariant): { name: string; extra: string } {
  const extra = (model.parameters ?? [])
    .filter((p) => p.id !== "context")
    .map((p) => {
      const value = valueOf(variant, p.id);
      if (isToggle(p)) return value === "true" ? clean(p.displayName) || p.id : "";
      return valueName(p, value);
    })
    .filter(Boolean)
    .join(" ");
  return { name: modelName(model), extra };
}

/** The displayed text of a parameter's value. */
export const valueName = (p: ModelParameter, value: string | undefined): string =>
  clean(p.values.find((v) => v.value === value)?.displayName) || (value ?? "");
