const f = (name, type, required = false) => ({ name, type, required });

function crmActions() {
  return {
    "contact.list": {
      writes: false,
      fields: [f("pageToken", "text"), f("limit", "number")],
    },
    "contact.get": {
      writes: false,
      fields: [f("contactId", "text", true)],
    },
    "contact.search": {
      writes: false,
      fields: [f("email", "text"), f("name", "text"), f("pageToken", "text")],
    },
    "company.list": {
      writes: false,
      fields: [f("pageToken", "text"), f("limit", "number")],
    },
    "deal.list": {
      writes: false,
      fields: [f("stage", "text"), f("pageToken", "text")],
    },
  };
}

function emailActions() {
  return {
    "email.list": {
      writes: false,
      fields: [
        f("sender", "text"),
        f("subject", "text"),
        f("unread", "boolean"),
        f("after", "datetime"),
        f("before", "datetime"),
        f("pageToken", "text"),
        f("limit", "number"),
      ],
    },
    "email.get": {
      writes: false,
      fields: [f("messageId", "text", true)],
    },
    "email.send": {
      writes: true,
      fields: [
        f("to", "list", true),
        f("subject", "text", true),
        f("text", "longtext", true),
        f("cc", "list"),
        f("bcc", "list"),
      ],
    },
    "email.reply": {
      writes: true,
      fields: [
        f("messageId", "text", true),
        f("text", "longtext", true),
        f("replyAll", "boolean"),
      ],
    },
    "email.listNew": {
      writes: false,
      fields: [f("cursor", "text"), f("pageToken", "text")],
    },
  };
}

/** Allow list: connector → action → { writes, fields }. */
export const ALLOWED_ACTIONS = {
  // Connect only: no actions from Bridge yet.
  teams: {},
  jira: {},
  slack: {
    "channel.list": {
      writes: false,
      fields: [f("pageToken", "text"), f("limit", "number")],
    },
    "user.findByEmail": {
      writes: false,
      fields: [f("email", "text", true)],
    },
    "message.send": {
      writes: true,
      fields: [f("target", "text", true), f("text", "longtext", true)],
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
        f("calendarId", "text"),
        f("after", "datetime"),
        f("before", "datetime"),
        f("query", "text"),
        f("pageToken", "text"),
        f("limit", "number"),
      ],
    },
    "calendar.getEvent": {
      writes: false,
      fields: [f("eventId", "text", true), f("calendarId", "text")],
    },
    "calendar.createEvent": {
      writes: true,
      fields: [
        f("title", "text", true),
        f("startAt", "datetime", true),
        f("endAt", "datetime", true),
        f("description", "longtext"),
        f("location", "text"),
        f("allDay", "boolean"),
        f("attendees", "list"),
        f("calendarId", "text"),
      ],
    },
    "calendar.updateEvent": {
      writes: true,
      fields: [
        f("eventId", "text", true),
        f("title", "text", true),
        f("startAt", "datetime", true),
        f("endAt", "datetime", true),
        f("description", "longtext"),
        f("location", "text"),
        f("allDay", "boolean"),
        f("attendees", "list"),
        f("calendarId", "text"),
      ],
    },
    "calendar.cancelEvent": {
      writes: true,
      fields: [f("eventId", "text", true), f("calendarId", "text")],
    },
  },
  gdrive: {
    "drive.list": {
      writes: false,
      fields: [f("pageToken", "text"), f("limit", "number"), f("query", "text")],
    },
    "drive.get": {
      writes: false,
      fields: [f("fileId", "text", true)],
    },
    "drive.download": {
      writes: false,
      fields: [f("fileId", "text", true)],
    },
    "drive.upload": {
      writes: true,
      fields: [
        f("name", "text", true),
        f("mimeType", "text", true),
        f("contentBase64", "file", true),
        f("parentId", "text"),
      ],
    },
    "drive.delete": {
      writes: true,
      fields: [f("fileId", "text", true)],
    },
  },
  whatsapp: {
    "message.send": {
      writes: true,
      fields: [f("to", "text", true), f("text", "longtext", true)],
    },
    "media.get": {
      writes: false,
      fields: [f("mediaId", "text", true)],
    },
  },
};

export const TOOL_META = {
  slack: { name: "Slack", kind: "chat" },
  gmail: { name: "Gmail", kind: "email" },
  outlook: { name: "Outlook", kind: "email" },
  hubspot: { name: "HubSpot", kind: "crm" },
  salesforce: { name: "Salesforce", kind: "crm" },
  gcalendar: { name: "Google Calendar", kind: "calendar" },
  gdrive: { name: "Google Drive", kind: "files" },
  teams: { name: "Microsoft Teams", kind: "chat" },
  jira: { name: "Jira", kind: "issues" },
  whatsapp: { name: "WhatsApp", kind: "messaging" },
};

export function isActionAllowed(connector, action) {
  return Boolean(ALLOWED_ACTIONS[connector]?.[action]);
}

export function getAllowedAction(connector, action) {
  return ALLOWED_ACTIONS[connector]?.[action] || null;
}

/**
 * Merge Connector Service catalog with the allow list.
 * Unknown catalog actions → enabled:false. Unknown connectors still appear.
 */
export function mergeCatalogWithAllowList(connectors) {
  const list = Array.isArray(connectors) ? connectors : [];
  const mode = list.some((c) => c.auth === "fake") ? "fake" : "live";

  const tools = list.map((connector) => {
    const id = connector.id;
    const meta = TOOL_META[id] || {
      name: id,
      kind: connector.type || "unknown",
    };
    const allowed = ALLOWED_ACTIONS[id] || {};
    const catalogActions = Array.isArray(connector.actions)
      ? connector.actions
      : [];
    const names = new Set([
      ...catalogActions.map((a) => a.name),
      ...Object.keys(allowed),
    ]);

    const actions = [...names].map((name) => {
      const fromAllow = allowed[name];
      if (fromAllow) {
        return {
          name,
          writes: Boolean(fromAllow.writes),
          enabled: true,
          fields: fromAllow.fields.map((field) => ({ ...field })),
        };
      }
      const fromCat = catalogActions.find((a) => a.name === name);
      return {
        name,
        writes: Boolean(fromCat?.writes),
        enabled: false,
        fields: (fromCat?.required || []).map((fieldName) => ({
          name: fieldName,
          type: "text",
          required: true,
        })),
      };
    });

    return {
      id,
      name: meta.name,
      kind: meta.kind,
      auth: connector.auth,
      available: true,
      actions,
    };
  });

  return { mode, tools };
}
