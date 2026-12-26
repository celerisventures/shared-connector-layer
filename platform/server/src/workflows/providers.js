/**
 * Apps and their operations, for the workflow editor's node picker.
 *
 * What exists is the Connector Service's catalog, narrowed by the policy's
 * allow list: an app is a connector, an operation is one of its actions.
 * `provider_settings` in the database names, orders, hides and tunes them.
 * The defaults below are seeded once and never overwritten, so an admin's
 * edits stick; an operation with no setting gets a label made from its name.
 */
import { ProviderSetting } from "../models/ProviderSetting.js";
import { ENABLED_ACTIONS, getAllowedAction } from "../connector/policy.js";
import { cleanFields, COLOR_NAMES } from "./blocks.js";

/** Seed data: how each app and operation reads out of the box. */
export const PROVIDER_DEFAULTS = {
  gmail: { label: "Gmail", description: "Send, reply to and read email", color: "rose", order: 10 },
  outlook: { label: "Outlook", description: "Send, reply to and read email", color: "blue", order: 20 },
  slack: { label: "Slack", description: "Post messages and find people", color: "violet", order: 30 },
  teams: { label: "Microsoft Teams", description: "Post to channels and watch them", color: "indigo", order: 40 },
  whatsapp: { label: "WhatsApp", description: "Send messages", color: "green", order: 50 },
  jira: { label: "Jira", description: "Create, update and search issues", color: "blue", order: 60 },
  hubspot: { label: "HubSpot", description: "Look up contacts, companies and deals", color: "amber", order: 70 },
  salesforce: { label: "Salesforce", description: "Look up contacts, companies and deals", color: "teal", order: 80 },
  gcalendar: { label: "Google Calendar", description: "Create and manage events", color: "blue", order: 90 },
  gdrive: { label: "Google Drive", description: "List, upload and download files", color: "green", order: 100 },
  anthropic: { label: "Anthropic", description: "Claude models", color: "amber", order: 200 },
  openai: { label: "OpenAI", description: "GPT models", color: "teal", order: 210 },
  gemini: { label: "Google Gemini", description: "Gemini models", color: "blue", order: 220 },
};

export const OPERATION_DEFAULTS = {
  "email.send": { label: "Send an email", description: "Write and send a new email" },
  "email.reply": { label: "Reply to an email", description: "Reply in the same thread" },
  "email.get": { label: "Get an email", description: "Read one email by its id" },
  "email.list": { label: "Search emails", description: "Find emails by sender, subject or date" },
  "email.listNew": { label: "List new emails", description: "Emails that arrived since last time" },
  "message.send": { label: "Send a message", description: "Post a message to a channel or person" },
  "channel.list": { label: "List channels", description: "The channels this account can see" },
  "channel.watch": { label: "Watch a channel", description: "Get an event for each new message" },
  "channel.unwatch": { label: "Stop watching a channel", description: "Stop the events for a channel" },
  "channel.watched": { label: "List watched channels", description: "Channels that send events" },
  "user.findByEmail": { label: "Find a user by email", description: "Look up a person's account" },
  "user.search": { label: "Search users", description: "Find people by name" },
  "media.get": { label: "Get media", description: "Download a photo or file from a message" },
  "contact.list": { label: "List contacts", description: "Page through all contacts" },
  "contact.get": { label: "Get a contact", description: "Read one contact by its id" },
  "contact.search": { label: "Search contacts", description: "Find a contact by email or name" },
  "company.list": { label: "List companies", description: "Page through all companies" },
  "deal.list": { label: "List deals", description: "Deals, optionally by stage" },
  "calendar.listCalendars": { label: "List calendars", description: "The calendars this account has" },
  "calendar.listEvents": { label: "List events", description: "Events in a time range" },
  "calendar.getEvent": { label: "Get an event", description: "Read one event by its id" },
  "calendar.createEvent": { label: "Create an event", description: "Add an event and invite people" },
  "calendar.updateEvent": { label: "Update an event", description: "Change an event's time or details" },
  "calendar.cancelEvent": { label: "Cancel an event", description: "Cancel and tell the guests" },
  "drive.list": { label: "List files", description: "Files in a folder or matching a name" },
  "drive.get": { label: "Get file details", description: "Name, size and link of one file" },
  "drive.download": { label: "Download a file", description: "Get a file's contents" },
  "drive.upload": { label: "Upload a file", description: "Add a file to Drive" },
  "drive.delete": { label: "Delete a file", description: "Move a file to the bin" },
  "project.list": { label: "List projects", description: "The projects this account can see" },
  "project.watch": { label: "Watch a project", description: "Get an event for each change" },
  "project.unwatch": { label: "Stop watching a project", description: "Stop the events for a project" },
  "project.watched": { label: "List watched projects", description: "Projects that send events" },
  "issueType.list": { label: "List issue types", description: "Bug, Task, Story… for a project" },
  "issue.search": { label: "Search issues", description: "Find issues with JQL" },
  "issue.get": { label: "Get an issue", description: "Read one issue by its key" },
  "issue.create": { label: "Create an issue", description: "Open a new issue" },
  "issue.update": { label: "Update an issue", description: "Change an issue's fields" },
  "issue.transitions": { label: "List transitions", description: "The moves an issue can make" },
  "issue.transition": { label: "Move an issue", description: "Change an issue's status" },
  "comment.add": { label: "Add a comment", description: "Comment on an issue" },
  "comment.list": { label: "List comments", description: "Comments on an issue" },
  "model.list": { label: "List models", description: "The models this key can use" },
  "chat.complete": { label: "Ask the model", description: "One answer from the model" },
};

