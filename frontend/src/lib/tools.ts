// The tools a workspace panel can show: name (its MCP tool without `open_`, as in
// the state's `layout`), a label and a Lucide icon for the "add tool" buttons, and
// the component. The
// backend's list is `layout.TOOLS`. The MCP Apps each import their own component
// instead: importing this would put every tool (and NiiVue) into every app.
import type { Component } from "svelte";
import AudioWaveform from "@lucide/svelte/icons/audio-waveform";
import Braces from "@lucide/svelte/icons/braces";
import Brain from "@lucide/svelte/icons/brain";
import Files from "@lucide/svelte/icons/files";
import FolderOpen from "@lucide/svelte/icons/folder-open";
import Move3d from "@lucide/svelte/icons/move-3d";
import ScanEye from "@lucide/svelte/icons/scan-eye";
import SlidersHorizontal from "@lucide/svelte/icons/sliders-horizontal";
import GitGraph from "@lucide/svelte/icons/git-graph";
import ListChecks from "@lucide/svelte/icons/list-checks";
import Magnet from "@lucide/svelte/icons/magnet";
import MessageSquareHeart from "@lucide/svelte/icons/message-square-heart";
import ScrollText from "@lucide/svelte/icons/scroll-text";
import Settings from "@lucide/svelte/icons/settings";
import SwatchBook from "@lucide/svelte/icons/swatch-book";
import Upload from "@lucide/svelte/icons/upload";
import FeedbackForm from "./components/feedback/FeedbackForm.svelte";
import FileList from "./components/files/FileList.svelte";
import FileManager from "./components/files/FileManager.svelte";
import FileUpload from "./components/files/FileUpload.svelte";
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
import ThemeEditor from "./components/theme/ThemeEditor.svelte";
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
  phantom_browser: tool(m.tool_phantom_browser, Brain, PhantomBrowser),
  nifti_viewer: tool(m.tool_nifti_viewer, ScanEye, NiftiViewer),
  fov_viewer: tool(m.tool_fov_viewer, Move3d, FovViewer),
  fov_planner: tool(m.tool_fov_planner, SlidersHorizontal, FovPlanner),
  sequence_browser: tool(m.tool_sequence_browser, AudioWaveform, SequenceBrowser),
  protocol: tool(m.tool_protocol, ListChecks, Protocol),
  scanner: tool(m.tool_scanner, Magnet, Scanner),
  scanner_config: tool(m.tool_scanner_config, Settings, ScannerConfig),
  file_manager: tool(m.tool_file_manager, FolderOpen, FileManager),
  file_list: tool(m.tool_file_list, Files, FileList),
  file_upload: tool(m.tool_file_upload, Upload, FileUpload),
  history: tool(m.tool_history, GitGraph, History, true),
  state: tool(m.tool_state, Braces, SessionEditor, true),
  log_viewer: tool(m.tool_log_viewer, ScrollText, LogViewer, true),
  feedback: tool(m.tool_feedback, MessageSquareHeart, FeedbackForm),
  theme_editor: tool(m.tool_theme_editor, SwatchBook, ThemeEditor),
};
