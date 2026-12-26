import { ApiError } from "./errors.js";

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

/** Allow list mirrored for sample tools and runAction checks. */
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
  anthropic: modelActions(),
  openai: modelActions(),
  gemini: modelActions(),
};

/** What a language model connector offers: used by the AI agent step. */
function modelActions() {
  return {
    "model.list": { writes: false, fields: [] },
    "chat.complete": {
      writes: false,
      fields: [
        f("model", "text", true),
        { name: "messages", type: "list", required: true, of: { type: "object" } },
        f("system", "longtext"),
        { name: "tools", type: "list", required: false, of: { type: "object" } },
        f("maxTokens", "number"),
        f("temperature", "number"),
      ],
    },
  };
}

const TOOL_META = {
  slack: { name: "Slack", kind: "chat" },
  gmail: { name: "Gmail", kind: "email" },
  outlook: { name: "Outlook", kind: "email" },
  hubspot: { name: "HubSpot", kind: "crm" },
  salesforce: { name: "Salesforce", kind: "crm" },
  gcalendar: { name: "Google Calendar", kind: "calendar" },
  gdrive: { name: "Google Drive", kind: "files" },
  whatsapp: { name: "WhatsApp", kind: "messaging" },
  teams: { name: "Microsoft Teams", kind: "chat" },
  jira: { name: "Jira", kind: "issues" },
  anthropic: { name: "Anthropic", kind: "llm" },
  openai: { name: "OpenAI", kind: "llm" },
  gemini: { name: "Google Gemini", kind: "llm" },
};

let currentUser = null;
let connections = [];
let connectionSeq = 0;
let events = [];
let apiKeys = [];
let apiKeySeq = 0;
let flows = [];
let flowSeq = 0;
let runs = {};
let blocks = null; // seeded on first read, like the server

/** A small copy of the server's built-in blocks, enough for the UI. */
function sampleBuiltinBlocks() {
  const b = (key, executor, label, description, icon, color, order, extra = {}) => ({
    key,
    executor,
    label,
    description,
    icon,
    color,
    order,
    enabled: true,
    builtin: true,
    connector: null,
    skill: null,
    fields: [],
    ...extra,
  });
  return [
    b("trigger", "trigger", "New email", "Starts the workflow each time a new email arrives.", "mail", "blue", 0),
    b("condition", "condition", "Condition", "Check the email for a keyword", "branch", "violet", 10, {
      fields: [
        { name: "field", label: "Field to check", help: null, default: "{{trigger.subject}} {{trigger.text}}", hidden: false, required: false },
        { name: "operator", label: "Operator", help: null, default: "contains", hidden: false, required: false },
        { name: "value", label: "Value (keyword)", help: "Not case-sensitive.", default: null, hidden: false, required: false },
      ],
    }),
    b("agent", "agent", "AI agent", "A model reads, decides and can use your apps", "sparkle", "indigo", 50, {
      fields: [
        { name: "system", label: "Instructions", help: null, default: null, hidden: false, required: false },
        { name: "prompt", label: "Task", help: null, default: "Read this email and decide what to do.\n\n{{trigger.text}}", hidden: false, required: false },
        { name: "outputFields", label: "Answer fields", help: null, default: null, hidden: false, required: false },
        { name: "maxTurns", label: "Most turns", help: null, default: "6", hidden: false, required: false },
      ],
    }),
    b("end", "end", "End", "Finish the run with a result", "flag", "gray", 90, {
      fields: [{ name: "result", label: "Result message", help: null, default: null, hidden: false, required: false }],
    }),
  ];
}

let providerSettings = {}; // connector → admin's edits, like provider_settings

