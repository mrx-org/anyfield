import { mount } from "svelte";
import "../app.css";
import FeedbackForm from "../lib/components/feedback/FeedbackForm.svelte";
import McpApp from "./McpApp.svelte";

mount(McpApp, {
  target: document.getElementById("app")!,
  props: { name: "anyfield-feedback", toolName: "feedback", tool: FeedbackForm },
});
