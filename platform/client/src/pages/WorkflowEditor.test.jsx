import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { renderWithAuth } from "../test/render.jsx";
import { ApiError } from "../api/errors.js";
import { resetSampleState, sampleApi } from "../api/sample.js";
import WorkflowEditor from "./WorkflowEditor.jsx";

vi.mock("../api/index.js", async () => {
  const actual = await vi.importActual("../api/sample.js");
  const { ApiError: Err } = await vi.importActual("../api/errors.js");
  return { api: actual.sampleApi, ApiError: Err };
});

let flowId;

beforeEach(async () => {
  resetSampleState();
  await sampleApi.register("editor@example.com", "password1234");
  await sampleApi.connect("gmail");
  flowId = (await sampleApi.createFlow({ templateId: "email-triage-keywords" })).flow.id;
});

function renderEditor() {
  return renderWithAuth(
    <Routes>
      <Route path="/workflows/:id" element={<WorkflowEditor />} />
    </Routes>,
    { route: `/workflows/${flowId}` },
  );
}

describe("WorkflowEditor", () => {
  it("loads a flow and shows its node names", async () => {
    renderEditor();
    await waitFor(() => expect(screen.getByText("Asks about price?")).toBeTruthy());
    expect(screen.getByText("Reply: pricing")).toBeTruthy();
    expect(screen.getByText("New email")).toBeTruthy();
  });

  it("editing a keyword then Save stores it", async () => {
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    // d3-drag (inside React Flow) cannot take a simulated mousedown in jsdom; a click event is enough.
    fireEvent.click(screen.getByText("Asks about price?"));
    const keyword = await screen.findByLabelText(/^value/i);
    await userEvent.clear(keyword);
    await userEvent.type(keyword, "cost");
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await waitFor(() => expect(screen.getByText(/saved/i)).toBeTruthy());
    const { flow } = await sampleApi.getFlow(flowId);
    expect(flow.nodes.find((n) => n.id === "cond-price").config.value).toBe("cost");
  });

  it("shows the server's problem when Save is refused", async () => {
    vi.spyOn(sampleApi, "updateFlow").mockRejectedValueOnce(
      new ApiError("INVALID_INPUT", "A flow needs exactly one trigger", {
        retryable: false,
        status: 400,
      }),
    );
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await waitFor(() =>
      expect(screen.getByText(/exactly one trigger/i)).toBeTruthy(),
    );
  });

  it("adds a node from the palette", async () => {
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await userEvent.click(screen.getByRole("button", { name: /add end/i }));
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await waitFor(() => screen.getByText(/saved/i));
    const { flow } = await sampleApi.getFlow(flowId);
    expect(flow.nodes.some((n) => n.id === "end-1")).toBe(true);
  });
});