const SAMPLE_PROVIDER_LOOK = {
  gmail: ["Gmail", "Send, reply to and read email", "rose", 10],
  outlook: ["Outlook", "Send, reply to and read email", "blue", 20],
  slack: ["Slack", "Post messages and find people", "violet", 30],
  whatsapp: ["WhatsApp", "Send messages", "green", 50],
  hubspot: ["HubSpot", "Look up contacts, companies and deals", "amber", 70],
  salesforce: ["Salesforce", "Look up contacts, companies and deals", "teal", 80],
  gcalendar: ["Google Calendar", "Create and manage events", "blue", 90],
  gdrive: ["Google Drive", "List, upload and download files", "green", 100],
  anthropic: ["Anthropic", "Claude models", "amber", 200],
  openai: ["OpenAI", "GPT models", "teal", 210],
  gemini: ["Google Gemini", "Gemini models", "blue", 220],
};
const SAMPLE_OPERATION_LABELS = {
  "email.send": ["Send an email", "Write and send a new email"],
  "email.reply": ["Reply to an email", "Reply in the same thread"],
  "email.get": ["Get an email", "Read one email by its id"],
  "email.list": ["Search emails", "Find emails by sender, subject or date"],
  "email.listNew": ["List new emails", "Emails that arrived since last time"],
  "message.send": ["Send a message", "Post a message to a channel or person"],
  "channel.list": ["List channels", "The channels this account can see"],
};

/** Apps and operations as the server builds them, from the sample allow list. */
function sampleProviders() {
  const out = [];
  for (const [id, actions] of Object.entries(ALLOWED_ACTIONS)) {
    const skills = Object.keys(actions);
    if (!skills.length) continue;
    const look = SAMPLE_PROVIDER_LOOK[id] ?? [id, "", "gray", 100];
    const setting = providerSettings[id] ?? {};
    const opSettings = Object.fromEntries((setting.operations ?? []).map((o) => [o.skill, o]));
    out.push({
      id,
      kind: TOOL_META[id]?.kind ?? null,
      label: setting.label || look[0],
      description: setting.description ?? look[1],
      color: setting.color || look[2],
      order: setting.order ?? look[3],
      enabled: setting.enabled !== false,
      operations: skills.map((skill, order) => {
        const o = opSettings[skill] ?? {};
        const [resource, verb] = skill.split(".");
        return {
          skill,
          label: o.label || SAMPLE_OPERATION_LABELS[skill]?.[0] || `${verb} ${resource}`,
          description: o.description ?? SAMPLE_OPERATION_LABELS[skill]?.[1] ?? "",
          group: resource[0].toUpperCase() + resource.slice(1),
          writes: actions[skill].writes,
          enabled: o.enabled !== false,
          order,
          fields: o.fields ?? [],
        };
      }),
    });
  }
  return out.sort((a, b) => a.order - b.order);
}

function sampleBlocks() {
  if (!blocks) blocks = sampleBuiltinBlocks();
  return [...blocks].sort((a, b) => a.order - b.order || a.label.localeCompare(b.label));
}

function blockNotFound() {
  return new ApiError("NOT_FOUND", "Block not found", { retryable: false, status: 404 });
}
let runSeq = 0;
const realConnectionIds = new Set();

/** Test hook: make runs through this sample connection need confirmation. */
export function markSampleConnectionReal(id) {
  realConnectionIds.add(id);
}

const SAMPLE_NODE_TYPES = [
  {
    type: "trigger",
    label: "Trigger: new email",
    configSchema: {
      fields: [{ name: "source", type: "select", options: ["email", "manual"], required: true }],
    },
  },
  {
    type: "condition",
    label: "Condition (keyword)",
    configSchema: {
      fields: [
        { name: "field", type: "text", required: true },
        {
          name: "operator",
          type: "select",
          options: ["contains", "not contains", "equals"],
          required: true,
        },
        { name: "value", type: "text", required: true },
      ],
    },
  },
  {
    type: "action",
    label: "Action",
    configSchema: {
      fields: [
        { name: "connectionId", type: "text", required: true },
        { name: "skill", type: "text", required: true },
        { name: "fields", type: "fields" },
      ],
    },
  },
  {
    type: "agent",
    label: "AI agent",
    configSchema: {
      fields: [
        { name: "connectionId", type: "text", required: true },
        { name: "model", type: "text", required: true },
        { name: "system", type: "longtext" },
        { name: "prompt", type: "longtext", required: true },
        { name: "tools", type: "tools" },
        { name: "outputFields", type: "list" },
        { name: "maxTurns", type: "number" },
        { name: "temperature", type: "number" },
      ],
    },
  },
  {
    type: "end",
    label: "End",
    configSchema: { fields: [{ name: "result", type: "longtext" }] },
  },
];

