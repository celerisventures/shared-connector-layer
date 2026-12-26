import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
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

  it("New workflow creates an empty flow and opens it", async () => {
    renderList();
    await waitFor(() => screen.getByRole("button", { name: /new workflow/i }));
    await userEvent.click(screen.getByRole("button", { name: /new workflow/i }));
    await waitFor(() => expect(screen.getByTestId("editor-stub")).toBeTruthy());
    const { flows } = await sampleApi.listFlows();
    expect(flows).toHaveLength(1);
    expect(flows[0].name).toBe("Untitled workflow");
    expect(flows[0].nodeCount).toBe(0);
  });

  it("Duplicate adds a copy", async () => {
    await sampleApi.createFlow({ templateId: "email-triage-keywords" });
    renderList();
    await waitFor(() => screen.getByRole("button", { name: /duplicate/i }));
    await userEvent.click(screen.getByRole("button", { name: /duplicate/i }));
    await waitFor(() => expect(screen.getAllByTestId("workflow-row")).toHaveLength(2));
    expect(screen.getByText("Email triage (keywords) (copy)")).toBeTruthy();
  });

  it("search filters by name", async () => {
    await sampleApi.createFlow({ templateId: "blank", name: "Sales inbox" });
    await sampleApi.createFlow({ templateId: "blank", name: "Support inbox" });
    renderList();
    await waitFor(() => expect(screen.getAllByTestId("workflow-row")).toHaveLength(2));
    await userEvent.type(screen.getByRole("searchbox", { name: /search workflows/i }), "supp");
    expect(screen.getAllByTestId("workflow-row")).toHaveLength(1);
    expect(screen.getByText("Support inbox")).toBeTruthy();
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
