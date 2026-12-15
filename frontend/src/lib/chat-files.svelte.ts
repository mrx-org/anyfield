// What the model learns about the user's files in a chat: the files uploaded on this
// page and the one the user marked (a click on a file in the file list or the
// upload). Through the model context, never as a message: posting one makes the host
// warn each time, and the user can still paste a hash (context menu) by hand. One per
// page, so the file list and the upload of a file manager say it together (each
// model context replaces the last).
import { fileLine } from "./files";
import type { Selection } from "./state/selection";

export interface ChatFile {
  name: string;
  sha256: string;
}

class ChatFiles {
  /** The sha256 of the file marked; null: none. */
  marked = $state<string | null>(null);
  private markedName = "";
  private uploads: ChatFile[] = [];

  /** Whether a click marks a file: in a chat without a session (with one, the
   * session's state is what the model reads). */
  marks(sel: Selection): boolean {
    return !sel.sessionKey && !!sel.client.transport.setChatContext;
  }

  /** Marks the file; again: unmarks it. */
  toggle(sel: Selection, f: ChatFile) {
    this.marked = this.marked === f.sha256 ? null : f.sha256;
    this.markedName = f.name;
    this.tell(sel);
  }

  /** A file uploaded on this page. */
  uploaded(sel: Selection, f: ChatFile) {
    this.uploads.push(f);
    this.tell(sel);
  }

  /** The model context: what was uploaded, what is marked. */
  text(): string {
    const parts: string[] = [];
    if (this.uploads.length)
      parts.push(`Files the user uploaded (name: sha256):\n${this.uploads.map((f) => fileLine(f.name, f.sha256)).join("\n")}`);
    parts.push(
      this.marked
        ? `The user selected this file (name: sha256):\n${fileLine(this.markedName, this.marked)}`
        : "The user selected no file.",
    );
    return parts.join("\n\n");
  }

  private tell(sel: Selection) {
    sel.client.transport.setChatContext?.(this.text()).catch(() => {});
  }
}

export const chatFiles = new ChatFiles();
