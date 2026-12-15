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
  await sampleApi.register("admin@example.com", "password1234", "super_admin");
}

describe("control plane pages", () => {
  it("Credentials shows integration status", async () => {
    await signIn();
    renderApp("/credentials");
    await waitFor(() => {
      expect(screen.getByTestId("credentials-list")).toBeTruthy();
    });
    expect(document.querySelector('[data-integration="slack"]')?.textContent).toMatch(
      /Configured/,
    );
    expect(document.querySelector('[data-integration="microsoft"]')?.textContent).toMatch(
      /Not configured/,
    );
  });

  it("Variables shows non-secret config", async () => {
    await signIn();
    renderApp("/variables");
    await waitFor(() => {
      expect(screen.getByTestId("variables-table")).toBeTruthy();
    });
    expect(screen.getByText("PUBLIC_BASE_URL")).toBeTruthy();
    expect(screen.getByText("https://example.test")).toBeTruthy();
  });

  it("API Keys create shows secret once", async () => {
    await signIn();
    const user = userEvent.setup();
    renderApp("/api-keys");
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "API Keys" })).toBeTruthy();
    });
    await user.type(screen.getByLabelText("Name"), "Demo key");
    await user.selectOptions(screen.getByLabelText("Product"), "memry");
    await user.click(screen.getByRole("button", { name: "Create key" }));
    await waitFor(() => {
      expect(screen.getByTestId("created-secret")).toBeTruthy();
    });
    expect(screen.getByTestId("created-secret").textContent).toMatch(
      /memry:sample_hash_/,
    );
  });
});
