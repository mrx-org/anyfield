// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/svelte";
import { tick } from "svelte";
import { describe, expect, it, vi } from "vitest";
import { m } from "../../../paraglide/messages.js";
import type { AnyfieldClient } from "../../client/anyfield";
import { LocalSelection } from "../../state/local.svelte";
import { DEFAULT_STATE } from "../../state/patch";
import FeedbackForm from "./FeedbackForm.svelte";

function setup() {
  const sendFeedback = vi.fn(async () => ({}));
  const sel = new LocalSelection({ sendFeedback } as unknown as AnyfieldClient, structuredClone(DEFAULT_STATE));
  render(FeedbackForm, { sel });
  const stars = screen.getAllByRole("radio");
  const send = async () => {
    await fireEvent.input(screen.getByLabelText(m.feedback_title()), { target: { value: "Hi" } });
    await fireEvent.click(screen.getByRole("button", { name: m.feedback_send() }));
    return (sendFeedback.mock.calls.at(-1) as unknown[])[1];
  };
  return { stars, send };
}

async function click(el: HTMLElement) {
  await fireEvent.pointerDown(el);
  await fireEvent.pointerUp(el);
  await fireEvent.click(el);
  await tick();
}

describe("FeedbackForm: mood", () => {
  it("keeps the star that was clicked", async () => {
    const { stars, send } = setup();
    await click(stars[3]);
    expect(await send()).toBe(4);
  });

  it("clears it with a second click on the same star", async () => {
    const { stars, send } = setup();
    await click(stars[3]);
    await click(stars[3]);
    expect(await send()).toBe(null);
  });

  it("changes it with a click on another star", async () => {
    const { stars, send } = setup();
    await click(stars[3]);
    await click(stars[1]);
    expect(await send()).toBe(2);
  });
});
