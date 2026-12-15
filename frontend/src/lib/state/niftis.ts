// What the NIfTI viewer showed (state field `niftis`; url null: the phantom): newest
// first, each URL once, at most MAX_RECENT_NIFTIS (as the backend keeps them).
import type { RecentNifti, State } from "../types";

export const MAX_RECENT_NIFTIS = 20;

/** `niftis` with `entry` in front (an older entry of its URL goes). */
export function withRecent(niftis: readonly RecentNifti[], entry: RecentNifti): RecentNifti[] {
  return [entry, ...niftis.filter((n) => n.url !== entry.url)].slice(0, MAX_RECENT_NIFTIS);
}

/** The merge patch that puts `entry` in front; null if it is there already. */
export function recentPatch(state: State, entry: RecentNifti): { niftis: RecentNifti[] } | null {
  const head = state.niftis[0];
  if (head && head.url === entry.url && head.title === entry.title) return null;
  return { niftis: withRecent(state.niftis, entry) };
}
