import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

async function signIn() {
  await sampleApi.register("admin@example.com", "password1234", "client_admin");
}

describe("ConnectedApps page", () => {
  it("opens a tool and lists connected products", async () => {
    await signIn();
    const user = userEvent.setup();
    renderApp("/connected-apps");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Connected Apps" })).toBeTruthy();
    });
    expect(document.querySelector('[data-tool="slack"]')).toBeTruthy();
    expect(screen.getByRole("link", { name: /WhatsApp/i })).toBeTruthy();
    expect(
      document.querySelector('[data-tool="whatsapp"] [data-tool-icon="whatsapp"] img'),
    ).toBeTruthy();
    expect(
      document.querySelector('[data-tool="slack"] [data-tool-icon="slack"] img'),
    ).toBeTruthy();
    await user.click(screen.getByRole("link", { name: /Slack/i }));
    await waitFor(() => {
      expect(screen.getByTestId("product-list")).toBeTruthy();
    });
    expect(document.querySelector('[data-product="memry"]')).toBeTruthy();
    expect(document.querySelector('[data-product="voicelink"]')).toBeTruthy();
  });

  it("sends a signed-out visit to /connected-apps to /login", async () => {
    renderApp("/connected-apps");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in" })).toBeTruthy();
    });
  });
});
