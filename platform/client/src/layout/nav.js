/** Sidebar modules in plan order. Connected Apps sits under Agentflows. */
export const SIDEBAR_ITEMS = [
  { id: "chatflows", label: "Chatflows", path: "/chatflows", group: "main" },
  { id: "agentflows", label: "Agentflows", path: "/agentflows", group: "main" },
  {
    id: "connected-apps",
    label: "Connected Apps",
    path: "/connected-apps",
    group: "main",
  },
  { id: "workflows", label: "Workflows", path: "/workflows", group: "main" },
  { id: "executions", label: "Executions", path: "/executions", group: "main" },
  { id: "assistants", label: "Assistants", path: "/assistants", group: "main" },
  { id: "tools", label: "Tools", path: "/tools", group: "main" },
  {
    id: "credentials",
    label: "Credentials",
    path: "/credentials",
    group: "main",
  },
  { id: "variables", label: "Variables", path: "/variables", group: "main" },
  { id: "api-keys", label: "API Keys", path: "/api-keys", group: "main" },
  {
    id: "document-stores",
    label: "Document Stores",
    path: "/document-stores",
    group: "main",
  },
  { id: "datasets", label: "Datasets", path: "/datasets", group: "evaluations" },
  {
    id: "evaluators",
    label: "Evaluators",
    path: "/evaluators",
    group: "evaluations",
  },
  {
    id: "evaluations",
    label: "Evaluations",
    path: "/evaluations",
    group: "evaluations",
  },
];

export function isConnectedAppsPath(pathname) {
  return (
    pathname === "/connected-apps" || pathname.startsWith("/connected-apps/")
  );
}

export function activeNavId(pathname) {
  if (isConnectedAppsPath(pathname)) return "connected-apps";
  const hit = SIDEBAR_ITEMS.find(
    (item) => pathname === item.path || pathname.startsWith(`${item.path}/`),
  );
  return hit?.id ?? null;
}
