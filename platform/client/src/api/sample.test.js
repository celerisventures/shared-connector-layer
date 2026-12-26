import { beforeEach, describe, expect, it } from "vitest";
import { ApiError } from "./errors.js";
import { sampleApi, resetSampleState } from "./sample.js";

/** Expected allow-list: connector → action → { writes, fields: [{ name, type, required }] } */
const ALLOWED = {
  teams: {},
  jira: {},
  slack: {
    "channel.list": {
      writes: false,
      fields: [
        { name: "pageToken", type: "text", required: false },
        { name: "limit", type: "number", required: false },
      ],
    },
    "user.findByEmail": {
      writes: false,
      fields: [{ name: "email", type: "text", required: true }],
    },
    "message.send": {
      writes: true,
      fields: [
        { name: "target", type: "text", required: true },
        { name: "text", type: "longtext", required: true },
      ],
    },
  },
  hubspot: crmActions(),
  salesforce: crmActions(),
  gmail: emailActions(),
  outlook: emailActions(),
  gcalendar: {
    "calendar.listCalendars": { writes: false, fields: [] },
    "calendar.listEvents": {
      writes: false,
      fields: [
        { name: "calendarId", type: "text", required: false },
        { name: "after", type: "datetime", required: false },
        { name: "before", type: "datetime", required: false },
        { name: "query", type: "text", required: false },
        { name: "pageToken", type: "text", required: false },
        { name: "limit", type: "number", required: false },
      ],
    },
    "calendar.getEvent": {
      writes: false,
      fields: [
        { name: "eventId", type: "text", required: true },
        { name: "calendarId", type: "text", required: false },
      ],
    },
    "calendar.createEvent": {
      writes: true,
      fields: [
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
    "calendar.updateEvent": {
      writes: true,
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
    "calendar.cancelEvent": {
      writes: true,
      fields: [
        { name: "eventId", type: "text", required: true },
        { name: "calendarId", type: "text", required: false },
      ],
    },
  },
  gdrive: {
    "drive.list": {
      writes: false,
      fields: [
        { name: "pageToken", type: "text", required: false },
        { name: "limit", type: "number", required: false },
        { name: "query", type: "text", required: false },
      ],
    },
    "drive.get": {
      writes: false,
      fields: [{ name: "fileId", type: "text", required: true }],
    },
    "drive.download": {
      writes: false,
      fields: [{ name: "fileId", type: "text", required: true }],
    },
    "drive.upload": {
      writes: true,
      fields: [
        { name: "name", type: "text", required: true },
        { name: "mimeType", type: "text", required: true },
        { name: "contentBase64", type: "file", required: true },
        { name: "parentId", type: "text", required: false },
      ],
    },
    "drive.delete": {
      writes: true,
      fields: [{ name: "fileId", type: "text", required: true }],
    },
  },
  whatsapp: {
    "message.send": {
      writes: true,
      fields: [
        { name: "to", type: "text", required: true },
        { name: "text", type: "longtext", required: true },
      ],
    },
    "media.get": {
      writes: false,
      fields: [{ name: "mediaId", type: "text", required: true }],
    },
  },
  anthropic: modelActions(),
  openai: modelActions(),
  gemini: modelActions(),
};

function modelActions() {
  return {
    "model.list": { writes: false, fields: [] },
    "chat.complete": {
      writes: false,
      fields: [
        { name: "model", type: "text", required: true },
        { name: "messages", type: "list", required: true, of: { type: "object" } },
        { name: "system", type: "longtext", required: false },
        { name: "tools", type: "list", required: false, of: { type: "object" } },
        { name: "maxTokens", type: "number", required: false },
        { name: "temperature", type: "number", required: false },
      ],
    },
  };
}

function crmActions() {
  return {
    "contact.list": {
      writes: false,
      fields: [
        { name: "pageToken", type: "text", required: false },
        { name: "limit", type: "number", required: false },
      ],
    },
    "contact.get": {
      writes: false,
      fields: [{ name: "contactId", type: "text", required: true }],
    },
    "contact.search": {
      writes: false,
      fields: [
        { name: "email", type: "text", required: false },
        { name: "name", type: "text", required: false },
        { name: "pageToken", type: "text", required: false },
      ],
    },
    "company.list": {
      writes: false,
      fields: [
        { name: "pageToken", type: "text", required: false },
        { name: "limit", type: "number", required: false },
      ],
    },
    "deal.list": {
      writes: false,
      fields: [
        { name: "stage", type: "text", required: false },
        { name: "pageToken", type: "text", required: false },
      ],
    },
  };
}

function emailActions() {
  return {
    "email.list": {
      writes: false,
      fields: [
        { name: "sender", type: "text", required: false },
        { name: "subject", type: "text", required: false },
        { name: "unread", type: "boolean", required: false },
        { name: "after", type: "datetime", required: false },
        { name: "before", type: "datetime", required: false },
        { name: "pageToken", type: "text", required: false },
        { name: "limit", type: "number", required: false },
      ],
    },
    "email.get": {
      writes: false,
      fields: [{ name: "messageId", type: "text", required: true }],
    },
    "email.send": {
      writes: true,
      fields: [
        { name: "to", type: "list", required: true },
        { name: "subject", type: "text", required: true },
        { name: "text", type: "longtext", required: true },
        { name: "cc", type: "list", required: false },
        { name: "bcc", type: "list", required: false },
      ],
    },
    "email.reply": {
      writes: true,
      fields: [
        { name: "messageId", type: "text", required: true },
        { name: "text", type: "longtext", required: true },
        { name: "replyAll", type: "boolean", required: false },
      ],
    },
    "email.listNew": {
      writes: false,
      fields: [
        { name: "cursor", type: "text", required: false },
        { name: "pageToken", type: "text", required: false },
      ],
    },
  };
}

const TOOLS = [
  "slack",
  "gmail",
  "outlook",
  "hubspot",
  "salesforce",
  "gcalendar",
  "gdrive",
  "whatsapp",
  "teams",
  "jira",
  "anthropic",
  "openai",
  "gemini",
];

beforeEach(() => {
  resetSampleState();
});

describe("sampleApi.tools", () => {
  it("returns every sample connector", async () => {
    const data = await sampleApi.tools();
    expect(data.tools.map((t) => t.id).sort()).toEqual([...TOOLS].sort());
    const whatsapp = data.tools.find((t) => t.id === "whatsapp");
    expect(whatsapp).toMatchObject({ name: "WhatsApp", kind: "messaging" });
  });

  it("matches allow-list action names, fields, and enabled:true", async () => {
    const data = await sampleApi.tools();
    for (const tool of data.tools) {
      const expected = ALLOWED[tool.id];
      expect(expected, `unexpected tool ${tool.id}`).toBeTruthy();
      const byName = Object.fromEntries(tool.actions.map((a) => [a.name, a]));
      for (const [name, spec] of Object.entries(expected)) {
        const action = byName[name];
        expect(action, `${tool.id}.${name} missing`).toBeTruthy();
        expect(action.writes).toBe(spec.writes);
        expect(action.enabled).toBe(true);
        expect(action.fields).toEqual(spec.fields);
      }
      expect(tool.actions.map((a) => a.name).sort()).toEqual(
        Object.keys(expected).sort(),
      );
    }
  });
});

describe("sampleApi connections and actions", () => {
  it("connect(slack) then connections() includes a connected Slack account", async () => {
    const connected = await sampleApi.connect("slack");
    expect(connected.connection).toMatchObject({
      connector: "slack",
      status: "connected",
    });
    const { connections } = await sampleApi.connections();
    expect(
      connections.some(
        (c) => c.connector === "slack" && c.status === "connected",
      ),
    ).toBe(true);
  });

  it("runAction on an action not in the table throws ACTION_NOT_ALLOWED", async () => {
    const { connection } = await sampleApi.connect("slack");
    await expect(
      sampleApi.runAction(connection.id, "channel.watch", {}),
    ).rejects.toMatchObject({
      code: "ACTION_NOT_ALLOWED",
    });
    await expect(
      sampleApi.runAction(connection.id, "channel.watch", {}),
    ).rejects.toBeInstanceOf(ApiError);
  });

  it("result keys are snake_case as in the allow-list table", async () => {
    const { connection } = await sampleApi.connect("slack");
    const { result: channels } = await sampleApi.runAction(
      connection.id,
      "channel.list",
      {},
    );
    expect(channels).toHaveProperty("channels");
    expect(channels).toHaveProperty("next_page_token");

    const { result: sent } = await sampleApi.runAction(
      connection.id,
      "message.send",
      { target: "C_SAMPLE", text: "hello" },
      "idem-sample-1",
    );
    expect(sent).toEqual(
      expect.objectContaining({
        message_id: expect.any(String),
        channel_id: expect.any(String),
        sent_at: expect.any(String),
      }),
    );

    const { connection: hs } = await sampleApi.connect("hubspot");
    const { result: contacts } = await sampleApi.runAction(
      hs.id,
      "contact.list",
      {},
    );
    expect(contacts.items[0]).toEqual(
      expect.objectContaining({
        company_id: expect.anything(),
        updated_at: expect.any(String),
      }),
    );

    const { connection: gmail } = await sampleApi.connect("gmail");
    const { result: mail } = await sampleApi.runAction(
      gmail.id,
      "email.list",
      {},
    );
    expect(mail.items[0]).toEqual(
      expect.objectContaining({
        thread_id: expect.any(String),
        received_at: expect.any(String),
      }),
    );

    const { connection: cal } = await sampleApi.connect("gcalendar");
    const { result: events } = await sampleApi.runAction(
      cal.id,
      "calendar.listEvents",
      {},
    );
    expect(events.items[0]).toEqual(
      expect.objectContaining({
        calendar_id: expect.any(String),
        start_at: expect.any(String),
        end_at: expect.any(String),
        all_day: expect.any(Boolean),
        updated_at: expect.any(String),
      }),
    );

    const { connection: drive } = await sampleApi.connect("gdrive");
    const { result: files } = await sampleApi.runAction(
      drive.id,
      "drive.list",
      {},
    );
    expect(files.items[0]).toEqual(
      expect.objectContaining({
        mime_type: expect.any(String),
        parent_id: expect.anything(),
        modified_at: expect.any(String),
        web_url: expect.any(String),
      }),
    );

    const { connection: whatsapp } = await sampleApi.connect("whatsapp");
    const { result: waSent } = await sampleApi.runAction(
      whatsapp.id,
      "message.send",
      { to: "919800000000", text: "hello" },
    );
    expect(waSent).toEqual({
      messageId: "FAKE-000000000001",
      to: "919800000000",
      sentAt: "2026-01-15T12:00:00.000Z",
    });
    expect(JSON.stringify(waSent)).not.toContain("hello");
  });
});
