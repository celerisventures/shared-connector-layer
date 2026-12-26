import { NavLink } from "react-router-dom";
import { useAuth } from "../auth/AuthContext.jsx";
import { activeNavId, visibleItems } from "./nav.js";

const ICONS = {
  chatflows: "◇",
  agentflows: "⬡",
  "connected-apps": "⧉",
  workflows: "⇢",
  "workflow-blocks": "▤",
  executions: "☰",
  assistants: "▣",
  tools: "⚒",
  credentials: "🔒",
  variables: "(x)",
  "api-keys": "🔑",
  "document-stores": "🗄",
  datasets: "▦",
  evaluators: "✧",
  evaluations: "▮",
};

export function Sidebar({ pathname, collapsed }) {
  const { user } = useAuth();
  const active = activeNavId(pathname);
  const items = visibleItems(user?.role);
  const main = items.filter((i) => i.group === "main");
  const evaluations = items.filter((i) => i.group === "evaluations");

  if (collapsed) return null;

  return (
    <aside className="sidebar" aria-label="Main">
      <nav className="sidebar__nav">
        <ul className="sidebar__list">
          {main.map((item) => (
            <li key={item.id}>
              <NavLink
                to={item.path}
                className={() =>
                  `sidebar__link${active === item.id ? " is-active" : ""}`
                }
                data-nav={item.id}
              >
                <span className="sidebar__icon" aria-hidden="true">
                  {ICONS[item.id]}
                </span>
                <span>{item.label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
        <p className="sidebar__group-label">Evaluations</p>
        <ul className="sidebar__list">
          {evaluations.map((item) => (
            <li key={item.id}>
              <NavLink
                to={item.path}
                className={() =>
                  `sidebar__link${active === item.id ? " is-active" : ""}`
                }
                data-nav={item.id}
              >
                <span className="sidebar__icon" aria-hidden="true">
                  {ICONS[item.id]}
                </span>
                <span>{item.label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}
