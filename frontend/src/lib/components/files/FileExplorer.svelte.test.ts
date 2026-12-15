// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte";
import { tick } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import { m } from "../../../paraglide/messages.js";
import type { AnyfieldClient } from "../../client/anyfield";
import { dialogs } from "../../dialog.svelte";
import { toaster } from "../../toast";
import { LocalSelection } from "../../state/local.svelte";
import { DEFAULT_STATE } from "../../state/patch";
import { DAY, Resource } from "../../state/resource.svelte";
import type { FolderListing } from "../../types";
import FileExplorer from "./FileExplorer.svelte";

afterEach(cleanup);

/** The server's folders (each answer a copy), and the calls of edit_user_files, each
 * answered when the test says so. */
function server(start: Record<string, FolderListing>) {
  const folders = structuredClone(start);
  const resources = new Map<string, Resource<FolderListing>>();
  const edits: { args: unknown[]; finish: () => void }[] = [];
  const userFiles = vi.fn((folder: string, _mode: string, search?: { query: string }) => {
    const key = `${folder}|${search?.query ?? ""}`;
    let r = resources.get(key);
    if (!r) {
      r = new Resource<FolderListing>(
        async () => ({ value: structuredClone(folders[folder] ?? { folder, folders: [], files: [] }) }),
        null,
        key,
        { maxAge: DAY, persist: false },
      );
      resources.set(key, r);
    }
    return r.ensure();
  });
  const editUserFiles = vi.fn(
    (...args: unknown[]) =>
      new Promise((resolve) => {
        edits.push({ args, finish: () => resolve({}) });
      }),
  );
  const uploadFile = vi.fn(async (_file: File, onprogress?: (p: number) => void) => {
    onprogress?.(0.5);
    return "c".repeat(64);
  });
  const client = { transport: {}, userFiles, editUserFiles, uploadFile } as unknown as AnyfieldClient;
  return { client, folders, edits, userFiles, editUserFiles, uploadFile };
}

async function until(assert: () => void) {
  let last: unknown;
  for (let i = 0; i < 30; i++) {
    try {
      assert();
      return;
    } catch (e) {
      last = e;
      await new Promise((r) => setTimeout(r, 0));
      await tick();
    }
  }
  throw last;
}

const refresh = () => screen.getByRole("button", { name: new RegExp(`^(${m.cache_refresh()}|${m.cache_updating()})$`) });

