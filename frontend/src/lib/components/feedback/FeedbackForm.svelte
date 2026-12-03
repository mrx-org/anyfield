<script lang="ts">
  // Feedback to the anyfield team (send_feedback): a text and an optional mood (five
  // faces, from angry to laughing; a second click clears it). With a session the
  // server adds a snapshot of it; without one the local state goes along as context.
  // Ctrl/Cmd+Enter sends. Nothing can be read back: after sending, only a thank-you.
  import Angry from "@lucide/svelte/icons/angry";
  import Frown from "@lucide/svelte/icons/frown";
  import Laugh from "@lucide/svelte/icons/laugh";
  import Meh from "@lucide/svelte/icons/meh";
  import Send from "@lucide/svelte/icons/send";
  import Smile from "@lucide/svelte/icons/smile";
  import { m } from "../../../paraglide/messages.js";
  import type { Selection } from "../../state/selection";
  import { toaster } from "../../toast";

  let { sel, onsent }: { sel: Selection; onsent?: () => void } = $props();

  const MOODS = [
    { value: 1, icon: Angry, label: m.feedback_mood_1 },
    { value: 2, icon: Frown, label: m.feedback_mood_2 },
    { value: 3, icon: Meh, label: m.feedback_mood_3 },
    { value: 4, icon: Smile, label: m.feedback_mood_4 },
    { value: 5, icon: Laugh, label: m.feedback_mood_5 },
  ];

  let text = $state("");
  let mood = $state<number | null>(null);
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
    <div class="flex flex-wrap items-center gap-1">
      <span class="mr-1 text-muted">{m.feedback_mood()}</span>
      {#each MOODS as mo (mo.value)}
        <button
          type="button"
          class="btn-icon btn-icon-sm {mood === mo.value ? 'preset-filled-primary-500' : 'hover:preset-tonal'}"
          aria-label={mo.label()}
          title={mo.label()}
          aria-pressed={mood === mo.value}
          onclick={() => (mood = mood === mo.value ? null : mo.value)}
        >
          <mo.icon class="size-5" aria-hidden="true" />
        </button>
      {/each}
    </div>
    <p class="text-xs text-muted">{m.feedback_privacy()}</p>
    <button type="button" class="btn btn-sm preset-filled-primary-500 self-end" disabled={!text.trim() || sending} onclick={send}>
      <Send class="size-4" aria-hidden="true" />
      {m.feedback_send()}
    </button>
  {/if}
</div>
