// The tools a workspace panel can show: name (its MCP tool without `open_`, as in
// the workspace layout), a label and a Lucide icon for the "add tool" menu, and
// the component. The
// backend's list is `layout.TOOLS`. The MCP Apps each import their own component
// instead: importing this would put every tool (and NiiVue) into every app.
import type { Component } from "svelte";
import { icons } from "./icons";
import ChatPanel from "./components/chat/ChatPanel.svelte";
import FeedbackForm from "./components/feedback/FeedbackForm.svelte";
import FileExplorer from "./components/files/FileExplorer.svelte";
import FovPlanner from "./components/fov/FovPlanner.svelte";
import FovViewer from "./components/fov/FovViewer.svelte";
import History from "./components/history/History.svelte";
import LogViewer from "./components/log/LogViewer.svelte";
import PhantomBrowser from "./components/phantom/PhantomBrowser.svelte";
import Protocol from "./components/protocol/Protocol.svelte";
import Scanner from "./components/scanner/Scanner.svelte";
import ScannerConfig from "./components/scanner/ScannerConfig.svelte";
import SequenceBrowser from "./components/sequence/SequenceBrowser.svelte";
import SessionEditor from "./components/session/SessionEditor.svelte";
import Wiki from "./components/wiki/Wiki.svelte";
import NiftiViewer from "./components/viewer/NiftiViewer.svelte";
import { m } from "../paraglide/messages.js";
import type { Selection } from "./state/selection";

export interface ToolDef {
  /** In the UI's language. */
  label: () => string;
  icon: Component<{ class?: string; "aria-hidden"?: boolean | "true" }>;
  // Components take `sel` and their own options as props
  component: Component<{ sel: Selection } & Record<string, unknown>>;
  /** Only with a session (e.g. the session editor). */
  needsSession?: boolean;
}

const tool = (label: () => string, icon: unknown, component: unknown, needsSession = false): ToolDef => ({
  label,
  icon: icon as ToolDef["icon"],
  component: component as ToolDef["component"],
  needsSession,
});

export const TOOLS: Record<string, ToolDef> = {
  phantom_browser: tool(m.tool_phantom_browser, icons.tool_phantom_browser, PhantomBrowser),
  nifti_viewer: tool(m.tool_nifti_viewer, icons.tool_nifti_viewer, NiftiViewer),
  fov_viewer: tool(m.tool_fov_viewer, icons.tool_fov_viewer, FovViewer),
  fov_planner: tool(m.tool_fov_planner, icons.tool_fov_planner, FovPlanner),
  sequence_browser: tool(m.tool_sequence_browser, icons.tool_sequence_browser, SequenceBrowser),
  protocol: tool(m.tool_protocol, icons.tool_protocol, Protocol),
  scanner: tool(m.tool_scanner, icons.tool_scanner, Scanner),
  scanner_config: tool(m.tool_scanner_config, icons.tool_scanner_config, ScannerConfig),
  file_explorer: tool(m.tool_file_explorer, icons.tool_file_explorer, FileExplorer),
  wiki: tool(m.tool_wiki, icons.tool_wiki, Wiki),
  history: tool(m.tool_history, icons.tool_history, History, true),
  state: tool(m.tool_state, icons.tool_state, SessionEditor, true),
  log_viewer: tool(m.tool_log_viewer, icons.tool_log_viewer, LogViewer, true),
  chat: tool(m.tool_chat, icons.tool_chat, ChatPanel, true),
  feedback: tool(m.tool_feedback, icons.tool_feedback, FeedbackForm),
};
