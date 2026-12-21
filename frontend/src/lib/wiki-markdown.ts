// Markdown of the wiki's notes, on top of markdown.ts (as safe as that for foreign text):
// - links between notes, `[[Note]]`, `[[Note#Heading|text]]` and `[text](Note.md)`,
//   become `<a data-note data-heading>`: Markdown.svelte hands a click on one to `onnote`,
// - images of the wiki, `![[image.png|300]]` and `![alt](image.png)`, become
//   `<img data-file>` without a source: Markdown.svelte loads them (`loadImage`),
// - formulas, `$…$` and `$$…$$`, become MathML (Temml; no fonts to load),
// - headings carry `data-heading` (`headingKey`), to scroll to.
// Where a link leads is the gateway's to say: `links` is the note's `link_map`.
// A module of its own, so that only the wiki brings Temml along.
import type { Env, MarkdownIt } from "markdown-it";
import temml from "temml";
import { createMarkdown } from "./markdown";
import { isImage, splitTarget } from "./wiki-paths";

/** Each link as written in the note -> the path it leads to (null: no such note). */
export type LinkMap = Record<string, string | null>;

/** The links of the note being rendered. */
const linksOf = (env: Env | undefined): LinkMap => (env?.links as LinkMap | undefined) ?? {};

/** A heading as links are compared by: without case, punctuation and formatting. */
export const headingKey = (heading: string): string =>
  heading
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();

/** The path a link's target leads to: "" for this note, null if there is none. */
function resolve(target: string, links: LinkMap): string | null {
  const { note } = splitTarget(target);
  return note ? (links[target] ?? links[note] ?? null) : "";
}

const math = (tex: string, displayMode: boolean) => temml.renderToString(tex, { displayMode, throwOnError: false });

const md = createMarkdown();
const esc = (s: string) => md.utils.escapeHtml(s);

const noteLink = (path: string, heading: string | null) =>
  `<a href="#" data-note="${esc(path)}"${heading ? ` data-heading="${esc(heading)}"` : ""}>`;
const wikiImage = (path: string, alt: string, width?: string) =>
  `<img data-file="${esc(path)}" alt="${esc(alt)}"${width ? ` width="${width}"` : ""}>`;

