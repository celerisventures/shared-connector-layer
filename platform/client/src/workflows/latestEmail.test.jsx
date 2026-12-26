import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { renderWithAuth } from "../test/render.jsx";
import { resetSampleState, sampleApi } from "../api/sample.js";
import WorkflowEditor from "../pages/WorkflowEditor.jsx";
import { latestReceived } from "./latestEmail.js";

vi.mock("../api/index.js", async () => {
  const actual = await vi.importActual("../api/sample.js");
  const { ApiError } = await vi.importActual("../api/errors.js");
  return { api: actual.sampleApi, ApiError };
});

const ME = "me@example.com";
const mail = (over) => ({
  id: "m1",
  sender: "Asha <asha@example.com>",
  subject: "Order problem",
  text: "I have a complaint about my last order.",
  ...over,
});

describe("latestReceived", () => {
  it("skips mail I sent and takes the newest from someone else", () => {
    const mine = mail({ id: "sent", sender: "Me <ME@example.com>" });
    // The connector's own field names are kept, and so are its other fields.
    expect(latestReceived([mine, mail()], ME)).toMatchObject({
      id: "m1",
      sender: "Asha <asha@example.com>",
      subject: "Order problem",
      text: "I have a complaint about my last order.",
    });
  });

  it("returns null when there is nothing from someone else", () => {
    expect(latestReceived([mail({ sender: ME })], ME)).toBeNull();
    expect(latestReceived([], ME)).toBeNull();
  });

  it("leaves out quoted earlier mail so its words do not match", () => {
    const text =
      "I have a complaint.\r\n\r\nOn Fri, 18 Dec 2026, Me <me@example.com>\r\nwrote:\r\n> what is the price?";
    expect(latestReceived([mail({ text })], ME).text).toBe("I have a complaint.");
  });

  it("fills an empty subject or body", () => {
    const data = latestReceived([mail({ subject: "", text: "" })], ME);
    expect(data.subject).toBe("(no subject)");
    expect(data.text).toBe("(no text)");
  });
});

describe("Run with a real account", () => {
  let flowId;
  let list;
  let run;

  beforeEach(async () => {
    resetSampleState();
    await sampleApi.register("editor@example.com", "password1234");
    const { connection } = await sampleApi.connect("gmail");
    flowId = (await sampleApi.createFlow({ templateId: "email-triage-keywords" })).flow.id;
    const { flow } = await sampleApi.getFlow(flowId);
    for (const node of flow.nodes) {
      if (node.type === "action") node.config.connectionId = connection.id;
    }
    await sampleApi.updateFlow(flowId, flow);
    vi.spyOn(sampleApi, "connections").mockResolvedValue({
      connections: [{ ...connection, accountLabel: ME }],
    });
    vi.spyOn(sampleApi, "tools").mockResolvedValue({
      tools: [{ id: "gmail", auth: "oauth", actions: [] }],
    });
    list = vi.spyOn(sampleApi, "runAction").mockResolvedValue({ result: { items: [mail()] } });
    run = vi
      .spyOn(sampleApi, "runFlow")
      .mockResolvedValue({ run: { status: "done", result: "ok" }, steps: [] });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  async function clickRun() {
    renderWithAuth(
      <Routes>
        <Route path="/workflows/:id" element={<WorkflowEditor />} />
      </Routes>,
      { route: `/workflows/${flowId}` },
    );
    fireEvent.click(await screen.findByRole("button", { name: /^run$/i }));
  }

  it("shows the latest email and sends nothing until confirmed", async () => {
    await clickRun();
    const dialog = await screen.findByRole("dialog", { name: "Latest email" });
    expect(dialog.textContent).toContain("Asha <asha@example.com>");
    expect(dialog.textContent).toContain("Order problem");
    expect(dialog.textContent).toContain("I have a complaint about my last order.");
    expect(screen.queryByLabelText("Message id")).toBeNull();
    expect(list.mock.calls[0].slice(1, 3)).toEqual(["email.list", { limit: 10 }]);
    expect(run).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Run and send for real" }));
    expect(run).toHaveBeenCalledWith(flowId, {
      triggerData: {
        sender: "Asha <asha@example.com>",
        subject: "Order problem",
        text: "I have a complaint about my last order.",
        id: "m1",
      },
      confirmRealSend: true,
    });
  });

  it("Cancel sends nothing", async () => {
    await clickRun();
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(run).not.toHaveBeenCalled();
  });

  it("says so when there is no received email", async () => {
    list.mockResolvedValue({ result: { items: [] } });
    await clickRun();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "No received email was found",
    );
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
