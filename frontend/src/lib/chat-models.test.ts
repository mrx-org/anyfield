import { describe, expect, it } from "vitest";
import { choose, groups, label, type Model, type ModelVariant, resolve, valueOf } from "./chat-models";

/** A model with every combination of the values, except those `skip` refuses. */
function model(id: string, values: Record<string, string[]>, skip: (p: Record<string, string>) => boolean = () => false): Model {
  const ids = Object.keys(values);
  let combos: Record<string, string>[] = [{}];
  for (const p of ids) combos = combos.flatMap((c) => values[p].map((v) => ({ ...c, [p]: v })));
  const variants: ModelVariant[] = combos
    .filter((c) => !skip(c))
    .map((c, i) => ({ params: ids.map((p) => ({ id: p, value: c[p] })), displayName: `${id} ${ids.map((p) => c[p]).join(" ")}`, isDefault: i === 0 }));
  return { id, displayName: id, parameters: ids.map((p) => ({ id: p, values: values[p].map((value) => ({ value })) })), variants };
}

const at = (m: Model, params: Record<string, string>) => m.variants!.find((v) => v.params.every((p) => params[p.id] === p.value))!;
const params = (v: ModelVariant) => Object.fromEntries(v.params.map((p) => [p.id, p.value]));

describe("choosing a parameter", () => {
  // As GPT-5.5: no 1M context with fast
  const gpt = model(
    "GPT-5.5",
    { context: ["272k", "1m"], reasoning: ["none", "low", "medium", "high"], fast: ["false", "true"] },
    (c) => c.context === "1m" && c.fast === "true",
  );

  it("keeps the others when the combination exists", () => {
    const r = choose({ model: gpt, variant: at(gpt, { context: "272k", reasoning: "low", fast: "false" }) }, "reasoning", "high");
    expect(params(r.variant)).toEqual({ context: "272k", reasoning: "high", fast: "false" });
    expect(r.missing).toBe(false);
  });

  it("changes another parameter when it does not", () => {
    const r = choose({ model: gpt, variant: at(gpt, { context: "1m", reasoning: "medium", fast: "false" }) }, "fast", "true");
    expect(params(r.variant)).toEqual({ context: "272k", reasoning: "medium", fast: "true" });
  });

  it("changes as few parameters as possible, on a tie the earlier", () => {
    const values = { a: ["0", "1"], b: ["0", "1", "2"], c: ["0", "1"] };
    /** With c=1 only the combinations of a and b named. */
    const only = (ab: string[]) => (x: Record<string, string>) => x.c === "1" && !ab.includes(x.a + x.b);
    const from = { a: "0", b: "0", c: "0" };
    // From a0 b0: a1 b0 (one change, a) beats a0 b2 (one change, b) and a1 b1 (two)
    const m = model("M", values, only(["11", "02", "10"]));
    expect(params(choose({ model: m, variant: at(m, from) }, "c", "1").variant)).toEqual({ a: "1", b: "0", c: "1" });
    // Without a1 b0: one change (b) beats two
    const n = model("N", values, only(["11", "02"]));
    expect(params(choose({ model: n, variant: at(n, from) }, "c", "1").variant)).toEqual({ a: "0", b: "2", c: "1" });
  });

  it("stays near the old value, the one before first", () => {
    const m = model("M", { e: ["1", "2", "3", "4", "5"], f: ["false", "true"] }, (x) => x.f === "true" && x.e === "3");
    const r = choose({ model: m, variant: at(m, { e: "3", f: "false" }) }, "f", "true");
    expect(valueOf(r.variant, "e")).toBe("2");
  });

  it("takes the nearest value when no variant has the one chosen", () => {
    const m = model("M", { e: ["1", "2", "3"], f: ["false", "true"] }, (x) => x.e === "3");
    const r = choose({ model: m, variant: at(m, { e: "1", f: "true" }) }, "e", "3");
    expect(r.missing).toBe(true);
    expect(params(r.variant)).toEqual({ e: "2", f: "true" });
  });
});

describe("the model list", () => {
  const list: Model[] = [
    { id: "default", displayName: "Auto", variants: [{ params: [], displayName: "Auto", isDefault: true }] },
    {
      id: "grok-4.7",
      displayName: "Grok 4.7",
      parameters: [
        { id: "context", values: [{ value: "256k", displayName: "256K" }] },
        { id: "reasoning_effort", values: [{ value: "high", displayName: "High" }] },
        { id: "fast", displayName: "Fast", values: [{ value: "false" }, { value: "true", displayName: "Fast\u200b\u200b" }] },
      ],
      variants: [
        {
          params: [{ id: "context", value: "256k" }, { id: "reasoning_effort", value: "high" }, { id: "fast", value: "true" }],
          displayName: "Grok 4.7 High Fast",
          isDefault: true,
        },
      ],
    },
    { id: "gpt-6", displayName: "GPT-6 Sol", variants: [{ params: [], displayName: "GPT-6 Sol", isDefault: true }] },
    { id: "grok-4.6", displayName: "Grok 4.6", variants: [{ params: [], displayName: "Grok 4.6", isDefault: true }] },
    { id: "broken", displayName: "Broken", variants: [] },
  ];

  it("groups by the first word of the name, Auto apart, without models that have no variant", () => {
    const g = groups(list);
    expect(g.auto?.id).toBe("default");
    expect(g.groups.map((x) => [x.name, x.models.map((m) => m.id)])).toEqual([
      ["Grok", ["grok-4.7", "grok-4.6"]],
      ["GPT", ["gpt-6"]],
    ]);
  });

  it("names what the variant sets apart from the model: values, switches on, not the context", () => {
    expect(label(list[1], list[1].variants![0])).toEqual({ name: "Grok 4.7", extra: "High Fast" });
    const off = { params: [{ id: "context", value: "256k" }, { id: "reasoning_effort", value: "high" }, { id: "fast", value: "false" }], displayName: "" };
    expect(label(list[1], off).extra).toBe("High");
    expect(label(list[2], list[2].variants![0])).toEqual({ name: "GPT-6 Sol", extra: "" });
  });

  it("resolves a stored choice, by alias too, else Auto", () => {
    expect(resolve(list, { id: "grok-4.7", params: list[1].variants![0].params })?.model.id).toBe("grok-4.7");
    expect(resolve(list, { id: "gone" })?.model.id).toBe("default");
    expect(resolve(list, { id: "broken" })?.model.id).toBe("default");
    expect(resolve(list, null)?.model.id).toBe("default");
    expect(resolve([], null)).toBeNull();
  });
});
