<script lang="ts">
  // The scanner configurations (state field `scanner`): first, fixed, the active one
  // (`config`) with its form (name, mode, the mode's settings), then the saved ones
  // (`configs`). A saved entry is chosen if it has the active one's settings under its
  // name; else the active one is an unsaved change and "Save" saves it under the name
  // in the form, overwriting an entry of that name (an icon says so). Renaming: save
  // under the new name, delete the old one. A click on a saved entry makes it the
  // active one; the bin deletes it. The last row adds the active settings under a new
  // name (not empty, not taken) and chooses it. Planned modes (mrzero, seq_check) are
  // greyed out.
  import { m } from "../../../paraglide/messages.js";
  import Plus from "@lucide/svelte/icons/plus";
  import Save from "@lucide/svelte/icons/save";
  import Trash from "@lucide/svelte/icons/trash";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import { askConfirm } from "../../dialog.svelte";
  import {
    addBlocker,
    addPatch,
    choosePatch,
    configPatch,
    deletePatch,
    MODES,
    newSettings,
    PLANNED,
    savePatch,
    selectedConfig,
    type ScanMode,
    type ScannerConfig,
  } from "../../measure";
  import { replacePatch } from "../../state/patch";
  import type { Selection } from "../../state/selection";
  import ModeIcon from "./ModeIcon.svelte";
  import SimulateFields from "./SimulateFields.svelte";
  import { modeLabel } from "./labels";

  let { sel }: { sel: Selection } = $props();

  const scanner = $derived(sel.state?.scanner ?? null);
  const config = $derived(scanner?.config ?? null);
  const selected = $derived(scanner ? selectedConfig(scanner) : null);
  const saved = $derived(scanner ? Object.entries(scanner.configs) : []);
  const name = $derived(config?.name ?? "");
  const overwrites = $derived(!!scanner && !selected && name in scanner.configs);
  const canSave = $derived(!!scanner && !selected && !!name.trim());

  function setConfig(next: ScannerConfig) {
    if (scanner) sel.patch(configPatch(scanner, next));
  }

  function setMode(mode: ScanMode) {
    if (config && mode !== config.mode) setConfig({ name: config.name, ...newSettings(mode) } as ScannerConfig);
  }

  let newName = $state("");
  const addBlocked = $derived(scanner ? addBlocker(scanner, newName) : "empty");
  const addTitle = $derived(
    addBlocked === "empty"
      ? m.scanner_config_add_name_empty()
      : addBlocked === "exists"
        ? m.scanner_config_name_exists({ name: newName.trim() })
        : m.scanner_config_add_title({ name: newName.trim() }),
  );

  /** The active settings saved under the new name, and chosen. */
  function add() {
    if (!scanner || addBlocked) return;
    sel.patch(addPatch(scanner, newName));
    newName = "";
  }

  async function remove(entry: string) {
    if (await askConfirm({ title: m.scanner_config_delete_title({ name: entry }), confirm: m.app_delete(), danger: true }))
      sel.patch(deletePatch(entry));
  }
</script>

