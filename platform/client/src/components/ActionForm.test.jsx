import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "../api/errors.js";
import { ActionForm } from "./ActionForm.jsx";
import * as payloadMod from "./payload.js";

const slackActions = [
  {
    name: "channel.list",
    writes: false,
    enabled: true,
    fields: [
      { name: "pageToken", type: "text", required: false },
      { name: "limit", type: "number", required: false },
    ],
  },
  {
    name: "message.send",
    writes: true,
    enabled: true,
    fields: [
      { name: "target", type: "text", required: true },
      { name: "text", type: "longtext", required: true },
    ],
  },
];

const updateActions = [
  {
    name: "calendar.updateEvent",
    writes: true,
    enabled: true,
    fields: [
      { name: "eventId", type: "text", required: true },
      { name: "title", type: "text", required: true },
      { name: "startAt", type: "datetime", required: true },
      { name: "endAt", type: "datetime", required: true },
      { name: "description", type: "longtext", required: false },
      { name: "location", type: "text", required: false },
      { name: "allDay", type: "boolean", required: false },
      { name: "attendees", type: "list", required: false },
      { name: "calendarId", type: "text", required: false },
    ],
  },
];

const uploadActions = [
  {
    name: "drive.upload",
    writes: true,
    enabled: true,
    fields: [
      { name: "name", type: "text", required: true },
      { name: "mimeType", type: "text", required: true },
      { name: "contentBase64", type: "file", required: true },
      { name: "parentId", type: "text", required: false },
    ],
  },
];

const downloadActions = [
  {
    name: "drive.download",
    writes: false,
    enabled: true,
    fields: [{ name: "fileId", type: "text", required: true }],
  },
];

