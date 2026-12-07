// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/svelte";
import { describe, expect, it } from "vitest";
import { m } from "../../../paraglide/messages.js";
import type { AnyfieldClient } from "../../client/anyfield";
import { selectedConfig } from "../../measure";
import { LocalSelection } from "../../state/local.svelte";
import { DEFAULT_STATE } from "../../state/patch";
import type { State } from "../../types";
import ScannerConfig from "./ScannerConfig.svelte";

function setup() {
  const state: State = structuredClone(DEFAULT_STATE);
  state.scanner.config = { name: "Mine", mode: "measure", scanner: "s1", token: "t" };
  const sel = new LocalSelection({} as AnyfieldClient, state);
  render(ScannerConfig, { sel });
  const input = screen.getByLabelText(m.scanner_config_add()) as HTMLInputElement;
  const button = screen.getByRole("button", { name: m.scanner_config_add_button() }) as HTMLButtonElement;
  return { sel, input, button, before: Object.keys(state.scanner.configs) };
}

describe("ScannerConfig: add by name", () => {
  it("is blocked while the name is empty", async () => {
    const { sel, input, button, before } = setup();
    expect(button.disabled).toBe(true);
    await fireEvent.input(input, { target: { value: "   " } });
    expect(button.disabled).toBe(true);
    await fireEvent.keyDown(input, { key: "Enter" });
    expect(Object.keys(sel.state.scanner.configs)).toEqual(before);
  });

  it("is blocked for a name that exists", async () => {
    const { sel, input, button, before } = setup();
    const taken = before[0];
    await fireEvent.input(input, { target: { value: ` ${taken} ` } });
    expect(button.disabled).toBe(true);
    expect(button.title).toBe(m.scanner_config_name_exists({ name: taken }));
    await fireEvent.keyDown(input, { key: "Enter" });
    expect(Object.keys(sel.state.scanner.configs)).toEqual(before);
    expect(sel.state.scanner.config.name).toBe("Mine");
  });

  it("adds a new name with the active settings, chooses it and clears the field", async () => {
    const { sel, input, button } = setup();
    await fireEvent.input(input, { target: { value: "  Lab  " } });
    expect(button.disabled).toBe(false);
    await fireEvent.click(button);
    expect(sel.state.scanner.configs.Lab).toEqual({ mode: "measure", scanner: "s1", token: "t" });
    expect(selectedConfig(sel.state.scanner)).toBe("Lab");
    expect(input.value).toBe("");
    expect(button.disabled).toBe(true);
  });

  it("adds on Enter", async () => {
    const { sel, input } = setup();
    await fireEvent.input(input, { target: { value: "Lab" } });
    await fireEvent.keyDown(input, { key: "Enter" });
    expect(selectedConfig(sel.state.scanner)).toBe("Lab");
    expect(input.value).toBe("");
  });
});
