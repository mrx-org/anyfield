// Where the chosen sequence measures and acts, for the FOV planners: its own (base) FoV,
// resolution and Field of Effect, and the FoE as loaded with the user's FoV
// (get_sequence_geometry), loaded again (debounced) when sequence, FoV or phantom change.
// The FoV the sequence encodes (estimate_sequence_fov) is INTERIM and slow: only on
// request (`estimate`). Warnings go out as toasts, each once per page (several tools
// load the same sequence: the sequence browser at once, the planners).
import { m } from "../../paraglide/messages.js";
import type { AnyfieldClient } from "../client/anyfield";
import { DEFAULT_BASE_MM } from "../geometry/fov";
import { toaster } from "../toast";
import type { EncodedFovView, FovChoice, SequenceGeometryView, State, Vec3 } from "../types";

/** Wait this long after the last change before asking again (dragging the box). */
export const GEOMETRY_DEBOUNCE_MS = 600;

/** The warnings already shown on this page. */
const WARNED = new Set<string>();

type Input = { sequence: State["sequence"]; fov: FovChoice; phantom: State["phantom"] };

export class SequenceGeometry {
  /** The last answer; it stays while the next one loads. */
  geometry = $state<SequenceGeometryView | null>(null);
  loading = $state(false);
  error = $state<string | null>(null);
  /** The FoV the sequence encodes, for `encodedFor` (INTERIM). */
  encoded = $state<EncodedFovView | null>(null);
  encodedFor = $state<string | null>(null);
  estimating = $state(false);

  #client: AnyfieldClient;
  #timer: ReturnType<typeof setTimeout> | null = null;
  #asked: string | null = null;

  constructor(client: AnyfieldClient) {
    this.#client = client;
  }

  /** The sequence's own FoV size (mm); the default box until it is known. */
  get baseSize(): Vec3 {
    return (this.geometry?.base_fov.size_mm as Vec3 | undefined) ?? DEFAULT_BASE_MM;
  }

  /** Ask again for `input`, once it has rested for `GEOMETRY_DEBOUNCE_MS`. */
  load(input: Input) {
    const key = JSON.stringify(input);
    if (key === this.#asked) return;
    if (this.#timer) clearTimeout(this.#timer);
    // A new sequence: at once (its base FoV is needed for the box); else when it rests
    const delay = this.geometry && JSON.stringify(input.sequence) === this.#sequenceKey ? GEOMETRY_DEBOUNCE_MS : 0;
    this.#timer = setTimeout(() => this.#fetch(key, input), delay);
  }

  #sequenceKey: string | null = null;

  async #fetch(key: string, input: Input) {
    this.#timer = null;
    this.#asked = key;
    this.loading = true;
    try {
      const g = await this.#client.sequenceGeometry(input.sequence, input.fov, input.phantom);
      if (this.#asked !== key) return;
      this.geometry = g;
      this.#sequenceKey = JSON.stringify(input.sequence);
      this.error = null;
      this.#warn(g.warnings);
      this.#warn([...(g.base_foe?.notes ?? []), ...(g.foe?.notes ?? [])]);
    } catch (e) {
      if (this.#asked !== key) return;
      this.error = e instanceof Error ? e.message : String(e);
    } finally {
      if (this.#asked === key) this.loading = false;
    }
  }

  /** The FoV the sequence encodes (simulates its trajectory: slow; says so). */
  async estimate(input: Omit<Input, "phantom">) {
    if (this.estimating || !input.sequence) return;
    this.estimating = true;
    const key = JSON.stringify(input);
    toaster.warning({ title: m.geometry_estimate_slow_title(), description: m.geometry_estimate_slow() });
    try {
      this.encoded = await this.#client.estimateSequenceFov(input.sequence, input.fov);
      this.encodedFor = key;
      this.#warn(this.encoded.warnings);
    } catch (e) {
      toaster.error({ title: m.geometry_estimate_failed(), description: e instanceof Error ? e.message : String(e) });
    } finally {
      this.estimating = false;
    }
  }

  /** Whether `encoded` is for this sequence and FoV. */
  encodedIsFor(input: Omit<Input, "phantom">): boolean {
    return this.encodedFor === JSON.stringify(input);
  }

  #warn(warnings: string[]) {
    for (const w of warnings) {
      if (WARNED.has(w)) continue;
      WARNED.add(w);
      toaster.warning({ title: m.geometry_warning(), description: w });
    }
  }

  destroy() {
    if (this.#timer) clearTimeout(this.#timer);
    this.#asked = null;
  }
}
