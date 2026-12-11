// Names of the scanner modes and measurement states in the UI's language.
import { m } from "../../../paraglide/messages.js";
import type { JobStage, JobStatus, MeasurementStatus, ScanMode } from "../../measure";

/** A measurement's status, plus cancelling: cancel is sent, the server has not confirmed. */
export type ListedStatus = MeasurementStatus | "cancelling";

export const modeLabel = (mode: ScanMode): string =>
  ({
    dry_run: m.mode_dry_run,
    simulate: m.mode_simulate,
    mrzero: m.mode_mrzero,
    seq_check: m.mode_seq_check,
    measure: m.mode_measure,
  })[mode]?.() ?? mode;

export const statusLabel = (status: ListedStatus): string =>
  ({
    running: m.scanner_status_running,
    done: m.scanner_status_done,
    cancelled: m.scanner_status_cancelled,
    cancelling: m.scanner_status_cancelling,
    failed: m.scanner_status_failed,
  })[status]?.() ?? status;

/** Where a running measurement is: its job's stage (a dry run, a simulation) or its
 * scan job's status (the gateway's); one it does not know as it is. */
export const stageLabel = (status: string): string =>
  ((
    {
      starting: m.scanner_stage_starting,
      preparing: m.scanner_stage_preparing,
      building: m.scanner_stage_building,
      simulating: m.scanner_stage_simulating,
      reconstructing: m.scanner_stage_reconstructing,
      submitting: m.scanner_stage_submitting,
      queued: m.scanner_job_queued,
      downloading: m.scanner_job_downloading,
      ready: m.scanner_job_ready,
      scheduled: m.scanner_job_scheduled,
      measuring: m.scanner_job_measuring,
      converting: m.scanner_job_converting,
      uploading: m.scanner_job_uploading,
    } as Record<JobStatus | JobStage, () => string>
  )[status as JobStatus | JobStage]?.() ?? status);

/** The stages of a measurement's own job (a dry run, a simulation), in order. */
const STAGE_ORDER = ["preparing", "building", "simulating", "reconstructing"];

/** How far a job in `stage` is, in percent: each stage of STAGE_ORDER one step,
 * the last step left for the result. null for a stage outside that order. */
export function stageShare(stage: string): number | null {
  const i = STAGE_ORDER.indexOf(stage);
  return i < 0 ? null : Math.round(((i + 1) / (STAGE_ORDER.length + 1)) * 100);
}
