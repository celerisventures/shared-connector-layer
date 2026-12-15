import { describe, expect, it } from "vitest";
import { SIDEBAR_ITEMS, activeNavId } from "./nav.js";

describe("sidebar nav", () => {
  it("places Connected Apps directly under Agentflows", () => {
    const main = SIDEBAR_ITEMS.filter((i) => i.group === "main").map((i) => i.id);
    const agent = main.indexOf("agentflows");
    const connected = main.indexOf("connected-apps");
    expect(agent).toBeGreaterThanOrEqual(0);
    expect(connected).toBe(agent + 1);
  });

  it("highlights Connected Apps for tool routes", () => {
    expect(activeNavId("/connected-apps")).toBe("connected-apps");
    expect(activeNavId("/connected-apps/slack")).toBe("connected-apps");
    expect(activeNavId("/credentials")).toBe("credentials");
  });
});
