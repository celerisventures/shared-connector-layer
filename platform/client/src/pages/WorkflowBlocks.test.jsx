import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithAuth } from "../test/render.jsx";
import { resetSampleState, sampleApi } from "../api/sample.js";
import WorkflowBlocks from "./WorkflowBlocks.jsx";

vi.mock("../api/index.js", async () => {
  const actual = await vi.importActual("../api/sample.js");
  const { ApiError } = await vi.importActual("../api/errors.js");
  return { api: actual.sampleApi, ApiError };
});

beforeEach(() => {
  resetSampleState();
});

async function asAdmin() {
  await sampleApi.register("admin@example.com", "password1234", "super_admin");
  renderWithAuth(<WorkflowBlocks />, { route: "/workflow-blocks" });
  await waitFor(() => expect(screen.getAllByTestId("block-row").length).toBeGreaterThan(0));
}

describe("Workflow blocks admin", () => {
  it("is closed to anyone who is not a super admin", async () => {
    await sampleApi.register("user@example.com", "password1234");
    renderWithAuth(<WorkflowBlocks />, { route: "/workflow-blocks" });
    await waitFor(() => expect(screen.getByText(/only a super admin/i)).toBeTruthy());
  });

  it("lists the logic blocks and the apps", async () => {
    await asAdmin();
    expect(screen.getByText("Condition", { selector: "strong" })).toBeTruthy();
    expect(screen.getAllByText("Built-in").length).toBeGreaterThan(0);
    const apps = within(screen.getByTestId("app-list"));
    expect(apps.getByText("Gmail")).toBeTruthy();
    expect(apps.getByText("Slack")).toBeTruthy();
    // The old per-action blocks are gone.
    expect(screen.queryByText("Reply to email")).toBeNull();
  });

  it("creates a logic block", async () => {
    await asAdmin();
    await userEvent.click(screen.getByRole("button", { name: /new logic block/i }));
    const dialog = screen.getByRole("dialog", { name: /new block/i });
    await userEvent.click(within(dialog).getByRole("radio", { name: /^end/i }));
    await userEvent.type(within(dialog).getAllByLabelText(/^label/i)[0], "Escalated");
    expect(within(dialog).getByLabelText(/^key/i).value).toBe("escalated");
    await userEvent.click(within(dialog).getByRole("radio", { name: "bell" }));
    await userEvent.click(within(dialog).getByRole("button", { name: /create block/i }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const { blocks } = await sampleApi.blocks();
    expect(blocks.find((b) => b.key === "escalated")).toMatchObject({ executor: "end", icon: "bell" });
  });

  it("edits an app: renames an action, switches one off and hides a field", async () => {
    await asAdmin();
    await userEvent.click(screen.getByRole("button", { name: /^edit gmail$/i }));
    const dialog = screen.getByRole("dialog", { name: /edit gmail/i });
    const label = within(dialog).getByLabelText(/label for email.reply/i);
    await userEvent.clear(label);
    await userEvent.type(label, "Reply");
    await userEvent.click(within(dialog).getByLabelText(/offer list new emails/i));
    const row = label.closest(".op-row");
    await userEvent.click(within(row).getByRole("button", { name: /fields/i }));
    const field = within(row).getByText("messageId").closest(".block-field");
    await userEvent.type(within(field).getAllByRole("textbox")[1], "{{{{trigger.id}}");
    await userEvent.click(within(field).getByLabelText(/hide/i));
    await userEvent.click(within(dialog).getByRole("button", { name: /save app/i }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    const gmail = (await sampleApi.blocks()).providers.find((p) => p.id === "gmail");
    const reply = gmail.operations.find((o) => o.skill === "email.reply");
    expect(reply.label).toBe("Reply");
    expect(reply.fields).toEqual([
      expect.objectContaining({ name: "messageId", default: "{{trigger.id}}", hidden: true }),
    ]);
    expect(gmail.operations.find((o) => o.skill === "email.listNew").enabled).toBe(false);
  });

  it("switching an app off saves at once", async () => {
    await asAdmin();
    await userEvent.click(screen.getByLabelText(/offer slack in workflows/i));
    await waitFor(async () => {
      const { providers } = await sampleApi.blocks();
      expect(providers.find((p) => p.id === "slack").enabled).toBe(false);
    });
  });

  it("a built-in block offers Reset, not Delete", async () => {
    await asAdmin();
    const row = screen.getByText("Condition", { selector: "strong" }).closest("li");
    expect(within(row).getByRole("button", { name: /reset/i })).toBeTruthy();
    expect(within(row).queryByRole("button", { name: /delete/i })).toBeNull();
  });
});
