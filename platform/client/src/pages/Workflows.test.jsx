import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { renderWithAuth } from "../test/render.jsx";
import { resetSampleState, sampleApi } from "../api/sample.js";
import Workflows from "./Workflows.jsx";

vi.mock("../api/index.js", async () => {
  const actual = await vi.importActual("../api/sample.js");
  const { ApiError } = await vi.importActual("../api/errors.js");
  return { api: actual.sampleApi, ApiError };
});

beforeEach(async () => {
  resetSampleState();
  await sampleApi.register("flows@example.com", "password1234");
});

function renderList() {
  return renderWithAuth(
    <Routes>
      <Route path="/workflows" element={<Workflows />} />
      <Route path="/workflows/:id" element={<div data-testid="editor-stub" />} />
    </Routes>,
    { route: "/workflows" },
  );
}

describe("Workflows list", () => {
  it("shows an empty state", async () => {
    renderList();
    await waitFor(() => expect(screen.getByText(/No workflows yet/i)).toBeTruthy());
  });

  it("lists flows by name", async () => {
    await sampleApi.createFlow({ templateId: "email-triage-keywords" });
    renderList();
    await waitFor(() =>
      expect(screen.getByText("Email triage (keywords)")).toBeTruthy(),
    );
    expect(screen.getAllByTestId("workflow-row")).toHaveLength(1);
  });

  it("New from template creates a flow and opens it", async () => {
    renderList();
    await waitFor(() => screen.getByRole("button", { name: /new from template/i }));
    await userEvent.click(screen.getByRole("button", { name: /new from template/i }));
    await waitFor(() => expect(screen.getByTestId("editor-stub")).toBeTruthy());
    expect((await sampleApi.listFlows()).flows).toHaveLength(1);
  });

  it("Delete asks first, then removes the row", async () => {
    await sampleApi.createFlow({ templateId: "email-triage-keywords" });
    renderList();
    await waitFor(() => screen.getByRole("button", { name: /^delete$/i }));
    await userEvent.click(screen.getByRole("button", { name: /^delete$/i }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /^delete workflow$/i }));
    await waitFor(() => expect(screen.getByText(/No workflows yet/i)).toBeTruthy());
    expect((await sampleApi.listFlows()).flows).toHaveLength(0);
  });
});
