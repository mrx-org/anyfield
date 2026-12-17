// Downloading a file the browser can fetch (the gateway's CAS): as a link, in a chat
// through the host (an MCP App's sandbox blocks downloads).
import type { Transport } from "./client/transport";

/** Downloads `url` as `name`; throws if the host cannot open it. */
export async function downloadFile(transport: Transport, url: string, name: string): Promise<void> {
  if (transport.openLink) return transport.openLink(url);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
}
