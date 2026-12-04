// TEMPORARY (MRX-71, local cache): does browser storage work and last inside an MCP
// App's iframe? Runs once per app instance with a session and reports to the
// session's log (`storage probe`): which storages work, the iframe's origin, and
// what an earlier app instance left in localStorage. Remove once answered.
import { report } from "./events";

const KEY = "anyfield.storage-probe";

function tryStorage(get: () => Storage): { ok: boolean; previous?: unknown; error?: string } {
  try {
    const s = get();
    const raw = s.getItem(KEY);
    s.setItem(KEY, JSON.stringify({ time: Date.now(), href: location.href.slice(0, 120) }));
    return { ok: s.getItem(KEY) !== null, previous: raw ? JSON.parse(raw) : null };
  } catch (e) {
    return { ok: false, error: String(e).slice(0, 200) };
  }
}

function tryIndexedDb(): Promise<{ ok: boolean; error?: string }> {
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open("anyfield-probe", 1);
      req.onupgradeneeded = () => req.result.createObjectStore("p");
      req.onsuccess = () => {
        req.result.close();
        resolve({ ok: true });
      };
      req.onerror = () => resolve({ ok: false, error: String(req.error).slice(0, 200) });
      setTimeout(() => resolve({ ok: false, error: "timeout" }), 3000);
    } catch (e) {
      resolve({ ok: false, error: String(e).slice(0, 200) });
    }
  });
}

let done = false;

export async function probeStorage(tool: string): Promise<void> {
  if (done) return;
  done = true;
  const local = tryStorage(() => localStorage);
  const session = tryStorage(() => sessionStorage);
  const idb = await tryIndexedDb();
  let persisted: boolean | null = null;
  try {
    persisted = (await navigator.storage?.persisted?.()) ?? null;
  } catch {
    // unknown
  }
  report("info", "storage probe", {
    tool,
    // "null": sandbox without allow-same-origin (no storage at all)
    origin: location.origin,
    local,
    session,
    indexeddb: idb,
    persisted,
  });
}
