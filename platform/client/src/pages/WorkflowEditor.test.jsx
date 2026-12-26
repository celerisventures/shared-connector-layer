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
    const canvas = within(document.querySelector(".wf-canvas"));
    expect(canvas.getByText("Reply: pricing")).toBeTruthy();
    expect(canvas.getByText("New email")).toBeTruthy();
    expect(canvas.getByText("Subject or body contains “price”")).toBeTruthy();
  });

  it("going back with unsaved edits asks first", async () => {
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await userEvent.type(screen.getByLabelText(/workflow name/i), "!");
    expect(screen.getByText("Edited")).toBeTruthy();
    await userEvent.click(screen.getByRole("link", { name: /back to workflows/i }));
    expect(screen.getByRole("dialog", { name: /leave without saving/i })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /^cancel$/i }));
    expect(screen.queryByRole("dialog", { name: /leave without saving/i })).toBeNull();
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

  it("the checklist lists what is left to do, and opens a step's dialog on click", async () => {
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await userEvent.click(screen.getByRole("button", { name: /to fix/i }));
    const checklist = screen.getByRole("dialog", { name: /checklist/i });
    expect(within(checklist).getAllByText("Choose an account").length).toBe(1);
    await userEvent.click(within(checklist).getByText("Reply: pricing"));
    const dialog = screen.getByRole("dialog", { name: /step: reply: pricing/i });
    expect(within(dialog).getByRole("form", { name: /settings for reply: pricing/i })).toBeTruthy();
  });

  it("adds a logic step from the + button", async () => {
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await userEvent.click(screen.getByRole("button", { name: /^add a step$/i }));
    const picker = screen.getByRole("dialog", { name: /add a step/i });
    await userEvent.click(within(picker).getByRole("button", { name: /add end/i }));
    expect(screen.queryByRole("dialog", { name: /add a step/i })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await waitFor(() => screen.getByText(/^saved$/i));
    const { flow } = await sampleApi.getFlow(flowId);
    expect(flow.nodes.some((n) => n.id === "end-1")).toBe(true);
  });

  it("an empty flow offers only triggers first; picking one places the trigger", async () => {
    flowId = (await sampleApi.createFlow({ templateId: "blank" })).flow.id;
    renderEditor();
    await userEvent.click(await screen.findByRole("button", { name: /add first step/i }));
    const picker = screen.getByRole("dialog", { name: /what starts this workflow/i });
    expect(within(picker).getByRole("button", { name: /add trigger: new email in gmail/i })).toBeTruthy();
    expect(within(picker).getByRole("button", { name: /add trigger: run manually/i })).toBeTruthy();
    // No apps or logic before there is a trigger.
    expect(within(picker).queryByRole("button", { name: /^add gmail$/i })).toBeNull();
    expect(within(picker).queryByRole("button", { name: /add condition/i })).toBeNull();
    await userEvent.click(within(picker).getByRole("button", { name: /add trigger: new email in gmail/i }));
    expect(screen.queryByRole("button", { name: /add first step/i })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await waitFor(() => screen.getByText(/^saved$/i));
    const { flow } = await sampleApi.getFlow(flowId);
    expect(flow.nodes).toEqual([
      expect.objectContaining({ id: "trigger", type: "trigger", provider: "gmail", config: { source: "email" } }),
    ]);
  });

  it("a manual trigger runs straight away, with no sample email", async () => {
    flowId = (await sampleApi.createFlow({ templateId: "blank" })).flow.id;
    const run = vi.spyOn(sampleApi, "runFlow");
    renderEditor();
    await userEvent.click(await screen.findByRole("button", { name: /add first step/i }));
    await userEvent.click(screen.getByRole("button", { name: /add trigger: run manually/i }));
    await userEvent.click(screen.getByRole("button", { name: /^run$/i }));
    await waitFor(() => expect(run).toHaveBeenCalled());
    expect(run.mock.calls[0][1].triggerData).toEqual({});
    expect(screen.queryByRole("dialog", { name: /run workflow/i })).toBeNull();
  });

  it("after the trigger: + next to it, search an app, then click the node to pick its action", async () => {
    flowId = (
      await sampleApi.createFlow({
        name: "T",
        nodes: [{ id: "trigger", type: "trigger", name: "New email", config: { source: "email" }, position: { x: 0, y: 80 } }],
        edges: [],
      })
    ).flow.id;
    renderEditor();
    await waitFor(() => screen.getByText(/add your first step/i));
    // React Flow keeps unmeasured nodes hidden in jsdom, so click the "+" directly.
    fireEvent.click(document.querySelector('[aria-label="Add a step after New email"]'));
    const picker = screen.getByRole("dialog", { name: /add a step/i });
    await userEvent.type(within(picker).getByRole("searchbox", { name: /search apps/i }), "gmail");
    await userEvent.click(within(picker).getByRole("button", { name: /^add gmail$/i }));

    // A Gmail node appears, connected to the trigger. Clicking it opens its dialog.
    const canvas = within(document.querySelector(".wf-canvas"));
    fireEvent.click(canvas.getByText(/^Choose an action/));
    const dialog = screen.getByRole("dialog", { name: /step: gmail/i });
    expect(within(dialog).getByText(/what should gmail do/i)).toBeTruthy();
    await userEvent.click(within(dialog).getByRole("button", { name: /reply to an email/i }));
    const form = within(dialog).getByRole("form", { name: /settings for reply to an email/i });
    expect(within(form).getByLabelText(/^operation/i).value).toBe("email.reply");
    expect(within(form).getByLabelText(/^connection/i).value).toBe("conn_gmail_1");
    await userEvent.click(within(dialog).getByRole("button", { name: /^done$/i }));

    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await waitFor(() => screen.getByText(/^saved$/i));
    const { flow } = await sampleApi.getFlow(flowId);
    expect(flow.nodes.find((n) => n.id === "gmail-1")).toMatchObject({
      type: "action",
      provider: "gmail",
      name: "Reply to an email",
      config: { connectionId: "conn_gmail_1", skill: "email.reply" },
    });
    expect(flow.edges).toEqual([{ from: "trigger", to: "gmail-1" }]);
  });

  it("search lists actions across apps, and switched-off actions are not offered", async () => {
    await sampleApi.updateProvider("gmail", {
      label: "Gmail",
      enabled: true,
      operations: [{ skill: "email.send", enabled: false }],
    });
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await userEvent.click(screen.getByRole("button", { name: /^add a step$/i }));
    const picker = screen.getByRole("dialog", { name: /add a step/i });
    await userEvent.type(within(picker).getByRole("searchbox", { name: /search apps/i }), "send");
    expect(within(picker).getByRole("button", { name: /add outlook: send an email/i })).toBeTruthy();
    expect(within(picker).queryByRole("button", { name: /add gmail: send an email/i })).toBeNull();
  });

  it("an app step's operation can be switched in its dialog", async () => {
    renderEditor();
    await waitFor(() => screen.getByText("Asks about price?"));
    await userEvent.click(screen.getByRole("button", { name: /^add a step$/i }));
    const picker = screen.getByRole("dialog", { name: /add a step/i });
    await userEvent.type(within(picker).getByRole("searchbox", { name: /search apps/i }), "reply");
    await userEvent.click(within(picker).getByRole("button", { name: /add gmail: reply to an email/i }));
    fireEvent.click(within(document.querySelector(".wf-canvas")).getByText("Reply to an email"));
    const dialog = screen.getByRole("dialog", { name: /step: reply to an email/i });
    await userEvent.selectOptions(within(dialog).getByLabelText(/^operation/i), "email.send");
    expect(within(dialog).getByLabelText(/^to/i)).toBeTruthy();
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
  it("adds an AI agent from the AI section: connect a key, pick a model, tick a tool, set answer fields", async () => {
    flowId = (
      await sampleApi.createFlow({
        name: "T",
        nodes: [{ id: "trigger", type: "trigger", name: "New email", config: { source: "email" }, position: { x: 0, y: 80 } }],
        edges: [],
      })
    ).flow.id;
    renderEditor();
    await waitFor(() => screen.getByText(/add your first step/i));
    fireEvent.click(document.querySelector('[aria-label="Add a step after New email"]'));
    const picker = screen.getByRole("dialog", { name: /add a step/i });
    // Models are offered under AI, not as apps.
    expect(within(picker).queryByRole("button", { name: /^add anthropic$/i })).toBeNull();
    await userEvent.click(within(picker).getByRole("button", { name: /add ai agent: anthropic/i }));

    const canvas = within(document.querySelector(".wf-canvas"));
    fireEvent.click(canvas.getByText("Choose a model"));
    const dialog = screen.getByRole("dialog", { name: /step: anthropic agent/i });

    // No Anthropic key yet: paste one right here.
    await userEvent.type(within(dialog).getByLabelText(/anthropic api key/i), "sk-ant-test-9876");
    await userEvent.click(within(dialog).getByRole("button", { name: /^connect$/i }));
    await waitFor(() => expect(within(dialog).getByLabelText(/^account/i).value).toMatch(/^conn_anthropic_/));
    expect(within(dialog).getByRole("option", { name: "Anthropic key …9876" })).toBeTruthy();

    // The key's models are listed as suggestions.
    await waitFor(() => expect(within(dialog).getByText(/2 models available/i)).toBeTruthy());
    await userEvent.type(within(dialog).getByLabelText(/^model/i), "anthropic-sample-large");

    await userEvent.click(within(dialog).getByText("Gmail"));
    await userEvent.click(within(dialog).getByRole("checkbox", { name: /gmail.*reply to an email/i }));
    const answers = within(dialog).getByLabelText(/^answer fields/i);
    await userEvent.type(answers, "category, reply");
    fireEvent.blur(answers);
    await userEvent.click(within(dialog).getByRole("button", { name: /^done$/i }));

    await userEvent.click(screen.getByRole("button", { name: /^save$/i }));
    await waitFor(() => screen.getByText(/^saved$/i));
    const { flow } = await sampleApi.getFlow(flowId);
    const agent = flow.nodes.find((n) => n.id === "agent-1");
    expect(agent).toMatchObject({ type: "agent", provider: "anthropic", name: "Anthropic agent" });
    expect(agent.config).toMatchObject({
      model: "anthropic-sample-large",
      tools: [{ connectionId: "conn_gmail_1", skill: "email.reply" }],
      outputFields: ["category", "reply"],
    });
    expect(agent.config.connectionId).toMatch(/^conn_anthropic_/);
    expect(agent.config.prompt).toMatch(/\{\{trigger\.text\}\}/);
    expect(flow.edges).toEqual([{ from: "trigger", to: "agent-1" }]);
  });
});
