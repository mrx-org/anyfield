import { afterEach, describe, expect, it } from "vitest";
import { MAX_NOTICES, notifications } from "./notifications.svelte";
import { toaster } from "./toast";

afterEach(() => notifications.clear());

describe("notifications", () => {
  it("notes every toast once, newest first, as unread", () => {
    toaster.error({ title: "Not saved", description: "boom" });
    toaster.success({ title: "Copied" });
    toaster.create({ title: "Hello", type: "warning" });
    expect(notifications.list.map((n) => [n.kind, n.title, n.description])).toEqual([
      ["warning", "Hello", undefined],
      ["success", "Copied", undefined],
      ["error", "Not saved", "boom"],
    ]);
    expect(notifications.unread).toBe(3);
    notifications.read();
    expect(notifications.unread).toBe(0);
    expect(notifications.list).toHaveLength(3);
  });

  it("keeps the newest few", () => {
    for (let i = 0; i < MAX_NOTICES + 5; i++) notifications.add("info", `n${i}`);
    expect(notifications.list).toHaveLength(MAX_NOTICES);
    expect(notifications.list[0].title).toBe(`n${MAX_NOTICES + 4}`);
  });
});
