import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { renderApp } from "../test/render.jsx";
import { resetSampleState, sampleApi } from "../api/sample.js";

vi.mock("../api/index.js", async () => {
  const actual = await vi.importActual("../api/sample.js");
  const { ApiError } = await vi.importActual("../api/errors.js");
  return {
    api: actual.sampleApi,
    ApiError,
  };
});

beforeEach(() => {
  resetSampleState();
});

describe("Placeholder modules", () => {
  it("renders remaining placeholder modules without crashing", async () => {
    await sampleApi.register("admin@example.com", "password1234");
    renderApp("/agentflows");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Agentflows" })).toBeTruthy();
    });
    expect(screen.getByTestId("placeholder-empty")).toBeTruthy();
    expect(screen.getByText("Coming soon")).toBeTruthy();
  });

  it("shows Connected Apps under Agentflows in the sidebar", async () => {
    await sampleApi.register("admin@example.com", "password1234");
    renderApp("/connected-apps");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Connected Apps" })).toBeTruthy();
    });
    const links = [...document.querySelectorAll(".sidebar__link")].map((el) =>
      el.getAttribute("data-nav"),
    );
    const main = links.filter((id) =>
      [
        "chatflows",
        "agentflows",
        "connected-apps",
        "executions",
        "assistants",
        "tools",
        "credentials",
        "variables",
        "api-keys",
        "document-stores",
      ].includes(id),
    );
    expect(main.indexOf("connected-apps")).toBe(main.indexOf("agentflows") + 1);
  });
});
