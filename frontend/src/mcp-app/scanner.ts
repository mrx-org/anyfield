import { mount } from "svelte";
import "../app.css";
import Scanner from "../lib/components/scanner/Scanner.svelte";
import McpApp from "./McpApp.svelte";

// No footer: without a session the scanner tells the chat about its measurements itself
mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-scanner", toolName: "scanner", tool: Scanner },
});
