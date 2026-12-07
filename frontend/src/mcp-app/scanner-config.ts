import { mount } from "svelte";
import "../app.css";
import ScannerConfig from "../lib/components/scanner/ScannerConfig.svelte";
import McpApp from "./McpApp.svelte";
import { scannerConfigSummary } from "./summary";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-scanner-config", toolName: "scanner_config", tool: ScannerConfig, summary: scannerConfigSummary },
});
