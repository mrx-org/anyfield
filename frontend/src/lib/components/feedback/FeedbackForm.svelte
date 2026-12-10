<script lang="ts">
  // Feedback to the anyfield team (send_feedback): a text and an optional mood (a
  // rating, 1 bad to 5 great; clicking the current star clears it). With a session
  // the server adds a snapshot of it; without one the local state goes along as
  // context. Ctrl/Cmd+Enter sends. Nothing can be read back: after sending, only a thank-you.
  import Send from "@lucide/svelte/icons/send";
  import { RatingGroup } from "@skeletonlabs/skeleton-svelte";
  import { m } from "../../../paraglide/messages.js";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";

  let { sel, onsent }: { sel: Selection; onsent?: () => void } = $props();

  const MOODS = [m.feedback_mood_1, m.feedback_mood_2, m.feedback_mood_3, m.feedback_mood_4, m.feedback_mood_5];
  /** What a star says to assistive tech: the mood at that step. */
  const moodLabel = (index: number) => MOODS[index - 1]?.() ?? String(index);

  let text = $state("");
  let mood = $state<number | null>(null);
  // The mood before the current click. Today the item's onclick runs before zag's (which
  // sets `mood`); compared with `mood` itself, a swap of that order would clear every new
  // star at once. The effect runs after the click, so `before` is right in either order.
  let before: number | null = null;
  $effect(() => {
    before = mood;
  });
  let sending = $state(false);
  let sent = $state(false);

  async function send() {
    const t = text.trim();
    if (!t || sending) return;
    sending = true;
    try {
      const context = sel.sessionKey ? undefined : { state: sel.state };
      await sel.client.sendFeedback(t, mood, sel.sessionKey, context);
      sent = true;
      text = "";
      mood = null;
      toaster.success({ title: m.feedback_thanks() });
      onsent?.();
    } catch (e) {
      toaster.error({ title: m.feedback_not_sent(), description: e instanceof Error ? e.message : String(e) });
    } finally {
      sending = false;
    }
  }
</script>

<div class="flex flex-col gap-3 p-2 text-sm">
  {#if sent}
    <p>{m.feedback_thanks()}</p>
    <button type="button" class="btn btn-sm preset-tonal self-start" onclick={() => (sent = false)}>{m.feedback_another()}</button>
  {:else}
    <textarea
      bind:value={text}
      class="textarea min-h-28"
      rows="5"
      maxlength="5000"
      placeholder={m.feedback_placeholder()}
      aria-label={m.feedback_title()}
      onkeydown={(e) => {
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.isComposing) {
          e.preventDefault();
          void send();
        }
      }}
    ></textarea>
    <RatingGroup
      count={5}
      value={mood ?? -1}
      onValueChange={(e) => (mood = e.value >= 1 ? e.value : null)}
      translations={{ ratingValueText: moodLabel }}
    >
      <div class="flex flex-wrap items-center gap-2">
        <RatingGroup.Label class="text-muted">{m.feedback_mood()}</RatingGroup.Label>
        <RatingGroup.Control class="flex">
          {#each [1, 2, 3, 4, 5] as n (n)}
            <RatingGroup.Item
              index={n}
              class="cursor-pointer text-muted data-highlighted:text-warning-500"
              onclick={() => {
                if (before === n) mood = null;
              }}
            />
          {/each}
        </RatingGroup.Control>
      </div>
      <RatingGroup.HiddenInput />
    </RatingGroup>
    <p class="text-xs text-muted">{m.feedback_privacy()}</p>
    <button type="button" class="btn btn-sm preset-filled-primary-500 self-end" disabled={!text.trim() || sending} onclick={send}>
      <Send class="size-4" aria-hidden="true" />
      {m.feedback_send()}
    </button>
  {/if}
</div>
