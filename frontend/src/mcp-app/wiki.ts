import { mount } from "svelte";
import "../app.css";
import Wiki from "../lib/components/wiki/Wiki.svelte";
import McpApp from "./McpApp.svelte";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-wiki", toolName: "wiki", tool: Wiki },
});
