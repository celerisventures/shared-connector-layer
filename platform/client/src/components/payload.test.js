import { describe, expect, it } from "vitest";
import {
  buildPayload,
  confirmMessage,
  eventResultToFormValues,
} from "./payload.js";

describe("buildPayload", () => {
  it("sends numbers as integers, booleans as booleans, lists as arrays, omits empty optionals", () => {
    const fields = [
      { name: "limit", type: "number", required: false },
      { name: "unread", type: "boolean", required: false },
      { name: "to", type: "list", required: true },
      { name: "subject", type: "text", required: false },
      { name: "pageToken", type: "text", required: false },
    ];
    const payload = buildPayload(fields, {
      limit: "25",
      unread: true,
      to: "a@example.com, b@example.com",
      subject: "",
      pageToken: undefined,
    });
    expect(payload).toEqual({
      limit: 25,
      unread: true,
      to: ["a@example.com", "b@example.com"],
    });
    expect(Number.isInteger(payload.limit)).toBe(true);
  });
});

describe("eventResultToFormValues", () => {
  it("maps snake_case event fields for updateEvent", () => {
    expect(
      eventResultToFormValues({
        id: "evt_1",
        title: "Sample Meeting",
        description: "Discuss sample data",
        location: "Example Room",
        start_at: "2026-02-01T10:00:00.000Z",
        end_at: "2026-02-01T11:00:00.000Z",
        all_day: false,
        attendees: ["ada@example.com"],
        calendar_id: "cal_primary",
      }),
    ).toEqual({
      eventId: "evt_1",
      title: "Sample Meeting",
      startAt: "2026-02-01T10:00:00.000Z",
      endAt: "2026-02-01T11:00:00.000Z",
      description: "Discuss sample data",
      location: "Example Room",
      allDay: false,
      attendees: "ada@example.com",
      calendarId: "cal_primary",
    });
  });
});

describe("confirmMessage", () => {
  it("mentions undo for delete and cancel", () => {
    expect(confirmMessage("drive.delete", { fileId: "f1" })).toContain(
      "This cannot be undone",
    );
    expect(confirmMessage("calendar.cancelEvent", { eventId: "e1" })).toContain(
      "This cannot be undone",
    );
  });
});
