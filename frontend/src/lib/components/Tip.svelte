<script lang="ts">
  // A tooltip (Skeleton) for longer content, such as a docstring: `children` is the
  // inline part one hovers (a <span>, so it fits into a row or a label), `content`
  // what shows. Interactive: one can move into it to scroll or follow a link. Its
  // size is bounded and it scrolls. `content` renders only while open, so a list
  // with a tooltip per row does not render them all.
  import { Portal, Tooltip } from "@skeletonlabs/skeleton-svelte";
  import type { Snippet } from "svelte";
  import type { HTMLAttributes } from "svelte/elements";

  let {
    children,
    content,
    class: cls = "",
    placement = "bottom-start",
  }: {
    children: Snippet;
    content: Snippet;
    class?: string;
    placement?: "bottom-start" | "right-start" | "top-start" | "bottom";
  } = $props();

  let open = $state(false);

  /** Skeleton types the trigger's attributes for a <button>; they are the same for a <span>. */
  const asSpan = (attributes: object) => attributes as HTMLAttributes<HTMLSpanElement>;
</script>

<Tooltip openDelay={500} closeDelay={150} interactive positioning={{ placement }} onOpenChange={(d) => (open = d.open)}>
  <Tooltip.Trigger>
    {#snippet element(attributes)}
      <span {...asSpan(attributes)} class={cls}>{@render children()}</span>
    {/snippet}
  </Tooltip.Trigger>
  <Portal>
    <Tooltip.Positioner>
      <Tooltip.Content class="card max-h-[60vh] w-max max-w-md overflow-auto border border-border bg-bg p-3 text-xs text-text shadow-xl">
        {#if open}{@render content()}{/if}
      </Tooltip.Content>
    </Tooltip.Positioner>
  </Portal>
</Tooltip>
