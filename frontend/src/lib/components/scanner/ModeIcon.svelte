<script lang="ts">
  // The icon of a scanner mode (Lucide).
  import { icons } from "../../icons";
  import type { ScanMode } from "../../measure";
  import { modeLabel } from "./labels";

  let { mode, class: cls = "" }: { mode: ScanMode; class?: string } = $props();

  const ICONS = { dry_run: icons.mode_dry_run, simulate: icons.mode_simulate, mrzero: icons.mode_mrzero, seq_check: icons.mode_seq_check, measure: icons.mode_measure };
  const Icon = $derived(ICONS[mode] ?? icons.mode_dry_run);
</script>

<Icon class={cls} aria-label={modeLabel(mode)} />