/** A small copy of the server's template, enough for UI tests. */
function sampleTemplateFlow() {
  return {
    nodes: [
      { id: "trigger", type: "trigger", name: "New email", config: { source: "email" }, position: { x: 0, y: 100 } },
      {
        id: "cond-price",
        type: "condition",
        name: "Asks about price?",
        config: { field: "{{trigger.subject}} {{trigger.text}}", operator: "contains", value: "price" },
        position: { x: 260, y: 100 },
      },
      {
        id: "reply-price",
        type: "action",
        name: "Reply: pricing",
        config: {
          connectionId: "",
          skill: "email.reply",
          fields: { messageId: "{{trigger.id}}", text: "Thanks for asking about pricing." },
        },
        position: { x: 560, y: 0 },
      },
      { id: "end-price", type: "end", name: "Done: pricing", config: { result: "Pricing reply sent" }, position: { x: 860, y: 0 } },
      { id: "end-other", type: "end", name: "Done: other", config: { result: "No rule matched" }, position: { x: 560, y: 200 } },
    ],
    edges: [
      { from: "trigger", to: "cond-price" },
      { from: "cond-price", branch: "true", to: "reply-price" },
      { from: "cond-price", branch: "false", to: "end-other" },
      { from: "reply-price", to: "end-price" },
    ],
  };
}

/** Small copies of the server's templates, enough for UI tests. */
const SAMPLE_TEMPLATES = {
  "email-triage-keywords": {
    name: "Email triage (keywords)",
    description:
      "Reply to pricing questions and complaints with a canned answer; leave everything else alone.",
    flow: sampleTemplateFlow,
  },
  "auto-acknowledge": {
    name: "Acknowledge every email",
    description: 'Send a short "we got your message" reply to each new email.',
    flow: () => ({
      nodes: [
        { id: "trigger", type: "trigger", name: "New email", config: { source: "email" }, position: { x: 0, y: 80 } },
        {
          id: "reply-ack",
          type: "action",
          name: "Reply: received",
          config: {
            connectionId: "",
            skill: "email.reply",
            fields: { messageId: "{{trigger.id}}", text: "Thanks for your email." },
          },
          position: { x: 260, y: 80 },
        },
        { id: "end", type: "end", name: "Done", config: { result: "Acknowledgement sent" }, position: { x: 520, y: 80 } },
      ],
      edges: [
        { from: "trigger", to: "reply-ack" },
        { from: "reply-ack", to: "end" },
      ],
    }),
  },
  blank: {
    name: "Untitled workflow",
    description: "Start from the trigger and add the steps yourself.",
    flow: () => ({ nodes: [], edges: [] }),
  },
};

function flowNotFound() {
  return new ApiError("NOT_FOUND", "Not found", { retryable: false, status: 404 });
}

export function resetSampleState() {
  blocks = null;
  providerSettings = {};
  currentUser = null;
  connections = [];
  connectionSeq = 0;
  events = [];
  apiKeys = [];
  apiKeySeq = 0;
  flows = [];
  flowSeq = 0;
  runs = {};
  runSeq = 0;
  realConnectionIds.clear();
}

function requireUser() {
  if (!currentUser) {
    throw new ApiError("UNAUTHORIZED", "Not signed in", {
      retryable: false,
      status: 401,
    });
  }
  return currentUser;
}

function publicConnection(c) {
  return {
    id: c.id,
    connector: c.connector,
    status: c.status,
    accountLabel: c.accountLabel,
    createdAt: c.createdAt,
  };
}

