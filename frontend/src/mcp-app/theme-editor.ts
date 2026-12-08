import { mount } from "svelte";
import "../app.css";
import ThemeEditor from "../lib/components/theme/ThemeEditor.svelte";
import McpApp from "./McpApp.svelte";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-theme-editor", toolName: "theme_editor", tool: ThemeEditor },
});
