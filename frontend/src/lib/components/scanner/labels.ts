// Names of the scanner modes and measurement states in the UI's language.
import { m } from "../../../paraglide/messages.js";
import type { MeasurementStatus, ScanMode } from "../../measure";

export const modeLabel = (mode: ScanMode): string =>
  ({
    dry_run: m.mode_dry_run,
    simulate: m.mode_simulate,
    mrzero: m.mode_mrzero,
    seq_check: m.mode_seq_check,
    measure: m.mode_measure,
  })[mode]?.() ?? mode;

export const statusLabel = (status: MeasurementStatus): string =>
  ({
    running: m.scanner_status_running,
    done: m.scanner_status_done,
    cancelled: m.scanner_status_cancelled,
    failed: m.scanner_status_failed,
  })[status]?.() ?? status;
