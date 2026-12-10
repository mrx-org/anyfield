// The page's notices so far (every toast, lib/toast.ts), newest first, and how many
// came since they were last looked at (the workspace's bell).

export type NoticeKind = "success" | "error" | "warning" | "info" | "loading";

export interface Notice {
  id: number;
  kind: NoticeKind;
  title: string;
  description?: string;
  /** When (ms since the epoch). */
  time: number;
}

/** At most this many are kept. */
export const MAX_NOTICES = 50;

class Notifications {
  list = $state<Notice[]>([]);
  unread = $state(0);
  #next = 1;

  add(kind: NoticeKind, title: string, description?: string, time = Date.now()) {
    this.list = [{ id: this.#next++, kind, title, description, time }, ...this.list].slice(0, MAX_NOTICES);
    this.unread = Math.min(this.unread + 1, MAX_NOTICES);
  }

  /** They were looked at. */
  read() {
    this.unread = 0;
  }

  clear() {
    this.list = [];
    this.unread = 0;
  }
}

export const notifications = new Notifications();
