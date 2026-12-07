import { mount } from "svelte";
import "../app.css";
import NiftiViewer from "../lib/components/viewer/NiftiViewer.svelte";
import McpApp from "./McpApp.svelte";
import { niftiViewerSummary } from "./summary";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-nifti-viewer", toolName: "nifti_viewer", tool: NiftiViewer, summary: niftiViewerSummary },
});
