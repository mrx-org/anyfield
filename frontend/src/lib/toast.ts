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
