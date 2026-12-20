import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";
import map from "../../icons.json";
import { icons } from "./icons";

// Icons come from icons.json by purpose (`icons.<purpose>`), never straight from Lucide.
const src = join(import.meta.dirname, "..");
const files = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? (e.name === "paraglide" ? [] : files(join(dir, e.name))) : /\.(svelte|ts)$/.test(e.name) ? [join(dir, e.name)] : [],
  );
const code = files(src)
  .filter((f) => !f.endsWith(".test.ts") && relative(src, f) !== join("lib", "icons.ts"))
  .map((f) => [relative(src, f), readFileSync(f, "utf8")] as const);

describe("icons", () => {
  it("has a component for every purpose in icons.json", () => {
    expect(Object.keys(icons)).toEqual(Object.keys(map));
  });

  it("uses every purpose", () => {
    const all = code.map(([, text]) => text).join("\n");
    const unused = Object.keys(map).filter((k) => !new RegExp(`\\bicons\\.${k}\\b`).test(all));
    expect(unused).toEqual([]);
  });

  it("imports Lucide only in the generated icons.ts", () => {
    expect(code.filter(([, text]) => text.includes("@lucide/svelte")).map(([f]) => f)).toEqual([]);
  });
});
