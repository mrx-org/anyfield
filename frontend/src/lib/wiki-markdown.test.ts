import { describe, expect, it } from "vitest";
import { renderNote, renderNoteLine } from "./wiki-markdown";

const links = {
  "Spin echo": "Sequences/Spin echo.md",
  "Spoiled GRE#RF spoiling": "Sequences/Spoiled GRE.md",
  "aliasing.png": "Images/aliasing.png",
  "Sequences/Spin echo.md": "Sequences/Spin echo.md",
  "Images/a b.png": "Images/a b.png",
  Gone: null,
};
const line = (source: string) => renderNoteLine(source, links);

describe("links between notes", () => {
  it("leads a wikilink to its note and heading", () => {
    expect(line("[[Spin echo]]")).toBe('<a href="#" data-note="Sequences/Spin echo.md">Spin echo</a>');
    expect(line("[[Spoiled GRE#RF spoiling|spoiling]]")).toBe(
      '<a href="#" data-note="Sequences/Spoiled GRE.md" data-heading="RF spoiling">spoiling</a>',
    );
  });

  it("leads a link without a note to a heading of the same one", () => {
    expect(line("[[#Aliasing]]")).toBe('<a href="#" data-note="" data-heading="Aliasing">Aliasing</a>');
  });

  it("marks links to notes that do not exist", () => {
    expect(line("[[Gone]] [[Unknown|text]]")).toBe('<span class="wiki-missing">Gone</span> <span class="wiki-missing">text</span>');
  });

  it("takes Markdown links with a path, and leaves URLs alone", () => {
    expect(line("[SE](Sequences/Spin%20echo.md#Code)")).toBe('<a href="#" data-note="Sequences/Spin echo.md" data-heading="Code">SE</a>');
    expect(line("[docs](https://x.org)")).toContain('href="https://x.org" target="_blank"');
  });

  it("leaves code as it is", () => {
    expect(line("`[[Spin echo]] $x$`")).toBe("<code>[[Spin echo]] $x$</code>");
  });
});

describe("images", () => {
  it("names the file to load, with its width", () => {
    expect(line("![[aliasing.png|300]]")).toBe('<img data-file="Images/aliasing.png" alt="aliasing.png" width="300">');
    expect(line("![Two](Images/a%20b.png)")).toBe('<img data-file="Images/a b.png" alt="Two">');
  });
});

describe("formulas", () => {
  it("become MathML, inline and as a block", () => {
    expect(line("with $T_1$")).toMatch(/^with <math>.*<\/math>$/s);
    expect(renderNote("$$\nM = M_0\n$$\n\nafter", {})).toMatch(/<math[^>]*display="block".*<p>after<\/p>/s);
  });

  it("leaves prices alone", () => {
    expect(line("from $5 to $6")).toBe("from $5 to $6");
  });
});

it("is safe for foreign text", () => {
  const html = renderNote('<script>x</script> [[Spin echo|<b onclick="x">]] [[#"><img src=x>]]', links);
  expect(html).not.toMatch(/<(script|b|img)\b/);
});

it("gives headings a name to scroll to", () => {
  expect(renderNote("## The *RF* pulse: B1+", {})).toContain('data-heading="the rf pulse b1"');
});