/** `[[target|text]]` and `![[target|text]]` */
function wikilinks(md: MarkdownIt) {
  md.inline.ruler.before("link", "wikilink", (state, silent) => {
    const embed = state.src[state.pos] === "!";
    const start = state.pos + (embed ? 1 : 0);
    if (!state.src.startsWith("[[", start)) return false;
    const end = state.src.indexOf("]]", start + 2);
    const inner = end < 0 ? "" : state.src.slice(start + 2, end);
    if (!inner.trim() || /[\n[\]]/.test(inner)) return false;
    if (!silent) {
      const token = state.push("wikilink", "", 0);
      const bar = inner.indexOf("|");
      token.content = (bar < 0 ? inner : inner.slice(0, bar)).trim();
      token.meta = { embed, text: bar < 0 ? null : inner.slice(bar + 1).trim() };
    }
    state.pos = end + 2;
    return true;
  });
  md.renderer.rules.wikilink = (tokens, idx, _options, env) => {
    const target = tokens[idx].content;
    const { embed, text } = tokens[idx].meta as { embed: boolean; text: string | null };
    const path = resolve(target, linksOf(env));
    const { note, heading } = splitTarget(target);
    if (embed && path && isImage(path)) {
      const width = text?.match(/^(\d+)(x\d+)?$/)?.[1];
      return wikiImage(path, width || !text ? note : text, width);
    }
    const label = esc(text || (note ? target.replace(/#/g, " › ") : (heading ?? target)));
    return path === null ? `<span class="wiki-missing">${label}</span>` : `${noteLink(path, heading)}${label}</a>`;
  };
}

/** `[text](path)` and `![alt](path)` with a path instead of a URL */
function noteLinks(md: MarkdownIt) {
  const decode = (href: string) => {
    try {
      return decodeURIComponent(href);
    } catch {
      return href;
    }
  };
  const local = (href: string) => !/^([a-z][a-z\d+.-]*:|\/\/)/i.test(href);
  const target = (href: string, links: LinkMap) => resolve(href in links ? href : decode(href), links);

  const linkOpen = md.renderer.rules.link_open!;
  md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
    const href = String(tokens[idx].attrGet("href") ?? "");
    if (!local(href)) return linkOpen(tokens, idx, options, env, self);
    const path = target(href, linksOf(env));
    // No href: not a link, but its closing tag fits
    return path === null ? '<a class="wiki-missing">' : noteLink(path, splitTarget(decode(href)).heading);
  };
  const image = md.renderer.rules.image!;
  md.renderer.rules.image = (tokens, idx, options, env, self) => {
    const src = String(tokens[idx].attrGet("src") ?? "");
    const path = local(src) ? target(src, linksOf(env)) : null;
    return path ? wikiImage(path, tokens[idx].content) : image(tokens, idx, options, env, self);
  };
}

function formulas(md: MarkdownIt) {
  // $$ … $$ as a block, on one line or several
  md.block.ruler.before(
    "fence",
    "math_block",
    (state, startLine, endLine, silent) => {
      const line = (n: number) => state.src.slice(state.bMarks[n] + state.tShift[n], state.eMarks[n]).trim();
      if (state.sCount[startLine] - state.blkIndent >= 4 || !line(startLine).startsWith("$$")) return false;
      const lines = [line(startLine).slice(2)];
      let n = startLine;
      while (!lines.at(-1)!.endsWith("$$")) {
        // Not closed, or the block around it (a list item, a quote) ends before
        if (++n >= endLine || state.sCount[n] < state.blkIndent) return false;
        lines.push(line(n));
      }
      const tex = lines.join("\n").slice(0, -2);
      // Text after a formula that closed before the line's end: a paragraph with $$ in it
      if (!tex.trim() || tex.includes("$$")) return false;
      if (silent) return true;
      const token = state.push("math_block", "math", 0);
      token.block = true;
      token.content = tex.trim();
      token.map = [startLine, n + 1];
      state.line = n + 1;
      return true;
    },
    { alt: ["paragraph", "blockquote", "list"] },
  );
  // $ … $: as in Pandoc no space inside the dollars and no digit after them ("$5 and $6")
  md.inline.ruler.after("escape", "math_inline", (state, silent) => {
    const m = /^(\$\$?)(?!\s)((?:\\[^]|[^$\\])+?)(?<!\s)\1(?![\d$])/.exec(state.src.slice(state.pos, state.posMax));
    if (!m) return false;
    if (!silent) {
      const token = state.push("math_inline", "math", 0);
      token.content = m[2];
      token.meta = { display: m[1].length === 2 };
    }
    state.pos += m[0].length;
    return true;
  });
  md.renderer.rules.math_block = (tokens, idx) => `<div class="overflow-x-auto">${math(tokens[idx].content, true)}</div>\n`;
  md.renderer.rules.math_inline = (tokens, idx) => math(tokens[idx].content, (tokens[idx].meta as { display: boolean }).display);
}

md.use(wikilinks).use(noteLinks).use(formulas);
md.renderer.rules.heading_open = (tokens, idx, options, _env, self) => {
  tokens[idx].attrSet("data-heading", headingKey(tokens[idx + 1].content));
  return self.renderToken(tokens, idx, options);
};
// Wide tables scroll by themselves, not the note
md.renderer.rules.table_open = () => '<div class="overflow-x-auto"><table>\n';
md.renderer.rules.table_close = () => "</table></div>\n";

/** A note as HTML. */
export const renderNote = (source: string, links: LinkMap): string => md.render(source, { links });
/** One line of a note (a value of its YAML header) as HTML, without a paragraph around it. */
export const renderNoteLine = (source: string, links: LinkMap): string => md.renderInline(source, { links });
