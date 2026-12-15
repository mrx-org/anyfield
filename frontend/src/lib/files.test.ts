import { describe, expect, it } from "vitest";
import { applyEdit, fileLine, folderRoot, formatSize, formatTime, sortFiles } from "./files";
import { useLocale } from "./i18n.svelte";
import type { FolderListing, UserFile } from "./types";

const f = (name: string, size: number | null, uploaded_at: string | null, type: string | null = null): UserFile => ({
  sha256: name,
  name,
  type,
  size,
  uploaded_at,
  url: "",
});

describe("files", () => {
  it("formats sizes in the UI's language", () => {
    useLocale("de");
    expect(formatSize(null)).toBe("–");
    expect(formatSize(999)).toBe("999 B");
    expect(formatSize(1500)).toBe("1,5 kB");
    expect(formatSize(250_000_000)).toBe("250,0 MB");
    useLocale("en");
    expect(formatSize(1500)).toBe("1.5 kB");
  });

  it("formats times in the UI's language", () => {
    useLocale("de");
    expect(formatTime("2026-11-23T14:05:00")).toBe("23.11.26, 14:05");
    useLocale("en");
    expect(formatTime("2026-11-23T14:05:00")).toMatch(/^11\/23\/26/);
  });

  it("hands over name and hash", () => {
    expect(fileLine("a.zip", "ab12")).toBe('"a.zip": ab12');
  });

  it("sorts by any column, missing values last", () => {
    const files = [f("b", 2, null), f("a", null, "2026-01-02"), f("c", 1, "2026-01-01")];
    expect(sortFiles(files, "name", true).map((x) => x.name)).toEqual(["a", "b", "c"]);
    expect(sortFiles(files, "size", true).map((x) => x.name)).toEqual(["c", "b", "a"]);
    expect(sortFiles(files, "size", false).map((x) => x.name)).toEqual(["b", "c", "a"]);
    expect(sortFiles(files, "uploaded_at", false).map((x) => x.name)).toEqual(["a", "c", "b"]);
  });

});

describe("folderRoot", () => {
  it("names the top folder of a path", () => {
    expect(folderRoot("tmp")).toBe("tmp");
    expect(folderRoot("my_files/phantoms/brain")).toBe("my_files");
    expect(folderRoot("projects/p1")).toBe("projects");
    expect(folderRoot("")).toBe("");
  });
});

describe("applyEdit", () => {
  const file = (sha: string, folder: string): UserFile => ({ ...f(sha, 1, null), folder, path: `${folder}/${sha}` });
  const listing: FolderListing = {
    folder: "my_files",
    folders: [{ path: "my_files/a", name: "a" }],
    files: [file("x", "my_files"), file("y", "my_files")],
  };

  it("shows a new folder, a rename and a delete at once", () => {
    expect(applyEdit(listing, { action: "make_folder", items: ["my_files/b"] }).folders.map((d) => d.path)).toEqual([
      "my_files/a",
      "my_files/b",
    ]);
    // Not in this folder: nothing to show
    expect(applyEdit(listing, { action: "make_folder", items: ["my_files/a/c"] })).toBe(listing);
    const renamed = applyEdit(listing, { action: "rename", items: ["my_files/a", "my_files/x"], name: "z" });
    expect(renamed.folders).toEqual([{ path: "my_files/z", name: "z" }]);
    expect(renamed.files.map((x) => x.name)).toEqual(["z", "y"]);
    expect(applyEdit(listing, { action: "delete", items: ["my_files/a", "my_files/y"] })).toEqual({
      ...listing,
      folders: [],
      files: [listing.files[0]],
    });
  });

  it("takes a moved file out of its folder, not out of a search", () => {
    const moved = { action: "move" as const, items: ["my_files/x"], to: "my_files/a" };
    expect(applyEdit(listing, moved).files.map((x) => x.name)).toEqual(["y"]);
    expect(applyEdit(listing, moved, true)).toBe(listing);
    expect(applyEdit(listing, { action: "copy", items: ["my_files/x"], to: "my_files/a" })).toBe(listing);
  });
});
