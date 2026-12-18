import { describe, expect, it } from "vitest";
import {
  addBlocker,
  addPatch,
  choosePatch,
  configPatch,
  deletePatch,
  downloads,
  measurementsSummary,
  newSettings,
  newestFirst,
  protocolPatch,
  runBlocker,
  savePatch,
  selectedConfig,
  type ScannerConfig,
} from "./measure";
import { applyPatch, DEFAULT_STATE } from "./state/patch";
import type { MeasuredProtocol, Measurement, Scanner, State } from "./types";

const scanner = (s: Partial<Scanner> = {}): Scanner => ({ ...structuredClone(DEFAULT_STATE.scanner), ...s });
const withScanner = (s: Scanner): State => ({ ...structuredClone(DEFAULT_STATE), scanner: s });
const file = (name: string) => ({ sha256: "a".repeat(64), url: `https://gw/files/${name}`, file_name: name, mime: "" });
const measurement = (over: Partial<Measurement> = {}): Measurement => ({
  id: "m_1",
  mode: "simulate",
  config: "Simulation",
  status: "done",
  started_at: 1,
  ended_at: 2,
  node: "h1",
  files: {},
  warnings: [],
  error: null,
  job: null,
  pending: [],
  ...over,
});

describe("scanner configurations", () => {
  it("chooses the entry with the active settings under its name", () => {
    expect(selectedConfig(scanner())).toBe("Simulation");
    expect(selectedConfig(scanner({ config: { name: "Simulation", mode: "dry_run" } }))).toBeNull();
    expect(selectedConfig(scanner({ config: { name: "Other", ...newSettings("simulate") } as ScannerConfig }))).toBeNull();
    // Key order does not matter
    const s = scanner({
      config: { name: "S", mode: "measure", scanner: "x", token: "t" },
      configs: { S: { token: "t", scanner: "x", mode: "measure" } },
    });
    expect(selectedConfig(s)).toBe("S");
  });

  it("switches modes and drops the settings of the other one", () => {
    const s = scanner({ config: { name: "S", mode: "measure", scanner: "x", token: "t" } });
    const next = applyPatch(withScanner(s), configPatch(s, { name: "S", mode: "dry_run" }));
    expect(next.scanner.config).toEqual({ name: "S", mode: "dry_run" });
  });

  it("chooses, saves (overwriting) and deletes saved ones", () => {
    let st = withScanner(scanner());
    st = applyPatch(st, choosePatch(st.scanner, "Dry-Run"));
    expect(st.scanner.config).toEqual({ name: "Dry-Run", mode: "dry_run" });
    st = applyPatch(st, { scanner: { config: { name: "Simulation", mode: "measure", scanner: "s1", token: "t" } } });
    expect(selectedConfig(st.scanner)).toBeNull();
    st = applyPatch(st, savePatch(st.scanner));
    expect(st.scanner.configs.Simulation).toEqual({ mode: "measure", scanner: "s1", token: "t" });
    expect(selectedConfig(st.scanner)).toBe("Simulation");
    st = applyPatch(st, deletePatch("Dry-Run"));
    expect(Object.keys(st.scanner.configs)).toEqual(["Simulation"]);
  });

  it("adds the active settings under a new name and chooses it", () => {
    const st = withScanner(scanner({ config: { name: "Simulation", mode: "measure", scanner: "s1", token: "t" } }));
    expect(addBlocker(st.scanner, "  ")).toBe("empty");
    expect(addBlocker(st.scanner, " Simulation ")).toBe("exists");
    expect(addBlocker(st.scanner, " Mine ")).toBeNull();
    const next = applyPatch(st, addPatch(st.scanner, " Mine "));
    expect(next.scanner.configs.Mine).toEqual({ mode: "measure", scanner: "s1", token: "t" });
    expect(next.scanner.configs.Simulation).toEqual(st.scanner.configs.Simulation);
    expect(selectedConfig(next.scanner)).toBe("Mine");
  });
});

