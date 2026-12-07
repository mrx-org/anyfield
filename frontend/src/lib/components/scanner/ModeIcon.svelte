<script lang="ts">
  // The icon of a scanner mode (Lucide).
  import Atom from "@lucide/svelte/icons/atom";
  import Cpu from "@lucide/svelte/icons/cpu";
  import FileCode from "@lucide/svelte/icons/file-code";
  import ScanLine from "@lucide/svelte/icons/scan-line";
  import ShieldCheck from "@lucide/svelte/icons/shield-check";
  import type { ScanMode } from "../../measure";
  import { modeLabel } from "./labels";

  let { mode, class: cls = "" }: { mode: ScanMode; class?: string } = $props();

  const ICONS = { dry_run: FileCode, simulate: Cpu, mrzero: Atom, seq_check: ShieldCheck, measure: ScanLine };
  const Icon = $derived(ICONS[mode] ?? FileCode);
</script>

<Icon class={cls} aria-label={modeLabel(mode)} />
