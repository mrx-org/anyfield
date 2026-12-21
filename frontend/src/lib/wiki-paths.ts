// Paths of the wiki's files. A module of its own without imports: the client, which is
// in every MCP App, needs it, and must not bring Temml (wiki-markdown.ts).

/** A link's target taken apart: the note (empty: this one) and the innermost heading. */
export function splitTarget(target: string): { note: string; heading: string | null } {
  const [note, ...headings] = target.split("#");
  return { note: note.trim(), heading: headings.at(-1)?.trim() || null };
}

const IMAGE = /\.(png|jpe?g|gif|svg|webp|avif|bmp)$/i;
export const isImage = (path: string): boolean => IMAGE.test(path);

/** The note to begin with. */
export const START_NOTE = "AGENTS.md";

/** A place in the wiki: a file, maybe at a heading. */
export interface WikiPlace {
  path: string;
  heading: string | null;
}

/** "Sequences/TSE.md#Code" (the option `path`) as a place. */
export function wikiPlace(target: string): WikiPlace {
  const { note, heading } = splitTarget(target);
  return { path: note, heading };
}

export const isNote = (path: string): boolean => /\.md$/i.test(path);
/** A file's name as people read it: a note's without `.md`. */
export const fileTitle = (path: string): string => path.slice(path.lastIndexOf("/") + 1).replace(/\.md$/i, "");
export const folderOf = (path: string): string => path.slice(0, Math.max(path.lastIndexOf("/"), 0));
/** The top-level folder; "" for a file at the top. */
export const topFolder = (path: string): string => (path.includes("/") ? path.slice(0, path.indexOf("/")) : "");

/** The folders a path is in, outermost first: "a/b/c.md" -> ["a", "a/b"]. */
export function parentFolders(path: string): string[] {
  const parts = path.split("/").slice(0, -1);
  return parts.map((_, i) => parts.slice(0, i + 1).join("/"));
}
