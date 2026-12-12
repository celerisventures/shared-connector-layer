import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import ToolIcon from "./ToolIcon.jsx";

describe("ToolIcon", () => {
  it("renders a brand logo image for known connectors", () => {
    const { container } = render(<ToolIcon id="hubspot" />);
    const img = container.querySelector('[data-tool-icon="hubspot"] img');
    expect(img).toBeTruthy();
    expect(img.getAttribute("src")).toContain("/logos/hubspot.svg");
  });

  it("falls back to initials for unknown connectors", () => {
    const { container } = render(<ToolIcon id="not-a-real-connector" />);
    const el = container.querySelector('[data-tool-icon="not-a-real-connector"]');
    expect(el?.textContent).toBe("?");
    expect(el?.className).toContain("tool-icon--fallback");
  });
});