<div class="flex h-full flex-col gap-3 overflow-y-auto p-3 text-sm text-text">
  {#if config && scanner}
    <section class="flex flex-col gap-2 rounded-base border border-border p-2" aria-label={m.scanner_config_active()}>
      <div class="flex items-center gap-2">
        <ModeIcon mode={config.mode} class="size-4 shrink-0 text-muted" />
        <span class="min-w-0 flex-1 truncate font-medium" title={config.name}>{config.name}</span>
        {#if selected}
          <span class="badge preset-tonal-primary text-xs">{m.scanner_config_active()}</span>
        {:else}
          <span class="badge preset-tonal-warning text-xs">{m.scanner_config_unsaved()}</span>
        {/if}
      </div>

      <label class="label">
        <span class="label-text text-xs text-muted">{m.scanner_config_name()}</span>
        <div class="flex items-center gap-2">
          <input
            class="input text-sm"
            type="text"
            value={config.name}
            oninput={(e) => sel.patch({ scanner: { config: { name: e.currentTarget.value } } })}
            onkeydown={(e) => {
              if (e.key === "Enter" && !e.isComposing && canSave) {
                e.preventDefault();
                sel.patch(savePatch(scanner));
              }
            }}
          />
          {#if overwrites}
            <span class="shrink-0 text-warning-500" title={m.scanner_config_overwrites({ name })}>
              <TriangleAlert class="size-4" aria-label={m.scanner_config_overwrites({ name })} />
            </span>
          {/if}
        </div>
      </label>

      <label class="label">
        <span class="label-text text-xs text-muted">{m.scanner_config_mode()}</span>
        <select class="select text-sm" value={config.mode} onchange={(e) => setMode(e.currentTarget.value as ScanMode)}>
          {#each MODES as mode (mode)}
            <option value={mode} disabled={PLANNED.has(mode)}>
              {PLANNED.has(mode) ? m.scanner_config_planned({ mode: modeLabel(mode) }) : modeLabel(mode)}
            </option>
          {/each}
        </select>
      </label>

      {#if config.mode === "measure"}
        <label class="label">
          <span class="label-text text-xs text-muted">{m.scanner_config_scanner()}</span>
          <input
            class="input text-sm"
            type="text"
            value={config.scanner}
            placeholder={m.scanner_config_scanner_placeholder()}
            oninput={(e) => sel.patch({ scanner: { config: { scanner: e.currentTarget.value } } })}
          />
        </label>
        <label class="label">
          <span class="label-text text-xs text-muted">{m.scanner_config_token()}</span>
          <input
            class="input text-sm"
            type="password"
            autocomplete="off"
            value={config.token}
            oninput={(e) => sel.patch({ scanner: { config: { token: e.currentTarget.value } } })}
          />
        </label>
      {:else if config.mode === "simulate"}
        <SimulateFields
          {config}
          onfoc={(foc) => sel.patch({ scanner: { config: { foc: replacePatch(config.foc, foc) } } })}
          ongrid={(grid) => sel.patch({ scanner: { config: { grid: replacePatch(config.grid, grid) } } })}
        />
      {:else}
        <p class="text-xs text-muted">{m.scanner_config_no_settings()}</p>
      {/if}

      <div class="flex items-center gap-2">
        <p class="min-w-0 flex-1 text-xs text-muted">{m.scanner_config_rename_hint()}</p>
        <button
          type="button"
          class="btn btn-sm preset-filled-primary-500 shrink-0"
          disabled={!canSave}
          title={name.trim() ? m.scanner_config_save_title({ name }) : m.scanner_config_name_empty()}
          onclick={() => sel.patch(savePatch(scanner))}
        >
          <Save class="size-4" aria-hidden="true" />
          {m.scanner_config_save()}
        </button>
      </div>
      {#if sel.error}<p class="text-xs text-error-500">{sel.error}</p>{/if}
    </section>

    <section class="flex flex-col gap-1">
      <h2 class="text-xs font-semibold uppercase tracking-wide text-muted">{m.scanner_config_saved()}</h2>
      {#each saved as [entry, settings] (entry)}
        <div class="flex items-center gap-1 rounded-base {selected === entry ? 'preset-tonal-primary' : ''}">
          <button
            type="button"
            class="btn btn-sm min-w-0 flex-1 justify-start hover:preset-tonal"
            aria-pressed={selected === entry}
            title={m.scanner_config_choose({ name: entry })}
            onclick={() => sel.patch(choosePatch(scanner, entry))}
          >
            <ModeIcon mode={settings.mode} class="size-4 shrink-0" />
            <span class="truncate">{entry}</span>
            <span class="ml-auto shrink-0 text-xs text-muted">{modeLabel(settings.mode)}</span>
          </button>
          <button
            type="button"
            class="btn-icon btn-icon-sm hover:preset-tonal shrink-0"
            aria-label={m.scanner_config_delete({ name: entry })}
            title={m.scanner_config_delete({ name: entry })}
            onclick={() => remove(entry)}
          >
            <Trash class="size-4" aria-hidden="true" />
          </button>
        </div>
      {:else}
        <p class="text-xs text-muted">{m.scanner_config_none_saved()}</p>
      {/each}
      <div class="flex items-center gap-2 pt-1">
        <input
          class="input text-sm"
          type="text"
          aria-label={m.scanner_config_add()}
          placeholder={m.scanner_config_add_placeholder()}
          bind:value={newName}
          onkeydown={(e) => {
            if (e.key === "Enter" && !e.isComposing) {
              e.preventDefault();
              add();
            }
          }}
        />
        <button
          type="button"
          class="btn btn-sm preset-filled-primary-500 shrink-0"
          disabled={!!addBlocked}
          title={addTitle}
          onclick={add}
        >
          <Plus class="size-4" aria-hidden="true" />
          {m.scanner_config_add_button()}
        </button>
      </div>
    </section>
  {:else if sel.error}
    <p class="text-xs text-error-500">{sel.error}</p>
  {/if}
</div>