function findConnection(id) {
  const c = connections.find((x) => x.id === id && x.status !== "disconnected");
  if (!c) {
    throw new ApiError("NOT_FOUND", "Connection not found", {
      retryable: false,
      status: 404,
    });
  }
  return c;
}

function sampleResult(connector, action, payload) {
  switch (action) {
    case "model.list":
      return [
        { id: `${connector}-sample-large`, label: "Sample large" },
        { id: `${connector}-sample-small`, label: "Sample small" },
      ];
    case "chat.complete":
      return { text: "Sample answer", tool_calls: [], stop_reason: "end", model: payload.model, usage: { input_tokens: 1, output_tokens: 1 } };
    case "channel.list":
      return {
        channels: [
          { id: "C_GENERAL", name: "general" },
          { id: "C_RANDOM", name: "random" },
        ],
        next_page_token: null,
      };
    case "user.findByEmail":
      return {
        id: "U_SAMPLE",
        name: "Sample User",
        email: payload.email || "sample.user@example.com",
      };
    case "message.send":
      if (connector === "whatsapp") {
        return {
          messageId: "FAKE-000000000001",
          to: payload.to || "919800000000",
          sentAt: "2026-01-15T12:00:00.000Z",
        };
      }
      return {
        message_id: "msg_sample_1",
        channel_id: payload.target || "C_GENERAL",
        sent_at: "2026-01-15T12:00:00.000Z",
      };
    case "media.get":
      return {
        mimeType: "image/png",
        filename: "photo.png",
        contentBase64:
          "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
      };
    case "contact.list":
    case "contact.search":
      return {
        items: [
          {
            id: "ct_1",
            name: "Ada Example",
            email: "ada@example.com",
            phone: "+1-555-0100",
            company_id: "co_1",
            updated_at: "2026-01-10T09:00:00.000Z",
          },
        ],
        next_page_token: null,
      };
    case "contact.get":
      return {
        id: payload.contactId || "ct_1",
        name: "Ada Example",
        email: "ada@example.com",
        phone: "+1-555-0100",
        company_id: "co_1",
        updated_at: "2026-01-10T09:00:00.000Z",
      };
    case "company.list":
      return {
        items: [
          {
            id: "co_1",
            name: "Example Corp",
            domain: "example.com",
            industry: "Software",
          },
        ],
        next_page_token: null,
      };
    case "deal.list":
      return {
        items: [
          {
            id: "deal_1",
            name: "Sample Deal",
            stage: "qualified",
            amount: "1000",
            currency: "USD",
            close_date: "2026-03-01",
            contact_id: "ct_1",
            company_id: "co_1",
          },
        ],
        next_page_token: null,
      };
    case "email.list":
      return {
        items: [
          {
            id: "em_1",
            thread_id: "th_1",
            sender: "noreply@example.com",
            to: ["you@example.com"],
            subject: "Welcome",
            received_at: "2026-01-12T08:30:00.000Z",
            unread: true,
            text: "Hello from sample mail",
            cc: [],
            attachments: [],
          },
        ],
        next_page_token: null,
      };
    case "email.get":
      return {
        id: payload.messageId || "em_1",
        thread_id: "th_1",
        sender: "noreply@example.com",
        to: ["you@example.com"],
        subject: "Welcome",
        received_at: "2026-01-12T08:30:00.000Z",
        unread: false,
        text: "Hello from sample mail",
        cc: [],
        attachments: [],
      };
    case "email.send":
    case "email.reply":
      return {
        message_id: "em_sent_1",
        thread_id: "th_1",
        sent_at: "2026-01-15T12:05:00.000Z",
      };
    case "email.listNew":
      return {
        messages: [],
        deleted_ids: [],
        next_page_token: null,
        next_cursor: "cursor_sample",
      };
    case "calendar.listCalendars":
      return {
        calendars: [{ id: "cal_primary", name: "Primary", primary: true }],
      };
    case "calendar.listEvents":
      return {
        items: [
          {
            id: "evt_1",
            calendar_id: "cal_primary",
            title: "Sample Meeting",
            description: "Discuss sample data",
            location: "Example Room",
            start_at: "2026-02-01T10:00:00.000Z",
            end_at: "2026-02-01T11:00:00.000Z",
            all_day: false,
            attendees: ["ada@example.com"],
            status: "confirmed",
            updated_at: "2026-01-20T12:00:00.000Z",
          },
        ],
        next_page_token: null,
      };
    case "calendar.getEvent":
    case "calendar.createEvent":
    case "calendar.updateEvent":
      return {
        id: payload.eventId || "evt_1",
        calendar_id: payload.calendarId || "cal_primary",
        title: payload.title || "Sample Meeting",
        description: payload.description || "",
        location: payload.location || "",
        start_at: payload.startAt || "2026-02-01T10:00:00.000Z",
        end_at: payload.endAt || "2026-02-01T11:00:00.000Z",
        all_day: Boolean(payload.allDay),
        attendees: payload.attendees || [],
        status: "confirmed",
        updated_at: "2026-01-20T12:00:00.000Z",
      };
    case "calendar.cancelEvent":
      return { cancelled: true };
    case "drive.list":
      return {
        items: [
          {
            id: "file_1",
            name: "sample.txt",
            mime_type: "text/plain",
            size: 12,
            parent_id: "root",
            modified_at: "2026-01-18T14:00:00.000Z",
            web_url: "https://example.com/files/sample.txt",
          },
        ],
        next_page_token: null,
      };
    case "drive.get":
      return {
        id: payload.fileId || "file_1",
        name: "sample.txt",
        mime_type: "text/plain",
        size: 12,
        parent_id: "root",
        modified_at: "2026-01-18T14:00:00.000Z",
        web_url: "https://example.com/files/sample.txt",
      };
    case "drive.download":
      return {
        id: payload.fileId || "file_1",
        name: "sample.txt",
        mime_type: "text/plain",
        contentBase64: "c2FtcGxl",
      };
    case "drive.upload":
      return {
        id: "file_uploaded",
        name: payload.name || "upload.bin",
        mime_type: payload.mimeType || "application/octet-stream",
        size: 4,
        parent_id: payload.parentId || "root",
        modified_at: "2026-01-19T10:00:00.000Z",
        web_url: "https://example.com/files/upload.bin",
      };
    case "drive.delete":
      return { deleted: true };
    default:
      throw new ApiError("ACTION_NOT_ALLOWED", "Action not allowed", {
        retryable: false,
        status: 403,
      });
  }
}

