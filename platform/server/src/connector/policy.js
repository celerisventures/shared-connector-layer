/**
 * Which connector actions Celeris Bridge offers, and what each tool is called.
 *
 * This file decides what is *on*. It does not describe what an action takes or
 * returns: the Connector Service states that in its catalog (`catalog.js`),
 * derived from the shapes it actually sends. Keeping a second description here
 * is what let the two drift apart.
 *
 * To offer a new action, add its name below. It then appears with the inputs
 * and the result the service declares, so nothing else needs editing.
 */

/** Connector → the action names Bridge offers. */
export const ENABLED_ACTIONS = {
  slack: ["channel.list", "user.findByEmail", "message.send"],
  teams: [
    "channel.list",
    "user.findByEmail",
    "message.send",
    "channel.watch",
    "channel.unwatch",
    "channel.watched",
  ],
  gmail: ["email.list", "email.get", "email.send", "email.reply", "email.listNew"],
  outlook: ["email.list", "email.get", "email.send", "email.reply", "email.listNew"],
  hubspot: ["contact.list", "contact.get", "contact.search", "company.list", "deal.list"],
  salesforce: ["contact.list", "contact.get", "contact.search", "company.list", "deal.list"],
  gcalendar: [
    "calendar.listCalendars",
    "calendar.listEvents",
    "calendar.getEvent",
    "calendar.createEvent",
    "calendar.updateEvent",
    "calendar.cancelEvent",
  ],
  gdrive: ["drive.list", "drive.get", "drive.download", "drive.upload", "drive.delete"],
  jira: [
    "project.list",
    "issueType.list",
    "issue.search",
    "issue.get",
    "issue.create",
    "issue.update",
    "issue.transitions",
    "issue.transition",
    "comment.add",
    "comment.list",
    "user.search",
    "user.findByEmail",
    "project.watch",
    "project.unwatch",
    "project.watched",
  ],
  whatsapp: ["message.send", "media.get"],
  // Language models, connected with the user's own API key. Used by the AI
  // agent step, not offered as app actions.
  anthropic: ["model.list", "chat.complete"],
  openai: ["model.list", "chat.complete"],
  gemini: ["model.list", "chat.complete"],
};

/** Connectors that are language models (catalog type "llm"). */
export const LLM_CONNECTORS = ["anthropic", "openai", "gemini"];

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
  anthropic: { name: "Anthropic", kind: "llm" },
  openai: { name: "OpenAI", kind: "llm" },
  gemini: { name: "Google Gemini", kind: "llm" },
};

export function isActionEnabled(connector, action) {
  return Boolean(ENABLED_ACTIONS[connector]?.includes(action));
}

/**
 * An enabled action, as the service describes it: `{ name, writes, fields,
 * output }`. Null when Bridge does not offer it, or the service does not have
 * it. `catalog` comes from `loadCatalog`.
 */
export function getAllowedAction(catalog, connector, action) {
  if (!isActionEnabled(connector, action)) return null;
  const described = catalog?.action(connector, action);
  if (!described) return null;
  // An action whose inputs the service has not described would let an
  // unchecked payload through `pickAllowedFields`, so it is not offered.
  if (described.fields === null) return null;
  return described;
}

/**
 * Bridge's view of the tools: the service's catalog, with the actions this
 * file does not offer marked `enabled: false` rather than hidden, so the
 * Credentials and Connected Apps pages can still show what exists.
 */
export function mergeCatalogWithAllowList(catalog) {
  const tools = [];
  for (const [id, connector] of catalog.connectors) {
    const meta = TOOL_META[id] ?? { name: id, kind: connector.kind ?? "unknown" };
    const enabled = ENABLED_ACTIONS[id] ?? [];
    const names = new Set([...connector.actions.keys(), ...enabled]);

    tools.push({
      id,
      name: meta.name,
      kind: meta.kind,
      auth: connector.auth,
      available: true,
      actions: [...names].map((name) => {
        const described = connector.actions.get(name);
        return {
          name,
          writes: Boolean(described?.writes),
          // Offered only when Bridge allows it and the service describes it.
          enabled: Boolean(described) && isActionEnabled(id, name) && described.fields !== null,
          fields: described?.fields ?? [],
          output: described?.output ?? null,
        };
      }),
    });
  }
  return { mode: catalog.mode, tools };
}
