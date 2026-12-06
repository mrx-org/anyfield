import { describe, expect, it } from "vitest";
import { renderMarkdown } from "../markdown";
import info from "./info.md?raw";
import licenses from "./licenses.md?raw";

describe("info dialog text", () => {
  it("keeps the logos and the contact address", () => {
    const html = renderMarkdown(info);
    expect(html.match(/<img /g)).toHaveLength(4);
    expect(html).toContain('href="mailto:legal@anyfield.net"');
  });

  it("lists frontend and backend licences", () => {
    expect(licenses).toContain("### Frontend");
    expect(licenses).toContain("### Backend");
    expect(licenses).toContain("[svelte](https://www.npmjs.com/package/svelte)");
    expect(licenses).toContain("[fastmcp](https://pypi.org/project/fastmcp/)");
  });
});