const deleteActions = [
  {
    name: "drive.delete",
    writes: true,
    enabled: true,
    fields: [{ name: "fileId", type: "text", required: true }],
  },
];

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("ActionForm", () => {
  it("blocks submit when required fields are missing", async () => {
    const runAction = vi.fn();
    render(
      <ActionForm
        connectionId="conn_1"
        actions={slackActions}
        runAction={runAction}
      />,
    );
    await userEvent.selectOptions(screen.getByTestId("action-select"), "message.send");
    await userEvent.click(screen.getByTestId("run-action"));
    expect(screen.getByText("Fill in all required fields")).toBeTruthy();
    expect(runAction).not.toHaveBeenCalled();
  });

  it("coerces field types and omits empty optionals on read actions", async () => {
    const runAction = vi.fn().mockResolvedValue({
      result: { channels: [], next_page_token: null },
    });
    render(
      <ActionForm
        connectionId="conn_1"
        actions={slackActions}
        runAction={runAction}
      />,
    );
    await userEvent.selectOptions(screen.getByTestId("action-select"), "channel.list");
    await userEvent.type(screen.getByTestId("field-limit"), "10");
    await userEvent.click(screen.getByTestId("run-action"));
    await waitFor(() => expect(runAction).toHaveBeenCalled());
    expect(runAction.mock.calls[0][2]).toEqual({ limit: 10 });
  });

  it("prefills update-event from getEvent and sends those values back", async () => {
    const runAction = vi.fn(async (_id, action, payload) => {
      if (action === "calendar.getEvent") {
        return {
          result: {
            id: payload.eventId,
            title: "Sample Meeting",
            description: "Discuss sample data",
            location: "Example Room",
            start_at: "2026-02-01T10:00:00.000Z",
            end_at: "2026-02-01T11:00:00.000Z",
            all_day: false,
            attendees: ["ada@example.com"],
            calendar_id: "cal_primary",
            status: "confirmed",
            updated_at: "2026-01-20T12:00:00.000Z",
          },
        };
      }
      return { result: { id: payload.eventId, title: payload.title } };
    });

    render(
      <ActionForm
        connectionId="conn_cal"
        actions={updateActions}
        runAction={runAction}
      />,
    );
    await userEvent.type(screen.getByTestId("field-eventId"), "evt_1");
    await userEvent.click(screen.getByTestId("load-event"));
    await waitFor(() =>
      expect(screen.getByTestId("field-title").value).toBe("Sample Meeting"),
    );
    await userEvent.click(screen.getByTestId("run-action"));
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() =>
      expect(runAction).toHaveBeenCalledWith(
        "conn_cal",
        "calendar.updateEvent",
        expect.objectContaining({
          eventId: "evt_1",
          title: "Sample Meeting",
          startAt: "2026-02-01T10:00:00.000Z",
          endAt: "2026-02-01T11:00:00.000Z",
          description: "Discuss sample data",
          location: "Example Room",
          allDay: false,
          attendees: ["ada@example.com"],
          calendarId: "cal_primary",
        }),
        expect.any(String),
      ),
    );
  });

  it("refuses a file over 5 MB before sending", async () => {
    const runAction = vi.fn();
    render(
      <ActionForm
        connectionId="conn_drive"
        actions={uploadActions}
        runAction={runAction}
      />,
    );
    const big = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "big.bin", {
      type: "application/octet-stream",
    });
    await userEvent.upload(screen.getByTestId("field-contentBase64"), big);
    expect(screen.getByText("File is larger than 5 MB")).toBeTruthy();
    expect(runAction).not.toHaveBeenCalled();
  });

  it("download saves a file and does not render content", async () => {
    const trigger = vi
      .spyOn(payloadMod, "triggerDownload")
      .mockImplementation(() => {});
    const runAction = vi.fn().mockResolvedValue({
      result: {
        id: "file_1",
        name: "sample.txt",
        mime_type: "text/plain",
        contentBase64: "c2FtcGxl",
      },
    });
    render(
      <ActionForm
        connectionId="conn_drive"
        actions={downloadActions}
        runAction={runAction}
      />,
    );
    await userEvent.type(screen.getByTestId("field-fileId"), "file_1");
    await userEvent.click(screen.getByTestId("run-action"));
    await waitFor(() => expect(trigger).toHaveBeenCalled());
    expect(screen.queryByText("c2FtcGxl")).toBeNull();
  });

  it("delete shows This cannot be undone; cancel does nothing", async () => {
    const runAction = vi.fn();
    render(
      <ActionForm
        connectionId="conn_drive"
        actions={deleteActions}
        runAction={runAction}
      />,
    );
    await userEvent.type(screen.getByTestId("field-fileId"), "file_1");
    await userEvent.click(screen.getByTestId("run-action"));
    expect(screen.getByText(/This cannot be undone/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(runAction).not.toHaveBeenCalled();
  });

  it("write confirmation names the target", async () => {
    const runAction = vi.fn().mockResolvedValue({
      result: { message_id: "1", channel_id: "C1", sent_at: "t" },
    });
    render(
      <ActionForm
        connectionId="conn_1"
        actions={slackActions}
        runAction={runAction}
      />,
    );
    await userEvent.selectOptions(screen.getByTestId("action-select"), "message.send");
    await userEvent.type(screen.getByTestId("field-target"), "C_GENERAL");
    await userEvent.type(screen.getByTestId("field-text"), "hello");
    await userEvent.click(screen.getByTestId("run-action"));
    expect(screen.getByText(/Send message to C_GENERAL/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(runAction).toHaveBeenCalled());
  });

  it("disables the button while running", async () => {
    let resolveRun;
    const runAction = vi.fn(
      () =>
        new Promise((resolve) => {
          resolveRun = resolve;
        }),
    );
    render(
      <ActionForm
        connectionId="conn_1"
        actions={slackActions}
        runAction={runAction}
      />,
    );
    await userEvent.click(screen.getByTestId("run-action"));
    expect(screen.getByTestId("run-action").disabled).toBe(true);
    resolveRun({ result: { channels: [], next_page_token: null } });
    await waitFor(() => expect(screen.getByTestId("run-action").disabled).toBe(false));
  });

  it("reuses Idempotency-Key after REQUEST_IN_PROGRESS for unchanged form", async () => {
    const keys = [];
    const runAction = vi.fn(async (_id, _action, _payload, key) => {
      keys.push(key);
      if (keys.length === 1) {
        throw new ApiError("REQUEST_IN_PROGRESS", "in progress", {
          status: 409,
          retryable: true,
        });
      }
      return {
        result: { message_id: "1", channel_id: "C1", sent_at: "t" },
      };
    });

    render(
      <ActionForm
        connectionId="conn_1"
        actions={slackActions}
        runAction={runAction}
      />,
    );
    await userEvent.selectOptions(screen.getByTestId("action-select"), "message.send");
    await userEvent.type(screen.getByTestId("field-target"), "C_GENERAL");
    await userEvent.type(screen.getByTestId("field-text"), "hello");
    await userEvent.click(screen.getByTestId("run-action"));
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(screen.getByText(/still in progress|in progress/i)).toBeTruthy());
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(keys.length).toBe(2));
    expect(keys[0]).toBe(keys[1]);
  });

  it("makes a new Idempotency-Key after an edit", async () => {
    const keys = [];
    const runAction = vi.fn(async (_id, _action, _payload, key) => {
      keys.push(key);
      return {
        result: { message_id: "1", channel_id: "C1", sent_at: "t" },
      };
    });
    render(
      <ActionForm
        connectionId="conn_1"
        actions={slackActions}
        runAction={runAction}
      />,
    );
    await userEvent.selectOptions(screen.getByTestId("action-select"), "message.send");
    await userEvent.type(screen.getByTestId("field-target"), "C_GENERAL");
    await userEvent.type(screen.getByTestId("field-text"), "hello");
    await userEvent.click(screen.getByTestId("run-action"));
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(keys.length).toBe(1));
    await userEvent.clear(screen.getByTestId("field-text"));
    await userEvent.type(screen.getByTestId("field-text"), "hello again");
    await userEvent.click(screen.getByTestId("run-action"));
    await userEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(keys.length).toBe(2));
    expect(keys[0]).not.toBe(keys[1]);
  });

  it("passes next_page_token back as pageToken", async () => {
    const runAction = vi
      .fn()
      .mockResolvedValueOnce({
        result: { channels: [{ id: "1", name: "a" }], next_page_token: "tok2" },
      })
      .mockResolvedValueOnce({
        result: { channels: [], next_page_token: null },
      });
    render(
      <ActionForm
        connectionId="conn_1"
        actions={slackActions}
        runAction={runAction}
      />,
    );
    await userEvent.click(screen.getByTestId("run-action"));
    await waitFor(() => expect(screen.getByTestId("next-page")).toBeTruthy());
    await userEvent.click(screen.getByTestId("next-page"));
    await waitFor(() => expect(runAction).toHaveBeenCalledTimes(2));
    expect(runAction.mock.calls[1][2]).toEqual({ pageToken: "tok2" });
  });
});
