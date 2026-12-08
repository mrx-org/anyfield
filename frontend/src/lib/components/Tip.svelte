<script lang="ts">
  // A tooltip (Skeleton) for longer content, such as a docstring: `children` is the
  // inline part one hovers (a <span>, so it fits into a row or a label), `content`
  // what shows. Interactive: one can move into it to select text, scroll or follow a
  // link. Its size is bounded and it scrolls. `content` renders only while open, so
  // a list with a tooltip per row does not render them all.
  //
  // Two things the tooltip machine (Zag) would close it for, and must not:
  // - Scrolling: it closes on any scroll it sees from the trigger's scroll parents,
  //   the window among them, which also sees the tooltip's own (wheel, scrollbar).
  //   So no closing on scroll; the tooltip follows its trigger instead.
  // - Leaving it with a button held: selecting text past its edge, dragging its
  //   scrollbar. Its pointerleave is held back until the button is released, then
  //   passed on if the pointer is still outside (it closes after the usual delay).
  import { Portal, Tooltip } from "@skeletonlabs/skeleton-svelte";
  import { onDestroy, type Snippet } from "svelte";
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

  /** A button went down inside the tooltip and is not released yet. */
  let held = false;
  /** The pointer is outside the tooltip (while held: its leave is held back). */
  let outside = false;
  /** The machine's own pointerleave handler of the content. */
  let leave: ((e: PointerEvent) => void) | undefined;

  function hold() {
    if (held) return;
    held = true;
    window.addEventListener("pointerup", release, true);
    window.addEventListener("pointercancel", release, true);
    // A scrollbar drag may end without a pointerup reaching the page: the next
    // move without a button ends it too
    window.addEventListener("pointermove", releaseIfUp, true);
  }

  function release(e?: PointerEvent) {
    if (!held) return;
    held = false;
    window.removeEventListener("pointerup", release, true);
    window.removeEventListener("pointercancel", release, true);
    window.removeEventListener("pointermove", releaseIfUp, true);
    if (outside) leave?.(e ?? new PointerEvent("pointerleave"));
  }

  const releaseIfUp = (e: PointerEvent) => {
    if (e.buttons === 0) release(e);
  };

  onDestroy(() => release());

  /** The content's attributes, with its pointerleave held back while a button is down. */
  function guarded(attributes: Record<string, unknown>): HTMLAttributes<HTMLDivElement> {
    const own = attributes as HTMLAttributes<HTMLDivElement> & {
      onpointerleave?: (e: PointerEvent) => void;
      onpointerenter?: (e: PointerEvent) => void;
      onpointerdown?: (e: PointerEvent) => void;
    };
    leave = own.onpointerleave;
    return {
      ...own,
      onpointerdown: (e: PointerEvent) => {
        own.onpointerdown?.(e);
        if (e.button === 0) hold();
      },
      onpointerenter: (e: PointerEvent) => {
        outside = false;
        own.onpointerenter?.(e);
      },
      onpointerleave: (e: PointerEvent) => {
        outside = true;
        if (!held) own.onpointerleave?.(e);
      },
    } as HTMLAttributes<HTMLDivElement>;
  }

  /** Skeleton types the trigger's attributes for a <button>; they are the same for a <span>. */
  const asSpan = (attributes: object) => attributes as HTMLAttributes<HTMLSpanElement>;
</script>

<Tooltip
  openDelay={500}
  closeDelay={150}
  interactive
  closeOnScroll={false}
  positioning={{ placement }}
  onOpenChange={(d) => (open = d.open)}
>
  <Tooltip.Trigger>
    {#snippet element(attributes)}
      <span {...asSpan(attributes)} class={cls}>{@render children()}</span>
    {/snippet}
  </Tooltip.Trigger>
  <Portal>
    <Tooltip.Positioner>
      <Tooltip.Content class="card max-h-[60vh] w-max max-w-md overflow-auto border border-border bg-bg p-3 text-xs text-text shadow-overlay">
        {#snippet element(attributes)}
          <div {...guarded(attributes)}>
            {#if open}{@render content()}{/if}
          </div>
        {/snippet}
      </Tooltip.Content>
    </Tooltip.Positioner>
  </Portal>
</Tooltip>