export const sampleApi = {
  async register(email, password, role = "client_admin") {
    currentUser = {
      id: "user_sample_1",
      email,
      role: role === "super_admin" ? "super_admin" : "client_admin",
    };
    return { user: { ...currentUser } };
  },

  async login(email, _password) {
    currentUser = {
      id: "user_sample_1",
      email,
      role: "client_admin",
    };
    return { user: { ...currentUser } };
  },

  async logout() {
    currentUser = null;
    return {};
  },

  async me() {
    const user = requireUser();
    return { user: { ...user } };
  },

  async tools() {
    const tools = Object.keys(ALLOWED_ACTIONS).map((id) => {
      const meta = TOOL_META[id];
      const actions = Object.entries(ALLOWED_ACTIONS[id]).map(
        ([name, spec]) => ({
          name,
          writes: spec.writes,
          enabled: true,
          fields: spec.fields.map((field) => ({ ...field })),
        }),
      );
      return {
        id,
        name: meta.name,
        kind: meta.kind,
        available: true,
        actions,
      };
    });
    return { mode: "fake", tools };
  },

  async connections() {
    return {
      connections: connections
        .filter((c) => c.status !== "disconnected")
        .map(publicConnection),
    };
  },

  async connect(connector, extra = {}) {
    if (!ALLOWED_ACTIONS[connector]) {
      throw new ApiError("NOT_FOUND", "Unknown connector", {
        retryable: false,
        status: 404,
      });
    }
    connectionSeq += 1;
    const connection = {
      id: `conn_${connector}_${connectionSeq}`,
      connector,
      status: "connected",
      accountLabel:
        TOOL_META[connector].kind === "llm" && extra.apiKey
          ? `${TOOL_META[connector].name} key …${String(extra.apiKey).slice(-4)}`
          : `Sample ${TOOL_META[connector].name} (example.com)`,
      createdAt: new Date().toISOString(),
    };
    connections.push(connection);
    return { connection: publicConnection(connection) };
  },

  async disconnect(id) {
    const c = connections.find((x) => x.id === id);
    if (!c) {
      throw new ApiError("NOT_FOUND", "Connection not found", {
        retryable: false,
        status: 404,
      });
    }
    c.status = "disconnected";
    return { revoked: true };
  },

  async runAction(id, action, payload = {}, _idempotencyKey) {
    const connection = findConnection(id);
    const allowed = ALLOWED_ACTIONS[connection.connector]?.[action];
    if (!allowed) {
      throw new ApiError("ACTION_NOT_ALLOWED", "Action not allowed", {
        retryable: false,
        status: 403,
      });
    }
    return { result: sampleResult(connection.connector, action, payload || {}) };
  },

  async events({ before, limit } = {}) {
    let list = [...events].sort(
      (a, b) => new Date(b.createdAt) - new Date(a.createdAt),
    );
    if (before) {
      const t = new Date(before).getTime();
      list = list.filter((e) => new Date(e.createdAt).getTime() < t);
    }
    const capped = Math.min(Math.max(limit || 20, 1), 100);
    const page = list.slice(0, capped);
    const nextBefore =
      page.length === capped ? page[page.length - 1].createdAt : null;
    return { events: page, nextBefore };
  },

  async nodeTypes() {
    requireUser();
    return {
      nodeTypes: SAMPLE_NODE_TYPES,
      actions: ALLOWED_ACTIONS,
      blocks: structuredClone(sampleBlocks()),
      providers: sampleProviders(),
      triggers: [
        {
          source: "email",
          label: "New email",
          type: "EmailMessage",
          connectors: ["gmail", "outlook"],
          fields: ["id", "sender", "subject", "text"],
        },
        { source: "manual", label: "Run manually", type: null, connectors: [], fields: [] },
      ],
    };
  },

  async updateProvider(id, body) {
    requireUser();
    providerSettings[id] = structuredClone(body);
    return { provider: sampleProviders().find((p) => p.id === id) ?? null };
  },

  async resetProvider(id) {
    requireUser();
    delete providerSettings[id];
    return { provider: sampleProviders().find((p) => p.id === id) ?? null };
  },

  async blocks() {
    requireUser();
    return {
      blocks: structuredClone(sampleBlocks()),
      providers: sampleProviders(),
      icons: ["mail", "branch", "send", "flag", "reply", "chat", "ticket", "calendar", "file", "user", "bolt", "globe", "tag", "bell"],
      colors: ["blue", "violet", "green", "gray", "amber", "rose", "teal", "indigo"],
      executors: ["condition", "end"],
    };
  },

  async createBlock(body) {
    requireUser();
    sampleBlocks();
    if (blocks.some((b) => b.key === body.key)) {
      throw new ApiError("CONFLICT", `A block with key "${body.key}" already exists`, { retryable: false, status: 409 });
    }
    const block = { enabled: true, connector: null, skill: null, fields: [], order: 100, ...structuredClone(body), builtin: false };
    blocks.push(block);
    return { block: structuredClone(block) };
  },

  async updateBlock(key, body) {
    requireUser();
    sampleBlocks();
    const block = blocks.find((b) => b.key === key);
    if (!block) throw blockNotFound();
    Object.assign(block, structuredClone(body), { key: block.key, executor: block.executor, builtin: block.builtin });
    return { block: structuredClone(block) };
  },

  async resetBlock(key) {
    requireUser();
    sampleBlocks();
    const original = sampleBuiltinBlocks().find((b) => b.key === key);
    if (!original) throw new ApiError("INVALID_INPUT", "Only a built-in block can be reset", { retryable: false, status: 400 });
    blocks = blocks.map((b) => (b.key === key ? original : b));
    return { block: structuredClone(original) };
  },

  async deleteBlock(key) {
    requireUser();
    sampleBlocks();
    const block = blocks.find((b) => b.key === key);
    if (!block) throw blockNotFound();
    if (block.builtin) {
      throw new ApiError("INVALID_INPUT", "A built-in block cannot be deleted; disable it instead", { retryable: false, status: 400 });
    }
    blocks = blocks.filter((b) => b.key !== key);
    return { deleted: true };
  },

  async flowTemplates() {
    requireUser();
    return {
      templates: Object.entries(SAMPLE_TEMPLATES).map(([id, t]) => ({
        id,
        name: t.name,
        description: t.description,
        nodeCount: t.flow().nodes.length,
      })),
    };
  },

  async listFlows() {
    requireUser();
    return {
      flows: [...flows]
        .sort((a, b) => (a.updatedAt < b.updatedAt ? 1 : -1))
        .map((f) => ({
          id: f.id,
          name: f.name,
          nodeCount: f.nodes.length,
          actionCount: f.nodes.filter((n) => n.type === "action").length,
          runCount: f.runCount ?? 0,
          lastRun: f.lastRun ?? null,
          createdAt: f.createdAt,
          updatedAt: f.updatedAt,
        })),
    };
  },

  async getFlow(id) {
    requireUser();
    const flow = flows.find((f) => f.id === id);
    if (!flow) throw flowNotFound();
    return { flow: structuredClone(flow) };
  },

  async createFlow(body) {
    requireUser();
    flowSeq += 1;
    let base;
    if (body?.templateId !== undefined) {
      const template = SAMPLE_TEMPLATES[body.templateId];
      if (!template) {
        throw new ApiError("INVALID_INPUT", "Unknown template", { retryable: false, status: 400 });
      }
      base = { name: body?.name?.trim() || template.name, ...template.flow() };
    } else {
      base = { name: body?.name || "Untitled workflow", nodes: body?.nodes || [], edges: body?.edges || [] };
    }
    const now = new Date().toISOString();
    const flow = { id: `flow_${flowSeq}`, ...structuredClone(base), createdAt: now, updatedAt: now };
    flows.push(flow);
    return { flow: structuredClone(flow) };
  },

  async updateFlow(id, body) {
    requireUser();
    const flow = flows.find((f) => f.id === id);
    if (!flow) throw flowNotFound();
    flow.name = body?.name || flow.name;
    flow.nodes = structuredClone(body?.nodes ?? flow.nodes);
    flow.edges = structuredClone(body?.edges ?? flow.edges);
    flow.updatedAt = new Date().toISOString();
    return { flow: structuredClone(flow) };
  },

  async deleteFlow(id) {
    requireUser();
    const index = flows.findIndex((f) => f.id === id);
    if (index < 0) throw flowNotFound();
    flows.splice(index, 1);
    return { deleted: true };
  },

  /** Canned run: follows the first "true" path. Not a copy of the server engine. */
  async runFlow(id, { triggerData, confirmRealSend } = {}) {
    requireUser();
    const flow = flows.find((f) => f.id === id);
    if (!flow) throw flowNotFound();
    const real = flow.nodes.some(
      (n) => n.type === "action" && realConnectionIds.has(n.config?.connectionId),
    );
    if (real && confirmRealSend !== true) {
      throw new ApiError(
        "CONFIRMATION_REQUIRED",
        "This flow would send through a real account. Confirm to continue.",
        { retryable: false, status: 409 },
      );
    }
    runSeq += 1;
    const steps = [];
    let node = flow.nodes.find((n) => n.id === "trigger");
    while (node && steps.length < 50) {
      steps.push({
        seq: steps.length + 1,
        nodeId: node.id,
        type: node.type,
        input: node.config,
        output:
          node.type === "trigger"
            ? triggerData
            : node.type === "agent"
              ? {
                  text: "Sample answer",
                  ...Object.fromEntries((node.config?.outputFields ?? []).map((k) => [k, "sample"])),
                  toolCalls: [],
                  turns: 1,
                }
              : { sample: true },
        branch: node.type === "condition" ? "true" : null,
        error: null,
        durationMs: 1,
      });
      const branch = node.type === "condition" ? "true" : undefined;
      const edge = flow.edges.find((e) => e.from === node.id && e.branch === branch);
      node = edge ? flow.nodes.find((n) => n.id === edge.to) : null;
    }
    const now = new Date().toISOString();
    const run = {
      id: `run_${runSeq}`,
      flowId: id,
      status: "done",
      triggerData,
      result: "sample",
      error: null,
      startedAt: now,
      finishedAt: now,
    };
    runs[run.id] = { run, steps };
    flow.runCount = (flow.runCount ?? 0) + 1;
    flow.lastRun = { status: run.status, startedAt: run.startedAt };
    return structuredClone({ run, steps });
  },

  async getRun(id) {
    requireUser();
    if (!runs[id]) throw flowNotFound();
    return structuredClone(runs[id]);
  },

  async adminUsage() {
    requireUser();
    // Bridge's own row, from the accounts connected in this sample session.
    const own = (id) => {
      const mine = connections.filter(
        (c) => c.connector === id && c.status !== "disconnected",
      );
      const attention = mine.filter((c) => c.status === "needs_attention").length;
      return mine.length
        ? [
            {
              id: "platform",
              connectedCount: mine.length - attention,
              needsAttentionCount: attention,
            },
          ]
        : [];
    };
    const connectors = Object.keys(TOOL_META).map((id) => ({
      id,
      name: TOOL_META[id].name,
      products: own(id).concat(
        id === "slack"
          ? [
              { id: "memry", connectedCount: 2, needsAttentionCount: 0 },
              { id: "voicelink", connectedCount: 1, needsAttentionCount: 0 },
            ]
          : id === "gmail"
            ? [{ id: "memry", connectedCount: 0, needsAttentionCount: 2 }]
            : [],
      ),
    }));
    return { connectors };
  },

  async adminProducts() {
    requireUser();
    return {
      products: [{ id: "platform" }, { id: "voicelink" }, { id: "memry" }],
    };
  },

  async adminIntegrations() {
    requireUser();
    return {
      integrations: [
        { id: "slack", configured: true },
        { id: "google", configured: true },
        { id: "microsoft", configured: false },
        { id: "hubspot", configured: true },
        { id: "salesforce", configured: false },
        { id: "whatsapp", configured: false },
      ],
    };
  },

  async adminVariables() {
    requireUser();
    return {
      APP_ENV: "development",
      PUBLIC_BASE_URL: "https://example.test",
      USE_FAKE_ADAPTERS: true,
      ALLOWED_RETURN_URLS: ["http://localhost:5174/connected"],
      WEBHOOK_URL_SET: { platform: true, voicelink: false, memry: false },
    };
  },

  async listApiKeys() {
    requireUser();
    return {
      keys: apiKeys.map(({ secret, hash, ...rest }) => ({ ...rest })),
    };
  },

  async createApiKey(name, productId) {
    requireUser();
    apiKeySeq += 1;
    const secret = `sample_secret_${apiKeySeq}`;
    const hash = `sample_hash_${apiKeySeq}`;
    const key = {
      id: `key_${apiKeySeq}`,
      name,
      productId,
      keyPrefix: secret.slice(0, 8),
      createdAt: new Date().toISOString(),
      createdBy: currentUser.id,
    };
    apiKeys.unshift({ ...key, secret, hash });
    return {
      key,
      secret,
      hash,
      productsEntry: `${productId}:${hash}`,
    };
  },

  async deleteApiKey(id) {
    requireUser();
    const before = apiKeys.length;
    apiKeys = apiKeys.filter((k) => k.id !== id);
    if (apiKeys.length === before) {
      throw new ApiError("NOT_FOUND", "API key not found", {
        retryable: false,
        status: 404,
      });
    }
    return { id, deleted: true };
  },
};
