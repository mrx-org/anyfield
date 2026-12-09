import { mount } from "svelte";
import "../app.css";
import Home from "../lib/components/home/Home.svelte";
import McpApp from "./McpApp.svelte";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-home", toolName: "home", tool: Home },
});
