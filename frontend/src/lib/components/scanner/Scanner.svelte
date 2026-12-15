<script lang="ts">
  // The scanner: run the active configuration (run_measurement) with a preset of the
  // saved ones (the gear opens the scanner configuration), and the measurements,
  // newest first, with their mode and state. A scan just started shows at once, as a
  // row of its own at the top, until its id is in the list (the session's state, or
  // without a session the answer); then the real row takes its place. Cancelling
  // shows as soon as cancel is sent, until the server answers. While one runs (or
  // its protocol script is still coming), list_measurements is polled (it writes
  // the end into the session; the session's poll then shows it).
  // Per measurement: cancel while it runs, take its protocol over (a new change of the
  // current state), the sequence view (later) and the downloads (.seq, protocol .py,
  // raw signal .npy, image .nii.gz). With a session the measurements are those in its state; without
  // one those this app started, and the chat's context learns about them. Where a
  // running measurement is (its job: preparing, building, simulating, reconstructing;
  // a scan job: queued, measuring, ...) comes with each poll (`progress`, not in the
  // state) and shows next to its badge. A protocol script still coming shows as a
  // spinner where its download goes. Errors and
  // warnings are toasts, not in the boxes: a measurement's once, when it ends here
  // (afterwards in its badge's tooltip).
  import { m } from "../../../paraglide/messages.js";
  import Download from "@lucide/svelte/icons/download";
  import Eye from "@lucide/svelte/icons/eye";
  import Image from "@lucide/svelte/icons/image";
  import Import from "@lucide/svelte/icons/import";
  import LoaderCircle from "@lucide/svelte/icons/loader-circle";
  import Play from "@lucide/svelte/icons/play";
  import Settings from "@lucide/svelte/icons/settings";
  import Square from "@lucide/svelte/icons/square";
  import { Menu, Portal } from "@skeletonlabs/skeleton-svelte";
  import { onMount, untrack } from "svelte";
  import { formatDateTime } from "../../i18n.svelte";
  import {
    choosePatch,
    downloads,
    measurementsSummary,
    newestFirst,
    protocolPatch,
    RECO_TOOL,
    runBlocker,
    selectedConfig,
    type DownloadKind,
    type ScanMode,
  } from "../../measure";
  import { activity } from "../../state/activity.svelte";
  import { recentPatch } from "../../state/niftis";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";
  import type { FileRef, JobProgress, Measurement, Session, State } from "../../types";
  import ModeIcon from "./ModeIcon.svelte";
  import StageProgress from "./StageProgress.svelte";
  import { modeLabel, stageLabel, statusLabel, type ListedStatus } from "./labels";

  // Other props (e.g. `state` of open_scanner without a session) are the selection's
  let { sel }: { sel: Selection } & Record<string, unknown> = $props();

  const POLL_MS = 2000;
  const BADGE: Record<ListedStatus, string> = {
    running: "preset-tonal-primary",
    done: "preset-tonal-success",
    cancelled: "preset-tonal-warning",
    cancelling: "preset-tonal-warning",
    failed: "preset-tonal-error",
  };
  const DOWNLOAD_LABEL: Record<DownloadKind, () => string> = {
    seq: m.scanner_download_seq,
    py: m.scanner_download_py,
    npy: m.scanner_download_npy,
    nii: m.scanner_download_nii,
  };

  const key = $derived(sel.sessionKey);
  const scanner = $derived(sel.state?.scanner ?? null);
  const selected = $derived(scanner ? selectedConfig(scanner) : null);
  const blocker = $derived(scanner ? runBlocker(scanner.config) : "planned");
  const runnable = $derived(blocker === null);
  /** Without a session: what this app started (list_measurements). */
  let local = $state<Measurement[]>([]);
  /** Where running measurements are, by id (from the last poll). */
  let progress = $state<Record<string, JobProgress>>({});
  /** A scan whose run_measurement has not landed in the list yet. Shown at the top. */
  let pending = $state<{ config: string; mode: ScanMode; started_at: number } | null>(null);
  /** Its id, once the server has answered. The real row takes its place when the list has it. */
  let pendingId = $state<string | null>(null);
  /** Ids whose cancel is sent and not yet confirmed. */
  let cancelling = $state<Record<string, true>>({});
  const serverList = $derived(key ? (sel.state?.measurements ?? []) : local);
  const list = $derived(newestFirst(serverList));
  /** The pending row, until its id is in the list. */
  const above = $derived(pending && !(pendingId && serverList.some((x) => x.id === pendingId)) ? pending : null);
  /** Polled while one runs or waits for a file (its protocol script). */
  const running = $derived(list.some((x) => x.status === "running" || x.pending.length > 0));
  let starting = $state(false);
  let busy = $state<string | null>(null);
  const chat = $derived(!!sel.client.transport.openLink);
  let told = "";

  /** Without a session the chat's model learns what the measurements gave. */
  function tellChat() {
    const text = measurementsSummary(local, progress);
    if (text === told || !sel.client.transport.setChatContext) return;
    told = text;
    sel.client.transport.setChatContext(text).catch(() => {});
  }

  async function poll() {
    const k = key;
    const r = await sel.client.listMeasurements(k);
    progress = r.progress ?? {};
    if (k) {
      if (r.rev != null) await sel.refresh?.();
    } else {
      local = r.measurements;
      tellChat();
    }
  }

  const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
  const fail = (title: string, e: unknown) => toaster.error({ title, description: message(e) });

  onMount(() => {
    if (!key) poll().catch((e) => fail(m.scanner_list_failed(), e));
  });

  // While one runs (activity.poll starts untracked and pauses while the page sleeps)
  $effect(() => {
    if (!running) return;
    return activity.poll(poll, () => POLL_MS, { immediate: false });
  });

  // Drop the placeholder once its measurement is in the list (a later poll may bring it).
  $effect(() => {
    if (!pendingId || !serverList.some((x) => x.id === pendingId)) return;
    untrack(() => {
      pending = null;
      pendingId = null;
    });
  });

  async function run() {
    const current = scanner;
    if (starting || !current || !sel.state) return;
    starting = true;
    pendingId = null;
    pending = { config: current.config.name, mode: current.config.mode, started_at: Date.now() / 1000 };
    try {
      const r = await sel.client.runMeasurement(key, key ? undefined : ($state.snapshot(sel.state) as State));
      watched.add(r.measurement.id);
      if (r.progress) progress = { ...progress, [r.measurement.id]: r.progress };
      if (key) await sel.refresh?.();
      else {
        local = [r.measurement, ...local.filter((x) => x.id !== r.measurement.id)];
        tellChat();
      }
      pendingId = r.measurement.id;
    } catch (e) {
      fail(m.scanner_run_failed(), e);
      pending = null;
      pendingId = null;
    } finally {
      starting = false;
    }
  }

  async function act(id: string, fn: () => Promise<void>, failed: () => string) {
    if (busy) return;
    busy = id;
    try {
      await fn();
    } catch (e) {
      toaster.error({ title: failed(), description: message(e) });
    } finally {
      busy = null;
    }
  }

  const cancel = (x: Measurement) =>
    act(
      x.id,
      async () => {
        cancelling = { ...cancelling, [x.id]: true };
        try {
          const r = await sel.client.cancelMeasurement(x.id);
          if (key) await sel.refresh?.();
          else local = local.map((y) => (y.id === x.id ? r.measurement : y));
        } finally {
          const next = { ...cancelling };
          delete next[x.id];
          cancelling = next;
        }
      },
      m.scanner_cancel_failed,
    );

  /** Its protocol onto the current state: with a session the server changes it, else here. */
  const apply = (x: Measurement) =>
    act(
      x.id,
      async () => {
        const r = await sel.client.applyMeasurementProtocol(x.id, key);
        if (r.session) sel.accept?.(r.session as unknown as Session);
        else if (sel.state) sel.patch(protocolPatch(sel.state, r.protocol));
        toaster.success({ title: m.scanner_protocol_applied() });
      },
      m.scanner_protocol_not_applied,
    );

  /** With a session the measured state is its node; without, the server's record has it. */
  const canApply = (x: Measurement) => (key ? !!x.node : true);

  /** In the chat through the host (the sandbox blocks downloads), else as a link. */
  async function download(f: FileRef) {
    if (!chat) {
      const a = document.createElement("a");
      a.href = f.url;
      a.download = f.file_name;
      a.click();
      return;
    }
    try {
      await sel.client.transport.openLink?.(f.url);
    } catch (e) {
      fail(m.scanner_download_failed(), e);
    }
  }

  /** The image in the NIfTI viewer: in front of the NIfTIs opened (every viewer follows
   * the front), then a viewer to the front (a new one if there is none). */
  function showReco(f: FileRef) {
    const patch = sel.state ? recentPatch(sel.state, { url: f.url, title: f.file_name }) : null;
    if (patch) sel.patch(patch);
    sel.client.openTool?.(RECO_TOOL, { url: f.url, title: f.file_name }).catch((e) => fail(m.scanner_open_failed(), e));
  }

  // A measurement seen running here that is done shows its image. Not in an MCP App:
  // there opening a tool writes to the chat.
  const seenRunning = new Set<string>();
  $effect(() => {
    for (const x of list) {
      if (x.status === "running") seenRunning.add(x.id);
      else if (seenRunning.delete(x.id) && x.status === "done" && x.files.reco_magnitude && !chat)
        untrack(() => showReco(x.files.reco_magnitude!));
    }
  });

  // A measurement started or seen running here tells its error and warnings once it
  // ends, as toasts
  const watched = new Set<string>();
  $effect(() => {
    for (const x of list) {
      if (x.status === "running") watched.add(x.id);
      else if (watched.delete(x.id)) untrack(() => tell(x));
    }
  });

  function tell(x: Measurement) {
    if (x.error) toaster.error({ title: m.scanner_measurement_failed({ name: x.config }), description: x.error });
    if (x.warnings.length)
      toaster.warning({ title: m.scanner_measurement_warnings({ name: x.config }), description: x.warnings.join("; ") });
  }

  /** A badge's tooltip: where it is (its scan job, or its job's stage), or the error and warnings. */
  function badgeTitle(x: Measurement, job: JobProgress | undefined): string | undefined {
    if (job) {
      const where = `${stageLabel(job.status)}${job.message ? ` (${job.message})` : ""}`;
      return x.job ? `${m.scanner_job()}: ${where}` : where;
    }
    const text = [x.error, ...x.warnings].filter(Boolean).join("\n");
    return text || undefined;
  }

  function configure() {
    sel.client.openTool?.("scanner_config").catch((e) => fail(m.scanner_open_failed(), e));
  }