describe("FileExplorer", () => {
  it("opens a section from the segmented control, the search in the row below", async () => {
    const s = server({});
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)) });
    await until(() => expect(s.userFiles).toHaveBeenCalledWith("tmp", "all"));
    const crumbs = () => screen.queryByRole("navigation", { name: m.files_folders() });
    expect(crumbs()?.textContent).toContain("tmp");

    await fireEvent.click(screen.getByRole("radio", { name: "my_files" }));
    await until(() => expect(s.userFiles).toHaveBeenCalledWith("my_files", "all"));
    expect(crumbs()?.textContent).toContain("my_files");

    // The filter only beside the search field
    expect(screen.queryByRole("combobox", { name: m.files_mode() })).toBeNull();
    await fireEvent.click(screen.getByRole("radio", { name: m.files_search() }));
    await until(() => expect(screen.getByRole("searchbox", { name: m.files_search() })).toBeTruthy());
    expect(screen.getByRole("combobox", { name: m.files_mode() })).toBeTruthy();
    expect(crumbs()).toBeNull();
  });

  it("has no filter to choose when its mode is fixed, and filters the folders too", async () => {
    const s = server({});
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)), mode: "bifti", select: true });
    await until(() => expect(s.userFiles).toHaveBeenCalledWith("tmp", "bifti"));
    await fireEvent.click(screen.getByRole("radio", { name: m.files_search() }));
    await until(() => expect(screen.getByRole("searchbox", { name: m.files_search() })).toBeTruthy());
    expect(screen.queryByRole("combobox", { name: m.files_mode() })).toBeNull();
  });

  it("shows a new folder at once and turns the update button until the list is in", async () => {
    const s = server({ my_files: { folder: "my_files", folders: [], files: [] } });
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)), folder: "my_files" });
    await until(() => expect(screen.getByRole("button", { name: m.files_new_folder() })).toBeTruthy());

    await fireEvent.click(screen.getByRole("button", { name: m.files_new_folder() }));
    const field = () => screen.getByRole("textbox", { name: m.files_new_folder_name() }) as HTMLInputElement;
    await until(() => expect(document.activeElement).toBe(field()));
    await fireEvent.input(field(), { target: { value: "scans" } });
    await fireEvent.keyDown(field(), { key: "Enter" });
    // In the new folder at once, the button turns while the gateway makes it
    await until(() => expect(s.userFiles).toHaveBeenCalledWith("my_files/scans", "all"));
    expect(screen.getByRole("navigation").textContent).toContain("scans");
    expect(screen.queryByRole("textbox", { name: m.files_new_folder_name() })).toBeNull();
    expect(refresh().getAttribute("aria-busy")).toBe("true");
    expect(s.editUserFiles).toHaveBeenCalledWith("make_folder", ["my_files/scans"], undefined, undefined);

    // The server has it: the list loads again, the button stops
    s.folders.my_files.folders.push({ path: "my_files/scans", name: "scans" });
    s.edits[0].finish();
    await until(() => expect(refresh().getAttribute("aria-busy")).toBe("false"));
  });

  it("cancels a new folder with Escape or the X: the crumbs as before", async () => {
    const s = server({ my_files: { folder: "my_files", folders: [], files: [] } });
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)), folder: "my_files" });
    const field = () => screen.queryByRole("textbox", { name: m.files_new_folder_name() });
    for (const cancel of [
      () => fireEvent.keyDown(field()!, { key: "Escape" }),
      () => fireEvent.click(screen.getByRole("button", { name: m.common_cancel() })),
    ]) {
      await until(() => expect(screen.getByRole("button", { name: m.files_new_folder() })).toBeTruthy());
      await fireEvent.click(screen.getByRole("button", { name: m.files_new_folder() }));
      await fireEvent.input(field()!, { target: { value: "x" } });
      await cancel();
      await until(() => expect(field()).toBeNull());
    }
    expect(s.editUserFiles).not.toHaveBeenCalled();
    expect(screen.getByRole("navigation").textContent?.trim()).toBe("my_files");
  });

  it("offers a row's actions in its context menu, as far as its folder allows", async () => {
    const sha = "b".repeat(64);
    const file = (folder: string) => ({ sha256: sha, name: "brain.zip", type: "bifti", size: 1, uploaded_at: null, url: "u", folder, path: `${folder}/${sha}` });
    const s = server({
      tmp: { folder: "tmp", folders: [], files: [file("tmp")] },
      my_files: { folder: "my_files", folders: [{ path: "my_files/a", name: "a" }], files: [file("my_files")] },
    });
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)) });
    await until(() => expect(screen.getByRole("button", { name: "brain.zip" })).toBeTruthy());
    // No action buttons in the table itself
    expect(screen.queryByRole("button", { name: m.files_delete() })).toBeNull();

    const menu = async (name: string) => {
      await fireEvent.contextMenu(screen.getByRole("button", { name }));
      await until(() => expect(screen.getAllByRole("menuitem").length).toBeGreaterThan(0));
      return screen.getAllByRole("menuitem").map((e) => e.textContent?.trim());
    };
    expect(await menu("brain.zip")).toEqual([m.files_copy_hash(), m.files_keep(), m.files_download(), m.files_delete()]);

    await fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    await fireEvent.click(screen.getByRole("radio", { name: "my_files" }));
    await until(() => expect(screen.getByRole("button", { name: "a" })).toBeTruthy());
    expect(await menu("brain.zip")).toEqual([
      m.files_copy_hash(),
      m.files_rename(),
      m.files_move(),
      m.files_download(),
      m.files_delete(),
    ]);
  });

  it("deletes without asking: from my_files into tmp, from tmp for good", async () => {
    const sha = "c".repeat(64);
    const file = (folder: string) => ({ sha256: sha, name: "t1.nii", type: null, size: 1, uploaded_at: null, url: "u", folder, path: `${folder}/${sha}` });
    const s = server({
      my_files: { folder: "my_files", folders: [], files: [file("my_files")] },
      tmp: { folder: "tmp", folders: [], files: [file("tmp")] },
    });
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)), folder: "my_files" });
    const del = async () => {
      await until(() => expect(screen.getByRole("button", { name: "t1.nii" })).toBeTruthy());
      await fireEvent.contextMenu(screen.getByRole("button", { name: "t1.nii" }));
      await until(() => expect(screen.getByRole("menuitem", { name: m.files_delete() })).toBeTruthy());
      await fireEvent.click(screen.getByRole("menuitem", { name: m.files_delete() }));
    };
    await del();
    expect(dialogs.current).toBeNull();
    await until(() => expect(s.editUserFiles).toHaveBeenCalledWith("move", [`my_files/${sha}`], "tmp", undefined));
    // Gone from the list at once
    await until(() => expect(screen.queryByRole("button", { name: "t1.nii" })).toBeNull());
    s.edits[0].finish();

    await fireEvent.click(screen.getByRole("radio", { name: "tmp" }));
    await del();
    await until(() => expect(s.editUserFiles).toHaveBeenLastCalledWith("delete", [`tmp/${sha}`], undefined, undefined));
    expect(dialogs.current).toBeNull();
  });

  it("opens what a row is: a folder, a NIfTI in the viewer, else says it cannot", async () => {
    const file = (name: string, sha: string) => ({ sha256: sha, name, type: null, size: 1, uploaded_at: null, url: `https://gw/files/${sha}`, folder: "my_files", path: `my_files/${sha}` });
    const s = server({
      my_files: {
        folder: "my_files",
        folders: [{ path: "my_files/a", name: "a" }],
        files: [file("reco.nii.gz", "d".repeat(64)), file("notes.txt", "e".repeat(64))],
      },
    });
    const openTool = vi.fn(async () => {});
    (s.client as unknown as { openTool: typeof openTool }).openTool = openTool;
    const info = vi.spyOn(toaster, "info");
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)), folder: "my_files" });
    await until(() => expect(screen.getByRole("button", { name: "reco.nii.gz" })).toBeTruthy());

    // A click anywhere in the row, not only on the name
    const row = (name: string) => screen.getByRole("button", { name }).closest("tr")!;
    await fireEvent.click(row("reco.nii.gz").cells[1]);
    expect(openTool).toHaveBeenCalledWith("nifti_viewer", { url: `https://gw/files/${"d".repeat(64)}`, title: "reco.nii.gz" });

    await fireEvent.click(row("notes.txt"));
    expect(info).toHaveBeenCalledWith(expect.objectContaining({ title: m.files_open_unsupported() }));
    expect(openTool).toHaveBeenCalledTimes(1);

    await fireEvent.click(row("a"));
    await until(() => expect(s.userFiles).toHaveBeenCalledWith("my_files/a", "all"));
    info.mockRestore();
  });

  it("in a chat without a session marks a file for the model, without a message", async () => {
    const sha = "f".repeat(64);
    const f = { sha256: sha, name: "reco.nii.gz", type: null, size: 1, uploaded_at: null, url: "u", folder: "tmp", path: `tmp/${sha}` };
    const s = server({ tmp: { folder: "tmp", folders: [], files: [f] } });
    const setChatContext = vi.fn(async () => {});
    const sendToChat = vi.fn(async () => {});
    const openTool = vi.fn(async () => {});
    Object.assign(s.client, { transport: { setChatContext, sendToChat }, openTool });
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)) });
    await until(() => expect(screen.getByRole("button", { name: "reco.nii.gz" })).toBeTruthy());

    await fireEvent.click(screen.getByRole("button", { name: "reco.nii.gz" }));
    expect(setChatContext).toHaveBeenLastCalledWith(expect.stringContaining(`"reco.nii.gz": ${sha}`));
    expect(screen.getByRole("button", { name: "reco.nii.gz" }).getAttribute("aria-pressed")).toBe("true");
    expect(sendToChat).not.toHaveBeenCalled();
    expect(openTool).not.toHaveBeenCalled();
    // Again: unmarked
    await fireEvent.click(screen.getByRole("button", { name: "reco.nii.gz" }));
    expect(setChatContext).toHaveBeenLastCalledWith(expect.not.stringContaining(sha));
    expect(screen.getByRole("button", { name: "reco.nii.gz" }).getAttribute("aria-pressed")).toBe("false");
  });

  it("shows in the search where each hit was found", async () => {
    const hit = (folder: string, sha: string) => ({ sha256: sha, name: `${folder}.zip`, type: null, size: 1, uploaded_at: null, url: "u", folder, path: `${folder}/${sha}` });
    const s = server({});
    s.userFiles.mockImplementation((folder: string, _mode: string, search?: { query: string }) => {
      const files = search ? [hit("tmp", "1".repeat(64)), hit("projects/p1", "2".repeat(64))] : [];
      return new Resource<FolderListing>(async () => ({ value: { folder, folders: [], files } }), null, `${folder}|${search?.query}`, { maxAge: DAY, persist: false }).ensure();
    });
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)) });
    await fireEvent.click(screen.getByRole("radio", { name: m.files_search() }));
    await until(() => expect(screen.getByRole("searchbox")).toBeTruthy());
    await fireEvent.input(screen.getByRole("searchbox"), { target: { value: "zip" } });
    // The search goes out once typing pauses
    await new Promise((r) => setTimeout(r, 350));
    await until(() => expect(screen.getByRole("button", { name: "tmp.zip" })).toBeTruthy());
    const section = (name: string) => screen.getByRole("button", { name }).closest("td")!.querySelector(".sr-only")?.textContent;
    expect(section("tmp.zip")).toBe("tmp");
    expect(section("projects/p1.zip")).toBe("projects");
  });

  it("uploads the files picked with its button into tmp, a notice saying where", async () => {
    const s = server({});
    const loading = vi.spyOn(toaster, "loading");
    const update = vi.spyOn(toaster, "update");
    const { container } = render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)) });
    expect(screen.getByRole("button", { name: m.files_upload() })).toBeTruthy();
    const file = new File(["x"], "scan.nii");
    const picker = container.querySelector<HTMLInputElement>("input[type=file]")!;
    Object.defineProperty(picker, "files", { value: [file], configurable: true });
    await fireEvent.change(picker);
    await until(() => expect(s.uploadFile).toHaveBeenCalledWith(file, expect.any(Function)));
    expect(loading).toHaveBeenCalledWith(expect.objectContaining({ title: m.files_uploading({ name: "scan.nii", folder: "tmp" }) }));
    await until(() =>
      expect(update).toHaveBeenCalledWith(
        expect.any(String),
        expect.objectContaining({ type: "success", title: m.files_uploaded({ name: "scan.nii", folder: "tmp" }) }),
      ),
    );
    // Already in tmp: nothing to move
    expect(s.editUserFiles).not.toHaveBeenCalled();
    loading.mockRestore();
    update.mockRestore();
  });

  it("takes files dropped anywhere on it into the open folder of my_files", async () => {
    const s = server({ "my_files/scans": { folder: "my_files/scans", folders: [], files: [] } });
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)), folder: "my_files/scans" });
    const region = screen.getByRole("region", { name: m.tool_file_explorer() });
    const file = new File(["x"], "brain.zip");
    const dataTransfer = { files: [file], types: ["Files"], dropEffect: "none" };
    await fireEvent.dragOver(region, { dataTransfer });
    await until(() => expect(screen.getByText(m.files_drop_here({ folder: "my_files/scans" }))).toBeTruthy());
    await fireEvent.drop(region, { dataTransfer });
    await until(() => expect(screen.queryByText(m.files_drop_here({ folder: "my_files/scans" }))).toBeNull());
    await until(() => expect(s.editUserFiles).toHaveBeenCalledWith("move", [`tmp/${"c".repeat(64)}`], "my_files/scans"));
    s.edits[0].finish();
  });

  it("takes no files in a browser that picks (no upload there)", async () => {
    const s = server({});
    render(FileExplorer, { sel: new LocalSelection(s.client, structuredClone(DEFAULT_STATE)), mode: "bifti", select: true });
    expect(screen.queryByRole("button", { name: m.files_upload() })).toBeNull();
    const region = screen.getByRole("region", { name: m.tool_file_explorer() });
    await fireEvent.drop(region, { dataTransfer: { files: [new File(["x"], "a.zip")], types: ["Files"] } });
    expect(s.uploadFile).not.toHaveBeenCalled();
  });
});
