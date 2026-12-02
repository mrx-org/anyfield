import { mount } from "svelte";
import "../app.css";
import Protocol from "../lib/components/protocol/Protocol.svelte";
import McpApp from "./McpApp.svelte";
import { protocolSummary } from "./summary";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-protocol", toolName: "protocol", tool: Protocol, summary: protocolSummary },
});
