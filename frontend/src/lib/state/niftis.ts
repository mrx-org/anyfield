// What the NIfTI viewer showed (state field `niftis`; url null: the phantom): newest
// first, each URL once, at most MAX_RECENT_NIFTIS (as the backend keeps them). A
// complex image is one entry: its magnitude (`url`) and its phase (`phase_url`).
import type { RecentNifti, State } from "../types";

export const MAX_RECENT_NIFTIS = 20;

/** An entry as callers give it: `phase_url` only for a complex image. */
export type NiftiEntry = Omit<RecentNifti, "phase_url"> & { phase_url?: string | null };

const entryOf = (e: NiftiEntry): RecentNifti => ({ url: e.url, title: e.title, phase_url: e.phase_url ?? null });

/** `niftis` with `entry` in front (an older entry of its URL goes). */
export function withRecent(niftis: readonly RecentNifti[], entry: NiftiEntry): RecentNifti[] {
  const e = entryOf(entry);
  return [e, ...niftis.filter((n) => n.url !== e.url)].slice(0, MAX_RECENT_NIFTIS);
}

/** The merge patch that puts `entry` in front; null if it is there already. */
export function recentPatch(state: State, entry: NiftiEntry): { niftis: RecentNifti[] } | null {
  const head = state.niftis[0];
  const e = entryOf(entry);
  if (head && head.url === e.url && head.title === e.title && (head.phase_url ?? null) === e.phase_url) return null;
  return { niftis: withRecent(state.niftis, e) };
}

const NIFTI_EXT = /\.nii(\.gz)?$/;

/** A NIfTI's name without its extension: the file name its title gives (a title like
 * x.nii.gz names the file), else the last part of its URL. `quoted`: the title is a
 * name of its own (e.g. given by the AI), not a file's. */
export function niftiLabel(n: { url: string; title?: string | null }): { text: string; quoted: boolean } {
  const title = n.title?.trim() ?? "";
  if (title && !NIFTI_EXT.test(title)) return { text: title, quoted: true };
  const file = title || n.url.split("/").pop() || n.url;
  return { text: file.replace(NIFTI_EXT, ""), quoted: false };
}
