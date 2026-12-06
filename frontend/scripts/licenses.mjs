// Writes src/lib/info/licenses.md: the open-source packages anyfield uses, frontend
// (pnpm, with the build tools) and backend (uv, without the dev group), grouped by
// licence. Shown at the end of the info dialog. Run after changing dependencies:
// `pnpm licenses:md` (needs pnpm and uv).
import { execFileSync, execSync } from "node:child_process";
import { writeFileSync } from "node:fs";

const run = (cmd, args, opts = {}) => execFileSync(cmd, args, { encoding: "utf8", maxBuffer: 64 * 1024 * 1024, ...opts });

// Native builds for one platform (e.g. @rolldown/binding-win32-x64-msvc): which of
// them pnpm installed depends on the machine, so none are listed
const PLATFORM = /[-/](win32|darwin|linux|android|freebsd|openbsd|netbsd|sunos|aix|openharmony|wasm32)(-|$)/;

/** One spelling per licence: "Apache 2.0", "Apache-2.0 license" → "Apache-2.0"; no outer brackets. */
const tidy = (license) =>
  license
    .replace(/^\((.*)\)$/, "$1")
    .replace(/^Apache(?:[- ]2\.0)?(?: license)?$/i, "Apache-2.0");

/** Frontend: [{ name, version, license, url }] */
function frontend() {
  // A command line, not execFileSync: pnpm is a .cmd on Windows, run only by a shell
  const byLicense = JSON.parse(execSync("pnpm licenses list --json", { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 }));
  return Object.values(byLicense)
    .flat()
    .filter((p) => !PLATFORM.test(p.name))
    .map((p) => ({
      name: p.name,
      version: p.versions.join(", "),
      license: tidy(p.license),
      url: `https://www.npmjs.com/package/${p.name}`,
    }));
}

// The backend's packages on Modal (Linux, CPython): their environment markers
// evaluated for it, so the list does not depend on this machine. The licence from
// PyPI: PEP 639 License-Expression, else a short License field, else the classifier
const PY_LICENSES = String.raw`
import json, sys, urllib.request
from packaging.markers import Marker
LINUX = {"sys_platform": "linux", "platform_system": "Linux", "os_name": "posix",
         "implementation_name": "cpython", "platform_python_implementation": "CPython"}
out = []
for line in sys.stdin:
    pin, _, marker = line.partition(";")
    if marker.strip() and not Marker(marker.strip()).evaluate(LINUX):
        continue
    name, version = pin.strip().split("==")
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json") as r:
        info = json.load(r)["info"]
    lic = info.get("license_expression") or ""
    if not lic:
        field = (info.get("license") or "").strip()
        if field and "\n" not in field and len(field) < 60:
            lic = field
    if not lic:
        lic = " OR ".join(
            c.split(" :: ")[-1].removesuffix(" License").replace("Apache Software", "Apache")
            for c in info.get("classifiers") or [] if c.startswith("License :: ")
        )
    out.append({"name": info["name"], "version": version, "license": lic or "unknown"})
print(json.dumps(out))
`;

/** Backend: [{ name, version, license, url }] */
function backend() {
  const cwd = new URL("../../backend/", import.meta.url);
  const pins = run("uv", ["export", "--no-dev", "--no-hashes", "--no-emit-project", "--no-annotate", "--no-header", "--format", "requirements-txt"], { cwd })
    .split("\n")
    .filter((l) => l.includes("=="));
  const pkgs = JSON.parse(run("uv", ["run", "--no-dev", "--with", "packaging", "python", "-c", PY_LICENSES], { cwd, input: pins.join("\n") }));
  return pkgs.map((p) => ({ ...p, license: tidy(p.license), url: `https://pypi.org/project/${p.name}/` }));
}

/** One section: a heading per licence (most packages first), the packages in a list. */
function section(title, pkgs) {
  const groups = new Map();
  for (const p of pkgs) groups.set(p.license, [...(groups.get(p.license) ?? []), p]);
  const sorted = [...groups].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  const lines = [`### ${title}`, ""];
  for (const [license, list] of sorted) {
    list.sort((a, b) => a.name.localeCompare(b.name));
    lines.push(`**${license}** (${list.length}): ${list.map((p) => `[${p.name}](${p.url}) ${p.version}`).join(", ")}`, "");
  }
  return lines.join("\n");
}

// No note "generated" in the file: Markdown.svelte would show it (raw HTML is escaped)
const md = [
  section("Frontend", frontend()),
  section("Backend", backend()),
].join("\n");

const out = new URL("../src/lib/info/licenses.md", import.meta.url);
writeFileSync(out, md);
console.log(`licences → ${out.pathname}`);
