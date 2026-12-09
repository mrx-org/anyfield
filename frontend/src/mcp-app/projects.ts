import { mount } from "svelte";
import "../app.css";
import Projects from "../lib/components/projects/Projects.svelte";
import McpApp from "./McpApp.svelte";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-projects", toolName: "projects", tool: Projects },
});
