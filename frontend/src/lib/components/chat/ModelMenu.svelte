<script lang="ts">
  // The chat's model as a menu, like Cursor's: on top the settings of the model chosen
  // (yes/no ones as switches, the others as submenus), below the model itself, a submenu
  // with Auto on top and the models grouped by the first word of their name. A setting
  // always lands on a variant the model offers (lib/chat-models: choose).
  import { Menu, Portal, Switch } from "@skeletonlabs/skeleton-svelte";
  import Check from "@lucide/svelte/icons/check";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import { m } from "../../../paraglide/messages.js";
  import {
    AUTO,
    choose,
    clean,
    defaultVariant,
    groups,
    isToggle,
    label,
    type Model,
    type ModelChoice,
    modelName,
    valueName,
    valueOf,
  } from "../../chat-models";
  import { toaster } from "../../toast";

  let {
    models,
    choice,
    disabled = false,
    onlocked,
    onchange,
  }: {
    models: Model[];
    choice: ModelChoice | null;
    disabled?: boolean;
    /** Given: the menu cannot open yet (no Cursor key); the button calls this instead. */
    onlocked?: () => void;
    onchange: (choice: ModelChoice) => void;
  } = $props();

  const list = $derived(groups(models));
  const shown = $derived(choice ? label(choice.model, choice.variant) : null);
  const params = $derived(choice?.model.parameters ?? []);

  function set(id: string, value: string) {
    if (!choice) return;
    const { variant, missing } = choose(choice, id, value);
    if (missing) toaster.warning({ title: m.chat_model_no_variant() });
    onchange({ model: choice.model, variant });
  }

  function toggle(id: string) {
    if (choice) set(id, valueOf(choice.variant, id) === "true" ? "false" : "true");
  }

  function pick(id: string) {
    const model = models.find((x) => x.id === id);
    if (model?.variants?.length) onchange({ model, variant: defaultVariant(model) });
  }

  const pop = "max-h-80 min-w-44 overflow-y-auto rounded-container border border-surface-300-700 bg-surface-200-800 p-1 text-xs shadow-md";
  const trigger = "btn btn-sm max-w-56 gap-1 text-xs hover:preset-tonal";
  const row = "flex w-full items-center justify-start gap-2 text-left";
</script>

{#snippet modelItem(model: Model)}
  {@const l = label(model, defaultVariant(model))}
  <Menu.Item value={model.id} class={row}>
    <Menu.ItemText class="min-w-0 flex-1 truncate">{l.name} <span class="text-muted">{l.extra}</span></Menu.ItemText>
    {#if model.id === choice?.model.id}<Check class="size-4 shrink-0" aria-hidden="true" />{/if}
  </Menu.Item>
{/snippet}

{#snippet face()}
  <span class="truncate">
    {#if shown}{shown.name} <span class="text-muted">{shown.extra}</span>{:else}{m.chat_model_default()}{/if}
  </span>
  <ChevronDown class="size-3 shrink-0 opacity-60" aria-hidden="true" />
{/snippet}

{#if onlocked}
  <button type="button" class={trigger} {disabled} aria-label={m.chat_model()} title={m.chat_model()} onclick={onlocked}>{@render face()}</button>
{:else}
<Menu positioning={{ placement: "top-end" }} onSelect={(d) => d.value.startsWith("toggle:") && toggle(d.value.slice(7))}>
  <Menu.Trigger class={trigger} {disabled} aria-label={m.chat_model()} title={m.chat_model()}>{@render face()}</Menu.Trigger>
  <Portal>
    <Menu.Positioner>
      <Menu.Content class={pop}>
        {#if choice}
          {#if choice.model.id === AUTO}
            <p class="px-2 py-1 text-muted">{m.chat_model_auto_info()}</p>
          {:else if !params.length}
            <p class="px-2 py-1 text-muted">{m.chat_model_no_params()}</p>
          {/if}
          {#each params as p (p.id)}
            {@const value = valueOf(choice.variant, p.id)}
            {#if isToggle(p)}
              <Menu.Item value={`toggle:${p.id}`} closeOnSelect={false} class={row}>
                <Menu.ItemText class="flex-1">{clean(p.displayName) || p.id}</Menu.ItemText>
                <Switch checked={value === "true"} readOnly class="pointer-events-none">
                  <Switch.Control><Switch.Thumb /></Switch.Control>
                </Switch>
              </Menu.Item>
            {:else}
              <Menu onSelect={(d) => set(p.id, d.value)}>
                <Menu.TriggerItem value={`param:${p.id}`} class={row}>
                  <Menu.ItemText class="flex-1">{clean(p.displayName) || p.id}</Menu.ItemText>
                  <span class="text-muted">{valueName(p, value)}</span>
                  <ChevronRight class="size-4 opacity-60" aria-hidden="true" />
                </Menu.TriggerItem>
                <Portal>
                  <Menu.Positioner>
                    <Menu.Content class={pop}>
                      {#each p.values as v (v.value)}
                        <Menu.Item value={v.value} class={row}>
                          <Menu.ItemText class="flex-1">{valueName(p, v.value)}</Menu.ItemText>
                          {#if v.value === value}<Check class="size-4 shrink-0" aria-hidden="true" />{/if}
                        </Menu.Item>
                      {/each}
                    </Menu.Content>
                  </Menu.Positioner>
                </Portal>
              </Menu>
            {/if}
          {/each}
          <Menu.Separator />
        {/if}
        <Menu onSelect={(d) => pick(d.value)}>
          <Menu.TriggerItem value="models" class={row}>
            <Menu.ItemText class="flex-1">{m.chat_model()}</Menu.ItemText>
            {#if choice}<span class="truncate text-muted">{modelName(choice.model)}</span>{/if}
            <ChevronRight class="size-4 opacity-60" aria-hidden="true" />
          </Menu.TriggerItem>
          <Portal>
            <Menu.Positioner>
              <Menu.Content class={pop}>
                {#if list.auto}
                  {@render modelItem(list.auto)}
                  <Menu.Separator />
                {/if}
                {#each list.groups as g (g.name)}
                  <Menu onSelect={(d) => pick(d.value)}>
                    <Menu.TriggerItem value={`group:${g.name}`} class={row}>
                      <Menu.ItemText class="flex-1">{g.name}</Menu.ItemText>
                      {#if g.models.some((x) => x.id === choice?.model.id)}<Check class="size-4 shrink-0" aria-hidden="true" />{/if}
                      <ChevronRight class="size-4 opacity-60" aria-hidden="true" />
                    </Menu.TriggerItem>
                    <Portal>
                      <Menu.Positioner>
                        <Menu.Content class={pop}>
                          {#each g.models as model (model.id)}{@render modelItem(model)}{/each}
                        </Menu.Content>
                      </Menu.Positioner>
                    </Portal>
                  </Menu>
                {/each}
              </Menu.Content>
            </Menu.Positioner>
          </Portal>
        </Menu>
      </Menu.Content>
    </Menu.Positioner>
  </Portal>
</Menu>
{/if}
