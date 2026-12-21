// Markdown to HTML for Markdown.svelte, with markdown-it. Safe for foreign text
// (docstrings from any sequence source): raw HTML in the source is escaped, not
// passed through, and links with unsafe schemes (javascript:, vbscript:, data:
// except images) are not made links. Links open outside the page.
// The wiki's notes need more (links between notes, images, formulas): wiki-markdown.ts
// builds on `createMarkdown`.
import createMarkdownIt, { type MarkdownIt } from "markdown-it";

export function createMarkdown(): MarkdownIt {
  const md = createMarkdownIt({ html: false, linkify: true });
  const renderLink = md.renderer.rules.link_open ?? ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options));
  md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
    tokens[idx].attrSet("target", "_blank");
    tokens[idx].attrSet("rel", "noopener noreferrer");
    return renderLink(tokens, idx, options, env, self);
  };
  return md;
}

const md = createMarkdown();

/** The Markdown `source` as HTML. */
export const renderMarkdown = (source: string): string => md.render(source);
