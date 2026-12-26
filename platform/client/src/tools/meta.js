const META = {
  slack: { name: "Slack", kind: "chat", icon: "S" },
  gmail: { name: "Gmail", kind: "email", icon: "G" },
  outlook: { name: "Outlook", kind: "email", icon: "O" },
  hubspot: { name: "HubSpot", kind: "crm", icon: "H" },
  salesforce: { name: "Salesforce", kind: "crm", icon: "Sf" },
  gcalendar: { name: "Google Calendar", kind: "calendar", icon: "Cal" },
  gdrive: { name: "Google Drive", kind: "files", icon: "Dr" },
  teams: { name: "Microsoft Teams", kind: "chat", icon: "T" },
  jira: { name: "Jira", kind: "issues", icon: "J" },
  whatsapp: { name: "WhatsApp", kind: "messaging", icon: "W" },
  anthropic: { name: "Anthropic", kind: "llm", icon: "A" },
  openai: { name: "OpenAI", kind: "llm", icon: "AI" },
  gemini: { name: "Google Gemini", kind: "llm", icon: "Ge" },
};

export function toolMeta(id) {
  return (
    META[id] || {
      name: id,
      kind: "unknown",
      icon: "?",
    }
  );
}
