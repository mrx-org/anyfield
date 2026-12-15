import { describe, expect, it, vi } from "vitest";
import type { AnyfieldClient } from "./client/anyfield";
import { chatFiles } from "./chat-files.svelte";
import type { Selection } from "./state/selection";

const sel = (setChatContext?: (t: string) => Promise<void>, sessionKey: string | null = null) =>
  ({ sessionKey, client: { transport: { setChatContext } } as unknown as AnyfieldClient }) as unknown as Selection;

describe("chatFiles", () => {
  it("tells the model the uploads and the file marked together, never as a message", () => {
    const told = vi.fn(async (_text: string) => {});
    const s = sel(told);
    expect(chatFiles.marks(s)).toBe(true);
    expect(chatFiles.marks(sel(told, "key"))).toBe(false);
    expect(chatFiles.marks(sel(undefined))).toBe(false);

    chatFiles.uploaded(s, { name: "a.zip", sha256: "1" });
    chatFiles.toggle(s, { name: "b.nii", sha256: "2" });
    expect(told).toHaveBeenLastCalledWith(
      'Files the user uploaded (name: sha256):\n"a.zip": 1\n\nThe user selected this file (name: sha256):\n"b.nii": 2',
    );
    // A new upload keeps the mark; marking it again unmarks it
    chatFiles.uploaded(s, { name: "c.seq", sha256: "3" });
    expect(told.mock.lastCall?.[0]).toContain('"b.nii": 2');
    chatFiles.toggle(s, { name: "b.nii", sha256: "2" });
    expect(chatFiles.marked).toBeNull();
    expect(told.mock.lastCall?.[0]).toContain("The user selected no file.");
  });
});
