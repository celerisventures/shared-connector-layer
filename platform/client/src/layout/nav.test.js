import { describe, expect, it } from "vitest";
import { SIDEBAR_ITEMS, activeNavId, visibleItems } from "./nav.js";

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

  it("places Workflows directly after Connected Apps", () => {
    const main = SIDEBAR_ITEMS.filter((i) => i.group === "main").map((i) => i.id);
    expect(main.indexOf("workflows")).toBe(main.indexOf("connected-apps") + 1);
  });

  it("highlights Workflows for editor routes", () => {
    expect(activeNavId("/workflows")).toBe("workflows");
    expect(activeNavId("/workflows/abc")).toBe("workflows");
  });

  it("shows Workflow blocks to super admins only", () => {
    expect(visibleItems("super_admin").some((i) => i.id === "workflow-blocks")).toBe(true);
    expect(visibleItems("client_admin").some((i) => i.id === "workflow-blocks")).toBe(false);
    expect(activeNavId("/workflow-blocks")).toBe("workflow-blocks");
  });
});
