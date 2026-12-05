import { describe, expect, it } from "vitest";
import { renderMarkdown } from "./markdown";

describe("renderMarkdown", () => {
  it("renders a docstring as the gateway sends it", () => {
    const html = renderMarkdown(
      "Create a GRE.\n\n#### Parameters\n\n- **fov** (*tuple of float, optional*): Field of view as `(x, y)`.\n  Second line.",
    );
    expect(html).toContain("<p>Create a GRE.</p>");
    expect(html).toContain("<h4>Parameters</h4>");
    expect(html).toContain("<li><strong>fov</strong> (<em>tuple of float, optional</em>): Field of view as <code>(x, y)</code>.\nSecond line.</li>");
  });

  it("escapes raw HTML and drops unsafe links", () => {
    const html = renderMarkdown('<img src=x onerror="alert(1)"> [click](javascript:alert(1))');
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
    expect(html).not.toContain('href="javascript:');
  });

  it("opens links in a new tab", () => {
    expect(renderMarkdown("[docs](https://x.org) and https://y.org")).toBe(
      '<p><a href="https://x.org" target="_blank" rel="noopener noreferrer">docs</a> and ' +
        '<a href="https://y.org" target="_blank" rel="noopener noreferrer">https://y.org</a></p>\n',
    );
  });
});