describe("measurements", () => {
  it("takes a protocol over: choices and configuration replaced, the rest kept", () => {
    const st: State = {
      ...structuredClone(DEFAULT_STATE),
      phantom: { sha256: "b".repeat(64), name: "p.zip" },
      sequence: {
        source: "anyseq",
        pinned: { type: "file", path: "u", dependencies: [], python: "3.12" },
        type: "py",
        name: "gre.py",
        func: "seq_gre",
        params: { TE: 1 },
      },
      scanner: scanner({ config: { name: "Scanner", mode: "measure", scanner: "x", token: "t" } }),
    };
    const protocol: MeasuredProtocol = {
      phantom: null,
      tissues: ["GM"],
      fov: { mode: "absolute", box: { center_mm: [1, 2, 3], rotation_deg: [0, 0, 0], size_mm: [10, 10, 10] } },
      matrix: [32, 32, 1],
      sequence: { sha256: "c".repeat(64), type: "seq", name: "x.seq", func: null, params: {} },
      config: { name: "Dry-Run@x.seq", mode: "dry_run" },
    };
    const next = applyPatch(st, protocolPatch(st, protocol));
    expect(next.phantom).toBeNull();
    expect(next.tissues).toEqual(["GM"]);
    expect(next.matrix).toEqual([32, 32, 1]);
    // `func: null` removes it (merge patch): the server's default, none
    expect(next.sequence).toEqual({ sha256: "c".repeat(64), type: "seq", name: "x.seq", params: {} });
    expect(next.scanner.config).toEqual(protocol.config);
    expect(next.scanner.configs).toEqual(st.scanner.configs);
    expect(next.view).toEqual(st.view);
  });

  it("lists the downloads that are there and sorts newest first", () => {
    const x = measurement({ files: { seq: file("a.seq"), reco_magnitude: file("r.nii.gz"), signal: file("s.npy") } });
    expect(downloads(x).map((d) => d.kind)).toEqual(["seq", "npy", "nii"]);
    const all = measurement({ files: { ...x.files, protocol: file("p.py") } });
    expect(downloads(all).map((d) => d.kind)).toEqual(["py", "seq", "npy", "nii"]);
    const later = measurement({ id: "m_2", started_at: 5 });
    expect(newestFirst([x, later]).map((y) => y.id)).toEqual(["m_2", "m_1"]);
  });

  it("tells the chat what the measurements gave", () => {
    expect(measurementsSummary([])).toBe("No measurements yet.");
    const text = measurementsSummary([measurement({ files: { seq: file("a.seq") } }), measurement({ id: "m_2", status: "failed", error: "boom" })]);
    expect(text).toContain("m_1 (Simulation, simulate) done: seq a.seq (https://gw/files/a.seq)");
    expect(text).toContain("m_2 (Simulation, simulate) failed: boom");
    const running = measurement({ id: "m_3", mode: "measure", status: "running", job: "j1" });
    expect(measurementsSummary([running], { m_3: { status: "measuring", message: "slice 2" } })).toContain(
      "m_3 (Simulation, measure) running (scan job: measuring, slice 2)",
    );
    // A simulation's job: its stage; a protocol script still coming
    const simulating = measurement({ id: "m_4", status: "running" });
    expect(measurementsSummary([simulating], { m_4: { status: "simulating" } })).toContain("m_4 (Simulation, simulate) running (simulating)");
    const coming = measurement({ id: "m_5", pending: ["protocol"], files: { seq: file("a.seq") } });
    expect(measurementsSummary([coming])).toContain("m_5 (Simulation, simulate) done (coming: protocol): seq a.seq");
  });

  it("knows which configurations can run", () => {
    expect(runBlocker({ name: "S", ...newSettings("simulate") } as ScannerConfig)).toBeNull();
    expect(runBlocker({ name: "M", mode: "mrzero" })).toBe("planned");
    expect(runBlocker({ name: "P", mode: "measure", scanner: "Prisma", token: "" })).toBe("no_token");
    expect(runBlocker({ name: "P", mode: "measure", scanner: "", token: "scn_x" })).toBeNull();
  });
});
