import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { renderWithAuth } from "../test/render.jsx";
import { ApiError } from "../api/errors.js";
import { markSampleConnectionReal, resetSampleState, sampleApi } from "../api/sample.js";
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

  async function setReplyConnection(connectionId) {
    const { flow } = await sampleApi.getFlow(flowId);
    const nodes = flow.nodes.map((n) =>
      n.id === "reply-price" ? { ...n, config: { ...n.config, connectionId } } : n,
    );
    await sampleApi.updateFlow(flowId, { name: flow.name, nodes, edges: flow.edges });
  }

  async function startRun() {
    await userEvent.click(screen.getByRole("button", { name: /^run$/i }));
    await userEvent.click(await screen.findByRole("button", { name: /run now/i }));
  }

  it("Run saves, runs the sample email and shows the steps and path", async () => {
    await setReplyConnection("conn_gmail_1");
    const update = vi.spyOn(sampleApi, "updateFlow");
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await startRun();
    await waitFor(() => expect(screen.getByTestId("run-panel")).toBeTruthy());
    expect(update).toHaveBeenCalled();
    const ids = screen.getAllByTestId("run-step").map((el) => el.getAttribute("data-node-id"));
    expect(ids).toEqual(["trigger", "cond-price", "reply-price", "end-price"]);
    const visited = document.querySelectorAll('.flow-node[data-visited="true"]');
    expect(visited.length).toBe(4);
  });

  it("a real connection asks first; Cancel sends nothing, Confirm sends", async () => {
    await setReplyConnection("conn_gmail_1");
    markSampleConnectionReal("conn_gmail_1");
    const run = vi.spyOn(sampleApi, "runFlow");
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await startRun();
    const confirm = await screen.findByRole("dialog", { name: /send for real/i });
    expect(confirm).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /^cancel$/i }));
    expect(run).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("run-panel")).toBeNull();

    await startRun();
    await screen.findByRole("dialog", { name: /send for real/i });
    await userEvent.click(screen.getByRole("button", { name: /send for real/i }));
    await waitFor(() => expect(screen.getByTestId("run-panel")).toBeTruthy());
    expect(run).toHaveBeenLastCalledWith(
      flowId,
      expect.objectContaining({ confirmRealSend: true }),
    );
  });

  it("a failed step shows its error code and marks the node", async () => {
    await setReplyConnection("conn_gmail_1");
    vi.spyOn(sampleApi, "runFlow").mockResolvedValueOnce({
      run: {
        id: "run_x",
        status: "failed",
        error: { code: "NOT_FOUND", message: "Connection not found" },
      },
      steps: [
        { seq: 1, nodeId: "trigger", type: "trigger", input: {}, output: {}, branch: null, error: null, durationMs: 1 },
        {
          seq: 2,
          nodeId: "reply-price",
          type: "action",
          input: {},
          output: null,
          branch: null,
          error: { code: "NOT_FOUND", message: "Connection not found" },
          durationMs: 2,
        },
      ],
    });
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await startRun();
    await waitFor(() => expect(screen.getByTestId("run-panel")).toBeTruthy());
    const steps = screen.getAllByTestId("run-step");
    const failed = steps.find((el) => el.getAttribute("data-node-id") === "reply-price");
    expect(within(failed).getByText(/NOT_FOUND/)).toBeTruthy();
    expect(within(steps[0]).queryByText(/NOT_FOUND/)).toBeNull();
    expect(screen.getByRole("alert").textContent).toMatch(/NOT_FOUND/);
    expect(document.querySelectorAll(".flow-node.is-failed").length).toBe(1);
  });

  it("Run is disabled while a run is in progress, so a double click cannot send twice", async () => {
    await setReplyConnection("conn_gmail_1");
    let finish;
    const pending = new Promise((resolve) => {
      finish = resolve;
    });
    const real = sampleApi.runFlow.bind(sampleApi);
    const run = vi.spyOn(sampleApi, "runFlow").mockImplementationOnce(async (...args) => {
      await pending;
      return real(...args);
    });
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await startRun();
    const busy = await screen.findByRole("button", { name: /running/i });
    expect(busy.disabled).toBe(true);
    await userEvent.click(busy);
    expect(run).toHaveBeenCalledTimes(1);
    finish();
    await waitFor(() => expect(screen.getByTestId("run-panel")).toBeTruthy());
    expect(screen.getByRole("button", { name: /^run$/i }).disabled).toBe(false);
  });
});