function words(camel) {
  return String(camel)
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .toLowerCase();
}

function capital(text) {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

/** "issueType.list" → "Issue type"; groups operations by what they act on. */
export function groupOf(skill) {
  const [resource] = String(skill).split(".");
  return capital(words(resource));
}

/** A readable label for an operation nobody has named: "issue.transition" → "Transition issue". */
export function humanizeSkill(skill) {
  const [resource, verb = ""] = String(skill).split(".");
  if (!verb) return capital(words(resource));
  return capital(`${words(verb)} ${words(resource)}`);
}

/** Adds a setting for any app that has none. Never changes one that exists. */
export async function ensureProviderSettings() {
  const ops = Object.entries(PROVIDER_DEFAULTS).map(([connector, d]) => ({
    updateOne: {
      filter: { connector },
      update: {
        $setOnInsert: {
          connector,
          ...d,
          enabled: true,
          operations: (ENABLED_ACTIONS[connector] ?? []).map((skill) => ({
            skill,
            label: OPERATION_DEFAULTS[skill]?.label ?? null,
            description: OPERATION_DEFAULTS[skill]?.description ?? null,
            enabled: true,
            fields: [],
          })),
        },
      },
      upsert: true,
    },
  }));
  try {
    await ProviderSetting.bulkWrite(ops, { ordered: false });
  } catch (err) {
    if (err?.code !== 11000 && !err?.writeErrors?.every?.((e) => e.code === 11000)) throw err;
  }
}

function plainField(f) {
  return {
    name: f.name,
    label: f.label ?? null,
    help: f.help ?? null,
    default: f.default ?? null,
    hidden: Boolean(f.hidden),
    required: Boolean(f.required),
    ...(f.options?.length ? { options: [...f.options] } : {}),
  };
}

/**
 * Every app Bridge offers, with its operations, merged with the settings.
 *
 * Only what the catalog describes and the policy allows is listed: an
 * operation the service dropped disappears even if a setting remains.
 * Disabled apps and operations are included, marked, so the admin page can
 * show them; the editor leaves them out.
 */
export async function listProviders(catalog) {
  await ensureProviderSettings();
  const docs = await ProviderSetting.find({});
  const byId = new Map(docs.map((d) => [d.connector, d]));
  const out = [];
  for (const [connector, skills] of Object.entries(ENABLED_ACTIONS)) {
    if (!catalog?.connectors?.has?.(connector)) continue;
    const setting = byId.get(connector);
    const opSettings = new Map((setting?.operations ?? []).map((o) => [o.skill, o]));
    const operations = [];
    skills.forEach((skill, index) => {
      const described = getAllowedAction(catalog, connector, skill);
      if (!described) return;
      const s = opSettings.get(skill);
      operations.push({
        skill,
        label: s?.label || OPERATION_DEFAULTS[skill]?.label || humanizeSkill(skill),
        description: s?.description ?? OPERATION_DEFAULTS[skill]?.description ?? "",
        group: groupOf(skill),
        writes: described.writes,
        enabled: s ? s.enabled !== false : true,
        order: index,
        fields: (s?.fields ?? []).map(plainField),
      });
    });
    if (!operations.length) continue;
    const d = PROVIDER_DEFAULTS[connector] ?? {};
    out.push({
      id: connector,
      // "llm" for language models: the editor offers those as AI agent steps.
      kind: catalog.connectors.get(connector)?.kind ?? null,
      label: setting?.label || d.label || capital(connector),
      description: setting?.description ?? d.description ?? "",
      color: setting?.color || d.color || "gray",
      order: setting?.order ?? d.order ?? 100,
      enabled: setting ? setting.enabled !== false : true,
      operations,
    });
  }
  return out.sort((a, b) => a.order - b.order || a.label.localeCompare(b.label));
}

/** The original settings of an app, to reset it. */
export function providerDefaults(connector) {
  const d = PROVIDER_DEFAULTS[connector];
  return {
    label: d?.label ?? null,
    description: d?.description ?? null,
    color: d?.color ?? null,
    order: d?.order ?? 100,
    enabled: true,
    operations: (ENABLED_ACTIONS[connector] ?? []).map((skill) => ({
      skill,
      label: OPERATION_DEFAULTS[skill]?.label ?? null,
      description: OPERATION_DEFAULTS[skill]?.description ?? null,
      enabled: true,
      fields: [],
    })),
  };
}

function str(value, max) {
  if (value === undefined || value === null) return null;
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim();
  return trimmed ? trimmed.slice(0, max) : null;
}

/** Checks an admin's edit of one app and returns the setting to store. */
export function cleanProvider(connector, body, { catalog = null } = {}) {
  const problems = [];
  if (!ENABLED_ACTIONS[connector]) problems.push(`Bridge offers no actions on "${connector}"`);

  const label = str(body?.label, 60);
  const description = str(body?.description, 200);
  if (label === undefined || description === undefined) problems.push("Label and description must be text");
  const color = body?.color ?? null;
  if (color !== null && !COLOR_NAMES.includes(color)) {
    problems.push(`Colour must be one of ${COLOR_NAMES.join(", ")}`);
  }
  const order = Number(body?.order ?? 100);
  if (!Number.isInteger(order) || order < -1000 || order > 1000) {
    problems.push("Order must be a whole number between -1000 and 1000");
  }
  const enabled = body?.enabled !== false;

  const operations = [];
  const list = body?.operations ?? [];
  if (!Array.isArray(list) || list.length > 60) {
    problems.push("Operations must be a list");
  } else {
    const allowed = new Set(ENABLED_ACTIONS[connector] ?? []);
    const seen = new Set();
    for (const raw of list) {
      const skill = raw?.skill;
      if (typeof skill !== "string" || !allowed.has(skill)) {
        problems.push(`"${connector}" has no operation "${skill}" that Bridge offers`);
        continue;
      }
      if (seen.has(skill)) {
        problems.push(`Operation "${skill}" is listed twice`);
        continue;
      }
      seen.add(skill);
      const opLabel = str(raw.label, 60);
      const opDescription = str(raw.description, 200);
      if (opLabel === undefined || opDescription === undefined) {
        problems.push(`Operation "${skill}": label and description must be text`);
        continue;
      }
      let known = null;
      if (catalog) {
        known = new Map();
        for (const f of getAllowedAction(catalog, connector, skill)?.fields ?? []) known.set(f.name, f);
      }
      const opProblems = [];
      const fields = cleanFields(raw.fields ?? [], known, opProblems, {
        what: `the operation "${skill}"`,
        reserved: ["connectionId", "skill", "fields"],
      });
      problems.push(...opProblems.map((p) => `${skill}: ${p}`));
      operations.push({
        skill,
        label: opLabel,
        description: opDescription,
        enabled: raw.enabled !== false,
        fields,
      });
    }
  }

  return { problems, setting: { connector, label, description, color, order, enabled, operations } };
}