</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  {#if scanner}
    <div class="flex items-center gap-2">
      <button
        type="button"
        class="btn btn-sm preset-filled-primary-500 shrink-0"
        disabled={starting || !runnable}
        title={blocker === "no_token" ? m.scanner_no_token() : runnable ? m.scanner_run_title() : m.scanner_not_runnable()}
        onclick={run}
      >
        {#if starting}<LoaderCircle class="size-4 animate-spin" aria-hidden="true" />{:else}<Play class="size-4" aria-hidden="true" />{/if}
        {m.scanner_run()}
      </button>
      <ModeIcon mode={scanner.config.mode} class="size-4 shrink-0 text-muted" />
      <select
        class="select min-w-0 flex-1 text-sm"
        aria-label={m.scanner_preset()}
        title={m.scanner_preset()}
        value={selected ?? ""}
        onchange={(e) => sel.patch(choosePatch(scanner, e.currentTarget.value))}
      >
        {#if !selected}<option value="" disabled>{m.scanner_unsaved({ name: scanner.config.name })}</option>{/if}
        {#each Object.entries(scanner.configs) as [name, settings] (name)}
          <option value={name}>{name === modeLabel(settings.mode) ? name : `${name} · ${modeLabel(settings.mode)}`}</option>
        {/each}
      </select>
      {#if sel.client.openTool}
        <button
          type="button"
          class="btn-icon btn-icon-sm hover:preset-tonal shrink-0"
          aria-label={m.scanner_configure()}
          title={m.scanner_configure()}
          onclick={configure}
        >
          <Settings class="size-4" aria-hidden="true" />
        </button>
      {/if}
    </div>
    {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}

    <section class="flex flex-col gap-2" aria-label={m.scanner_measurements()}>
      <h2 class="text-xs font-semibold uppercase tracking-wide text-muted">{m.scanner_measurements()}</h2>
      {#if above}
        <article class="flex items-center gap-2 rounded-base border border-border p-2" aria-busy="true">
          <ModeIcon mode={above.mode} class="size-4 shrink-0 text-muted" />
          <span class="min-w-0 flex-1 truncate font-medium" title="{above.config} · {modeLabel(above.mode)}">{above.config}</span>
          <span class="shrink-0 text-xs text-muted">{formatDateTime(new Date(above.started_at * 1000))}</span>
          <span class="max-w-32 shrink truncate text-xs text-muted">{stageLabel("starting")}</span>
          <span class="badge {BADGE.running} shrink-0 gap-1 text-xs">
            <StageProgress stage="starting" />
            {statusLabel("running")}
          </span>
        </article>
      {/if}
      {#each list as x (x.id)}
        {@const files = downloads(x)}
        {@const status = cancelling[x.id] ? "cancelling" : x.status}
        {@const job = x.status === "running" ? progress[x.id] : undefined}
        <article class="flex flex-col gap-1 rounded-base border border-border p-2">
          <div class="flex items-center gap-2">
            <ModeIcon mode={x.mode} class="size-4 shrink-0 text-muted" />
            <span class="min-w-0 flex-1 truncate font-medium" title="{x.config} · {modeLabel(x.mode)}">{x.config}</span>
            <span class="shrink-0 text-xs text-muted">{formatDateTime(new Date(x.started_at * 1000))}</span>
            {#if job}
              <span class="max-w-32 shrink truncate text-xs text-muted" title={job.message ?? stageLabel(job.status)}>{stageLabel(job.status)}</span>
            {/if}
            <span
              class="badge {BADGE[status]} shrink-0 gap-1 text-xs"
              title={badgeTitle(x, job)}
            >
              {#if status === "running"}<StageProgress stage={job?.status ?? "starting"} />
              {:else if status === "cancelling"}<LoaderCircle class="size-3 animate-spin" aria-hidden="true" />{/if}
              {statusLabel(status)}
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-1">
            {#if x.status === "running"}
              <button
                type="button"
                class="btn btn-sm preset-tonal-error"
                disabled={busy === x.id}
                onclick={() => cancel(x)}
              >
                <Square class="size-4" aria-hidden="true" />
                {m.scanner_cancel()}
              </button>
            {/if}
            <button
              type="button"
              class="btn btn-sm hover:preset-tonal"
              disabled={busy === x.id || !canApply(x)}
              title={canApply(x) ? m.scanner_apply_protocol_title() : m.scanner_no_protocol()}
              onclick={() => apply(x)}
            >
              <Import class="size-4" aria-hidden="true" />
              {m.scanner_apply_protocol()}
            </button>
            <span title={m.scanner_coming_later()}>
              <button type="button" class="btn-icon btn-icon-sm" disabled aria-label={m.scanner_seq_view()}>
                <Eye class="size-4" aria-hidden="true" />
              </button>
            </span>
            {#if sel.client.openTool && x.files.reco_magnitude}
              {@const reco = x.files.reco_magnitude}
              <button
                type="button"
                class="btn-icon btn-icon-sm hover:preset-tonal"
                aria-label={m.scanner_show_reco()}
                title={m.scanner_show_reco()}
                onclick={() => showReco(reco)}
              >
                <Image class="size-4" aria-hidden="true" />
              </button>
            {/if}
            <span class="flex-1"></span>
            {#if files.length || x.pending.includes("protocol")}
              {@const protocolPending = x.pending.includes("protocol")}
              <Menu onSelect={(e) => { const f = files.find((d) => d.kind === e.value); if (f) download(f.file); }}>
                <Menu.Trigger class="btn btn-sm hover:preset-tonal" aria-label={m.scanner_download()} title={m.scanner_download()}>
                  {m.scanner_download()}
                  {#if protocolPending}
                    <span role="status" aria-label={m.scanner_protocol_pending()} title={m.scanner_protocol_pending()}>
                      <LoaderCircle class="size-4 animate-spin" aria-hidden="true" />
                    </span>
                  {:else}
                    <Download class="size-4" aria-hidden="true" />
                  {/if}
                </Menu.Trigger>
                <Portal>
                  <Menu.Positioner>
                    <Menu.Content>
                      {#if protocolPending}
                        <Menu.Item value="protocol-pending" disabled>
                          <LoaderCircle class="size-3.5 animate-spin" aria-hidden="true" />
                          <Menu.ItemText class="text-xs">{m.scanner_protocol_pending()}</Menu.ItemText>
                        </Menu.Item>
                      {/if}
                      {#each files as d (d.kind)}
                        <Menu.Item value={d.kind} title={DOWNLOAD_LABEL[d.kind]()}>
                          <Menu.ItemText class="font-mono text-xs">{d.file.file_name}</Menu.ItemText>
                        </Menu.Item>
                      {/each}
                    </Menu.Content>
                  </Menu.Positioner>
                </Portal>
              </Menu>
            {/if}
          </div>
        </article>
      {:else}
        {#if !above}<p class="text-xs text-muted">{m.scanner_no_measurements()}</p>{/if}
      {/each}
    </section>
  {:else if sel.error}
    <p class="text-xs text-error-500">{sel.error}</p>
  {/if}
</div>
