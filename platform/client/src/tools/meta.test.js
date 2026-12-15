import { describe, expect, it } from "vitest";
import { toolMeta } from "./meta.js";

describe("toolMeta", () => {
  it("names WhatsApp as a messaging tool", () => {
    expect(toolMeta("whatsapp")).toEqual({
      name: "WhatsApp",
      kind: "messaging",
      icon: "W",
    });
  });

  it("returns a fallback for unknown connector ids", () => {
    expect(toolMeta("not-a-real-connector")).toEqual({
      name: "not-a-real-connector",
      kind: "unknown",
      icon: "?",
    });
  });
});
