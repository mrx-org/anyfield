// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte";
import { tick } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import { m } from "../../../paraglide/messages.js";
import type { AnyfieldClient } from "../../client/anyfield";
import { toaster } from "../../toast";
import { LocalSelection } from "../../state/local.svelte";
import { DEFAULT_STATE } from "../../state/patch";
import { SessionStore } from "../../state/session.svelte";
import type { Measurement, MeasurementResult, Session, State } from "../../types";
import Scanner from "./Scanner.svelte";
import { stageShare } from "./labels";

function client(parts: Partial<AnyfieldClient> = {}): AnyfieldClient {
  return {
    transport: {},
    listMeasurements: async () => ({ measurements: [], rev: null }),
    ...parts,
  } as AnyfieldClient;
}

function measurement(over: Partial<Measurement> & Pick<Measurement, "id" | "config" | "status">): Measurement {
  return {
    mode: "simulate",
    started_at: 1_700_000_000,
    ended_at: null,
    node: "node",
    files: {},
    warnings: [],
    error: null,
    job: null,
    pending: [],
    ...over,
  };
}

function stateWith(measurements: Measurement[]): State {
  return { ...structuredClone(DEFAULT_STATE), measurements };
}

function session(state: State, rev: number): Session {
  return {
    color: "#000",
    head: "h",
    key: "sess",
    name: "S",
    project: { id: "p", name: "P" },
    rev,
    state,
    updated_at: 0,
    web_url: "https://example.test",
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

/** Names of the measurement rows; a scan whose start has not been answered yet as "<name> (starting)". */
function rows(): string[] {
  const section = screen.getByRole("region", { name: m.scanner_measurements() });
  const out: string[] = [];
  for (const el of section.children) {
    if (el.tagName !== "ARTICLE") continue;
    const name = el.querySelector(".font-medium")?.textContent?.trim() ?? "";
    out.push(el.getAttribute("aria-busy") === "true" ? `${name} (starting)` : name);
  }
  return out;
}

async function until(assert: () => void) {
  let last: unknown;
  for (let i = 0; i < 20; i++) {
    try {
      assert();
      return;
    } catch (e) {
      last = e;
      await Promise.resolve();
      await tick();
    }
  }
  throw last;
}

const runButton = () => screen.getByRole("button", { name: m.scanner_run() }) as HTMLButtonElement;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Scanner list", () => {
  it("says so when nothing has been measured", async () => {
    render(Scanner, { sel: new LocalSelection(client(), structuredClone(DEFAULT_STATE)) });
    await tick();
    expect(rows()).toEqual([]);
    expect(screen.getByText(m.scanner_no_measurements())).toBeTruthy();
  });

  it("shows a new scan at once and puts the real row in its place once the session has it", async () => {
    const run = deferred<MeasurementResult>();
    const earlier = measurement({ id: "m_old", config: "Earlier", status: "done", started_at: 1 });
    const created = measurement({ id: "m_new", config: "Simulation", status: "running", started_at: 2 });
    let answer: Session | { rev: number; unchanged: true } = { rev: 1, unchanged: true };
    const sel = new SessionStore(
      client({
        getState: async () => answer,
        runMeasurement: () => run.promise,
      }),
      "sess",
    );
    sel.accept(session(stateWith([earlier]), 1));
    render(Scanner, { sel });
    expect(rows()).toEqual(["Earlier"]);

    await fireEvent.click(runButton());
    await tick();
    expect(rows()).toEqual(["Simulation (starting)", "Earlier"]);
    expect(screen.getByText(m.scanner_stage_starting())).toBeTruthy();
    expect(screen.getByText(m.scanner_status_running())).toBeTruthy();
    expect(runButton().disabled).toBe(true);

    run.resolve({ measurement: created, rev: 2, progress: { status: "preparing", message: null } });
    await until(() => expect(runButton().disabled).toBe(false));
    // The tool answered, but the session state does not have the scan yet.
    expect(rows()).toEqual(["Simulation (starting)", "Earlier"]);

    answer = session(stateWith([created, earlier]), 2);
    sel.accept(answer);
    await until(() => expect(rows()).toEqual(["Simulation", "Earlier"]));
    expect(screen.getByText(m.scanner_status_running())).toBeTruthy();
    expect(screen.getByText(m.scanner_stage_preparing())).toBeTruthy();
  });

  it("puts the real row in place when the answer is the list", async () => {
    const run = deferred<MeasurementResult>();
    const earlier = measurement({ id: "m_old", config: "Earlier", status: "done", started_at: 1 });
    const created = measurement({ id: "m_new", config: "Simulation", status: "running", started_at: 2 });
    const sel = new LocalSelection(
      client({
        listMeasurements: async () => ({ measurements: [earlier], rev: null }),
        runMeasurement: () => run.promise,
      }),
      structuredClone(DEFAULT_STATE),
    );
    render(Scanner, { sel });
    await until(() => expect(rows()).toEqual(["Earlier"]));

    await fireEvent.click(runButton());
    await tick();
    expect(rows()).toEqual(["Simulation (starting)", "Earlier"]);

    run.resolve({ measurement: created, rev: null, progress: null });
    await until(() => expect(rows()).toEqual(["Simulation", "Earlier"]));
  });

  it("drops the starting row when the scan does not start", async () => {
    const run = deferred<MeasurementResult>();
    const sel = new LocalSelection(client({ runMeasurement: () => run.promise }), structuredClone(DEFAULT_STATE));
    render(Scanner, { sel });

    await fireEvent.click(runButton());
    await tick();
    expect(rows()).toEqual(["Simulation (starting)"]);

    const toast = vi.spyOn(toaster, "error");
    run.reject(new Error("nope"));
    await until(() => expect(toast).toHaveBeenCalledWith({ title: m.scanner_run_failed(), description: "nope" }));
    expect(screen.queryByText("nope")).toBeNull();
    expect(rows()).toEqual([]);
    expect(runButton().disabled).toBe(false);
  });

  it("toasts the error of a measurement started here once, not in its box", async () => {
    const failed = measurement({ id: "m1", config: "Simulation", status: "failed", error: "boom" });
    const sel = new LocalSelection(
      client({ runMeasurement: async () => ({ measurement: failed }) as MeasurementResult }),
      structuredClone(DEFAULT_STATE),
    );
    const toast = vi.spyOn(toaster, "error");
    render(Scanner, { sel });
    await fireEvent.click(runButton());
    await until(() => expect(rows()).toEqual(["Simulation"]));
    expect(toast).toHaveBeenCalledWith({ title: m.scanner_measurement_failed({ name: "Simulation" }), description: "boom" });
    expect(toast).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("boom")).toBeNull();
  });

  it("shows where a running job is", async () => {
    const running = measurement({ id: "m1", config: "Simulation", status: "running" });
    const sel = new LocalSelection(
      client({
        listMeasurements: async () => ({
          measurements: [running],
          rev: null,
          progress: { m1: { status: "simulating", message: "simulating and extracting the trajectory" } },
        }),
      }),
      structuredClone(DEFAULT_STATE),
    );
    render(Scanner, { sel });
    await until(() => expect(screen.getByText(m.scanner_stage_simulating())).toBeTruthy());
    expect(screen.getByText(m.scanner_status_running()).closest("[title]")?.getAttribute("title")).toBe(
      `${m.scanner_stage_simulating()} (simulating and extracting the trajectory)`,
    );
    // Third of four stages: the circle is 3/5 full, the last fifth is the result
    const circle = screen.getByRole("progressbar", { name: m.scanner_stage_simulating() });
    expect(circle.getAttribute("aria-valuenow")).toBe("60");
  });

  it("shows a stage it cannot place as an open circle", () => {
    expect([stageShare("preparing"), stageShare("reconstructing"), stageShare("queued"), stageShare("starting")]).toEqual([
      20,
      80,
      null,
      null,
    ]);
  });

  it("shows a spinner in the download menu while the protocol is still coming", async () => {
    const seq = { sha256: "a".repeat(64), url: "https://gw/files/a", file_name: "a.seq", mime: "text/plain" };
    const done = measurement({ id: "m1", config: "Dry-Run", status: "done", files: { seq }, pending: ["protocol"] });
    const listed = vi.fn(async () => ({ measurements: [done], rev: null }));
    render(Scanner, { sel: new LocalSelection(client({ listMeasurements: listed }), structuredClone(DEFAULT_STATE)) });
    await until(() => expect(screen.getByRole("status", { name: m.scanner_protocol_pending() })).toBeTruthy());
    await fireEvent.click(screen.getByRole("button", { name: m.scanner_download() }));
    await until(() => expect(screen.getByRole("menuitem", { name: "a.seq" })).toBeTruthy());
    expect(screen.queryByRole("menuitem", { name: /\.py$/ })).toBeNull();
  });

  it("shows cancelling until the server confirms", async () => {
    const cancel = deferred<MeasurementResult>();
    const running = measurement({ id: "m1", config: "Earlier", status: "running" });
    const sel = new LocalSelection(
      client({
        listMeasurements: async () => ({ measurements: [running], rev: null }),
        cancelMeasurement: () => cancel.promise,
      }),
      structuredClone(DEFAULT_STATE),
    );
    render(Scanner, { sel });
    const button = () => screen.getByRole("button", { name: m.scanner_cancel() }) as HTMLButtonElement;
    await until(() => expect(button()).toBeTruthy());
    expect(screen.getByText(m.scanner_status_running())).toBeTruthy();

    await fireEvent.click(button());
    await tick();
    expect(screen.getByText(m.scanner_status_cancelling())).toBeTruthy();
    expect(screen.queryByText(m.scanner_status_running())).toBeNull();
    expect(button().disabled).toBe(true);

    cancel.resolve({ measurement: { ...running, status: "cancelled", ended_at: 1_700_000_050 }, rev: null });
    await until(() => expect(screen.getByText(m.scanner_status_cancelled())).toBeTruthy());
    expect(screen.queryByText(m.scanner_status_cancelling())).toBeNull();
    expect(screen.queryByRole("button", { name: m.scanner_cancel() })).toBeNull();
  });

  it("drops cancelling when the server rejects it", async () => {
    const cancel = deferred<MeasurementResult>();
    const running = measurement({ id: "m1", config: "Earlier", status: "running" });
    const sel = new LocalSelection(
      client({
        listMeasurements: async () => ({ measurements: [running], rev: null }),
        cancelMeasurement: () => cancel.promise,
      }),
      structuredClone(DEFAULT_STATE),
    );
    render(Scanner, { sel });
    const button = () => screen.getByRole("button", { name: m.scanner_cancel() });
    await until(() => expect(button()).toBeTruthy());

    await fireEvent.click(button());
    await tick();
    expect(screen.getByText(m.scanner_status_cancelling())).toBeTruthy();

    cancel.reject(new Error("no"));
    await until(() => expect(screen.getByText(m.scanner_status_running())).toBeTruthy());
    expect(screen.queryByText(m.scanner_status_cancelling())).toBeNull();
    expect((button() as HTMLButtonElement).disabled).toBe(false);
  });
});
