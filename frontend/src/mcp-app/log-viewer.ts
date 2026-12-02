import { mount } from "svelte";
import "../app.css";
import LogViewer from "../lib/components/log/LogViewer.svelte";
import McpApp from "./McpApp.svelte";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-log-viewer", toolName: "log_viewer", tool: LogViewer },
});
