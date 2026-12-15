// One toaster per page: short notices bottom right (e.g. "Kopiert"). Shown by
// components/Toaster.svelte, which the website and the MCP App shell mount once.
// Every notice also goes into `notifications` (the workspace's bell lists them).
import { createToaster } from "@skeletonlabs/skeleton-svelte";
import { notifications, type NoticeKind } from "./notifications.svelte";

export const toaster = createToaster({ placement: "bottom-end", duration: 2000 });

// The store's own shortcuts call its inner `create`, not these: each notice is noted once
type Options = { title?: unknown; description?: unknown; type?: string };
for (const kind of ["create", "success", "error", "warning", "info"] as const) {
  const show = toaster[kind] as (o: Options) => string;
  (toaster[kind] as (o: Options) => string) = (o: Options) => {
    const type = kind === "create" ? (o.type ?? "info") : kind;
    if (o.title || o.description)
      notifications.add(type as NoticeKind, String(o.title ?? ""), o.description ? String(o.description) : undefined);
    return show(o);
  };
}

let progressIds = 0;

/** A notice that stays while something runs (e.g. an upload): `update` changes its
 * text, `done` turns it into a success or an error that goes like any other notice
 * (and only then lands in `notifications`). */
export function progressToast(title: string, description?: string) {
  const id = `progress-${++progressIds}`;
  // The store's own `loading` (not wrapped above): the bell lists only the outcome
  toaster.loading({ id, title, description });
  return {
    update: (description: string) => void toaster.update(id, { description }),
    done: (type: "success" | "error", title: string, description?: string) => {
      notifications.add(type, title, description);
      toaster.update(id, { type, title, description, duration: type === "error" ? 6000 : 2000 });
    },
  };
}
