import { m } from "../paraglide/messages.js";
import { compareText, formatDateTime, formatNumber } from "./i18n.svelte";
import type { AnyfieldClient } from "./client/anyfield";
import { toaster } from "./toast";
import type { FileAction, FolderListing, UserFile } from "./types";

/** What clicking a file's name hands over: its name and its hash, for the chat. */
export const fileLine = (name: string, sha256: string) => `"${name}": ${sha256}`;

/** Hands a file over: in a chat `"name": <sha256>` goes there, elsewhere that line is
 * copied; a notice says it worked, or why not. */
export async function handFile(client: AnyfieldClient, name: string, sha256: string): Promise<void> {
  const line = fileLine(name, sha256);
  const chat = !!client.transport.sendToChat;
  try {
    if (client.transport.sendToChat) await client.transport.sendToChat(line);
    else await navigator.clipboard.writeText(line);
    toaster.success({ title: chat ? m.files_sent_to_chat() : m.common_copied(), description: line });
  } catch (e) {
    toaster.error({ title: chat ? m.files_not_sent() : m.common_not_copied(), description: e instanceof Error ? e.message : String(e) });
  }
}

/** Copies a file's hash; a notice says it worked, or why not. */
export async function copyHash(sha256: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(sha256);
    toaster.success({ title: m.common_copied(), description: sha256 });
  } catch (e) {
    toaster.error({ title: m.common_not_copied(), description: e instanceof Error ? e.message : String(e) });
  }
}

/** Bytes as B, kB, MB, GB (powers of 1000, one decimal from kB on), in the UI's language. */
export function formatSize(bytes: number | null): string {
  if (bytes == null) return "–";
  if (bytes < 1000) return `${bytes} B`;
  const units = ["kB", "MB", "GB", "TB"];
  let v = bytes / 1000;
  let i = 0;
  while (v >= 1000 && i < units.length - 1) {
    v /= 1000;
    i++;
  }
  return `${formatNumber(v, 1)} ${units[i]}`;
}

/** An ISO time as local date and time in the UI's language, e.g. "23.11.26, 14:05". */
export function formatTime(iso: string | null): string {
  if (!iso) return "–";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "–"
    : formatDateTime(d);
}

export type SortKey = "name" | "type" | "size" | "uploaded_at";

/** The files sorted by `key` (missing values last), ascending or descending. */
export function sortFiles(files: UserFile[], key: SortKey, ascending: boolean): UserFile[] {
  const dir = ascending ? 1 : -1;
  return [...files].sort((a, b) => {
    const x = a[key];
    const y = b[key];
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;
    const c = typeof x === "number" && typeof y === "number" ? x - y : compareText(String(x), String(y));
    return c * dir;
  });
}

/** What the list shows: all files, only the bifti phantoms or only the sequence files
 * (.seq, .py, .ipynb; the server filters). */
export type FileMode = "all" | "bifti" | "sequence";
export const FILE_MODES: { key: FileMode; label: () => string }[] = [
  { key: "all", label: m.files_mode_all },
  { key: "bifti", label: m.files_mode_bifti },
  { key: "sequence", label: m.files_mode_sequence },
];

/** The top folder a path is in: `tmp`, `my_files` or `projects` (`""`: the top itself). */
export const folderRoot = (path: string): string => path.split("/")[0] ?? "";

/** Whether the NIfTI viewer opens the file (.nii, .nii.gz). */
export const isNifti = (f: Pick<UserFile, "name">): boolean => /\.nii(\.gz)?$/i.test(f.name);

/** The sections of the user's files, each a top folder. */
export const SECTIONS = ["tmp", "projects", "my_files"] as const;
export type Section = (typeof SECTIONS)[number];

/** What `edit_user_files` is asked to do. */
export interface FileEdit {
  action: FileAction;
  items: string[];
  to?: string;
  name?: string;
}

const parentOf = (path: string) => path.slice(0, Math.max(0, path.lastIndexOf("/")));

/** A listing as it will be after `edit`, shown until the server's comes (a guess: what
 * it cannot know, e.g. a copy's new entry, comes with the server's). `search`: a
 * search's listing (files of many folders), where a moved file stays. */
export function applyEdit(listing: FolderListing, edit: FileEdit, search = false): FolderListing {
  const hit = new Set(edit.items);
  const { folders, files } = listing;
  switch (edit.action) {
    case "delete":
      return { ...listing, folders: folders.filter((d) => !hit.has(d.path)), files: files.filter((f) => !f.path || !hit.has(f.path)) };
    case "move":
      if (search || edit.to === listing.folder) return listing;
      return { ...listing, folders: folders.filter((d) => !hit.has(d.path)), files: files.filter((f) => !f.path || !hit.has(f.path)) };
    case "rename": {
      const name = edit.name;
      if (!name) return listing;
      return {
        ...listing,
        folders: folders.map((d) => (hit.has(d.path) ? { path: `${parentOf(d.path)}/${name}`, name } : d)),
        files: files.map((f) => (f.path && hit.has(f.path) ? { ...f, name } : f)),
      };
    }
    case "make_folder": {
      const added = edit.items
        .filter((p) => parentOf(p) === listing.folder && !folders.some((d) => d.path === p))
        .map((path) => ({ path, name: path.slice(path.lastIndexOf("/") + 1) }));
      return added.length && !search ? { ...listing, folders: [...folders, ...added] } : listing;
    }
    default:
      return listing;
  }
}
