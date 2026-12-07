import { describe, expect, it, vi } from "vitest";
import { openInWorkspace, openToolMessage, setWorkspace } from "./transport";

describe("openTool", () => {
  it("asks the chat for the tool with the session and options", () => {
    expect(openToolMessage("scanner_config")).toBe("Open the scanner_config tool: call open_scanner_config.");
    expect(openToolMessage("nifti_viewer", { url: "https://x/y.nii.gz" }, "k1")).toBe(
      'Open the nifti_viewer tool: call open_nifti_viewer with {"session_key":"k1","url":"https://x/y.nii.gz"}.',
    );
  });

  it("shows the tool in the page's workspace while one is registered", () => {
    expect(openInWorkspace("scanner")).toBe(false);
    const opener = vi.fn();
    const unregister = setWorkspace(opener);
    expect(openInWorkspace("scanner_config", { a: 1 })).toBe(true);
    expect(opener).toHaveBeenCalledWith("scanner_config", { a: 1 });
    unregister();
    expect(openInWorkspace("scanner")).toBe(false);
  });
});
