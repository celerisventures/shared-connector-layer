import { describe, expect, it } from "vitest";
import { formatEventLine } from "./formatEvent.js";

describe("formatEventLine", () => {
  it("formats message.received fields", () => {
    expect(
      formatEventLine({
        type: "message.received",
        data: {
          channelId: "C1",
          userId: "U1",
          text: "hello",
          ts: "123.4",
        },
      }),
    ).toBe("message.received · channelId=C1 · userId=U1 · text=hello · ts=123.4");
  });

  it("formats mail.received", () => {
    expect(
      formatEventLine({
        type: "mail.received",
        data: { subject: "Hi", sender: "a@example.com" },
      }),
    ).toContain("mail.received");
    expect(
      formatEventLine({ type: "mail.received", data: {} }),
    ).toBe("mail.received");
  });

  it("formats calendar.updated and drive.fileChanged", () => {
    expect(
      formatEventLine({
        type: "calendar.updated",
        data: { title: "Meet" },
      }),
    ).toContain("calendar.updated");
    expect(
      formatEventLine({
        type: "drive.fileChanged",
        data: { name: "a.txt" },
      }),
    ).toContain("drive.fileChanged");
  });

  it("formats CRM contact|deal|company events including HubSpot shape", () => {
    expect(
      formatEventLine({
        type: "contact.updated",
        data: { id: "1", property: "email", value: "a@example.com" },
      }),
    ).toBe(
      "contact.updated · id=1 · property=email · value=a@example.com",
    );
    expect(
      formatEventLine({ type: "deal.created", data: {} }),
    ).toBe("deal.created");
    expect(
      formatEventLine({ type: "company.deleted", data: { id: "c9" } }),
    ).toContain("company.deleted");
  });

  it("falls back to type name and never crashes on missing data", () => {
    expect(formatEventLine({ type: "weird.thing", connector: "slack" })).toBe(
      "weird.thing · slack",
    );
    expect(formatEventLine({ type: "message.received" })).toBe(
      "message.received",
    );
    expect(formatEventLine({})).toBe("unknown");
  });
});
