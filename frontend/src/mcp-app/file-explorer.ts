import { mount } from "svelte";
import "../app.css";
import FileExplorer from "../lib/components/files/FileExplorer.svelte";
import McpApp from "./McpApp.svelte";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-file-explorer", toolName: "file_explorer", tool: FileExplorer },
});
