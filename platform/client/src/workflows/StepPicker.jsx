import { useEffect, useMemo, useRef, useState } from "react";
import ToolIcon from "../tools/ToolIcon.jsx";
import { BLOCK_COLORS } from "./blocks.js";
import { BoltIcon, CloseIcon, ICONS_BY_NAME } from "./icons.jsx";

function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  );
}

function matches(query, ...texts) {
  const q = query.trim().toLowerCase();
  return !q || texts.some((t) => String(t ?? "").toLowerCase().includes(q));
}

/**
 * "Add a step": a search over triggers, logic steps and apps, like n8n's
 * node panel. While the flow has no trigger, triggers come first; while it
 * is empty, they are all it offers.
 * Picking an app adds that app's node; its dialog then asks which action to
 * run. While searching, actions of every app are listed too, and picking
 * one adds the app's node with that action already chosen.
 * Under AI: each model provider (it adds an AI agent step using that
 * provider) and any AI presets an admin made.
 */
export function StepPicker({
  open,
  triggers = [],
  onlyTriggers = false,
  onAddTrigger,
  blocks,
  providers,
  models = [],
  presets = [],
  connections = [],
  onAddModel,
  onAddPreset,
  onAddBlock,
  onAddApp,
  onAddOperation,
  onClose,
}) {
  const [query, setQuery] = useState("");
  const inputRef = useRef(null);
  const connected = useMemo(() => new Set(connections.map((c) => c.connector)), [connections]);

  useEffect(() => {
    if (!open) return undefined;
    setQuery("");
    queueMicrotask(() => inputRef.current?.focus());
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const q = query.trim();
  const triggerHits = triggers.filter((t) => matches(query, t.label, t.appLabel, t.description));
  // An empty flow starts with its trigger: nothing else is offered yet.
  const logic = onlyTriggers ? [] : blocks.filter((b) => matches(query, b.label, b.description));
  const apps = onlyTriggers
    ? []
    : providers.filter((p) =>
        matches(query, p.label, p.description, ...p.operations.map((o) => o.label)),
      );
  const modelHits = onlyTriggers
    ? []
    : models.filter((p) => matches(query, p.label, p.description, "ai agent model llm"));
  const presetHits = onlyTriggers ? [] : presets.filter((b) => matches(query, b.label, b.description, "ai agent"));
  const actionHits = q && !onlyTriggers
    ? providers.flatMap((p) =>
        p.operations
          .filter((o) => matches(query, o.label, o.description, `${p.label} ${o.label}`))
          .map((o) => ({ provider: p, operation: o })),
      )
    : [];

  return (
    <div className="sp-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside
        className="sp"
        role="dialog"
        aria-modal="true"
        aria-label={onlyTriggers ? "What starts this workflow?" : "Add a step"}
      >
        <header className="sp__head">
          <h2>{onlyTriggers ? "What starts this workflow?" : "Add a step"}</h2>
          <button type="button" className="wf-icon-btn" aria-label="Close" onClick={onClose}>
            <CloseIcon size={16} />
          </button>
        </header>
        <div className="nc-search sp__search">
          <SearchIcon />
          <input
            ref={inputRef}
            type="search"
            aria-label="Search apps"
            placeholder={onlyTriggers ? "Search triggers, e.g. Gmail" : "Search apps, e.g. Gmail"}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="sp__list">
          {triggerHits.length ? (
            <section className="nc-section">
              <h3 className="nc-section__title">Triggers</h3>
              {triggerHits.map((t) => (
                <button
                  key={t.key}
                  type="button"
                  className="nc-item"
                  aria-label={`Add trigger: ${t.appLabel ? `${t.label} in ${t.appLabel}` : t.label}`}
                  onClick={() => onAddTrigger(t)}
                >
                  {t.provider ? (
                    <span className="nc-item__logo">
                      <ToolIcon id={t.provider} className="tool-icon nc-logo" />
                    </span>
                  ) : (
                    <span className="nc-item__icon" style={{ background: "#eff6ff", color: "#2563eb" }}>
                      <BoltIcon size={16} />
                    </span>
                  )}
                  <span className="nc-item__text">
                    <span className="nc-item__name">
                      {t.appLabel ? <span className="nc-item__app">{t.appLabel} · </span> : null}
                      {t.label}
                    </span>
                    {t.description ? <span className="nc-item__hint">{t.description}</span> : null}
                  </span>
                </button>
              ))}
            </section>
          ) : null}

          {modelHits.length || presetHits.length ? (
            <section className="nc-section">
              <h3 className="nc-section__title">AI</h3>
              {modelHits.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className="nc-item nc-item--app"
                  aria-label={`Add AI agent: ${p.label}`}
                  onClick={() => onAddModel(p)}
                >
                  <span className="nc-item__logo">
                    <ToolIcon id={p.id} className="tool-icon nc-logo" />
                  </span>
                  <span className="nc-item__text">
                    <span className="nc-item__name">
                      <span className="nc-item__app">AI agent · </span>
                      {p.label}
                      {connected.has(p.id) ? (
                        <span className="nc-dot" title="Connected" aria-label="connected" />
                      ) : null}
                    </span>
                    <span className="nc-item__hint">{p.description || "Language models"}</span>
                  </span>
                </button>
              ))}
              {presetHits.map((b) => {
                const Icon = ICONS_BY_NAME[b.icon] ?? ICONS_BY_NAME.sparkle;
                const c = BLOCK_COLORS[b.color] ?? BLOCK_COLORS.indigo;
                return (
                  <button
                    key={b.key}
                    type="button"
                    className="nc-item"
                    aria-label={`Add ${b.label}`}
                    onClick={() => onAddPreset(b)}
                  >
                    <span className="nc-item__icon" style={{ background: c.soft, color: c.ink }}>
                      <Icon size={16} />
                    </span>
                    <span className="nc-item__text">
                      <span className="nc-item__name">{b.label}</span>
                      {b.description ? <span className="nc-item__hint">{b.description}</span> : null}
                    </span>
                  </button>
                );
              })}
            </section>
          ) : null}

          {apps.length ? (
            <section className="nc-section">
              <h3 className="nc-section__title">Apps</h3>
              {apps.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className="nc-item nc-item--app"
                  aria-label={`Add ${p.label}`}
                  onClick={() => onAddApp(p)}
                >
                  <span className="nc-item__logo">
                    <ToolIcon id={p.id} className="tool-icon nc-logo" />
                  </span>
                  <span className="nc-item__text">
                    <span className="nc-item__name">
                      {p.label}
                      {connected.has(p.id) ? (
                        <span className="nc-dot" title="Connected" aria-label="connected" />
                      ) : null}
                    </span>
                    <span className="nc-item__hint">{p.description}</span>
                  </span>
                </button>
              ))}
            </section>
          ) : null}

          {actionHits.length ? (
            <section className="nc-section">
              <h3 className="nc-section__title">Actions</h3>
              {actionHits.slice(0, 30).map(({ provider, operation }) => (
                <button
                  key={`${provider.id}-${operation.skill}`}
                  type="button"
                  className="nc-item"
                  aria-label={`Add ${provider.label}: ${operation.label}`}
                  onClick={() => onAddOperation(provider, operation)}
                >
                  <span className="nc-item__logo">
                    <ToolIcon id={provider.id} className="tool-icon nc-logo" />
                  </span>
                  <span className="nc-item__text">
                    <span className="nc-item__name">
                      <span className="nc-item__app">{provider.label} · </span>
                      {operation.label}
                    </span>
                    {operation.description ? (
                      <span className="nc-item__hint">{operation.description}</span>
                    ) : null}
                  </span>
                </button>
              ))}
            </section>
          ) : null}

          {logic.length ? (
            <section className="nc-section">
              <h3 className="nc-section__title">Logic</h3>
              {logic.map((b) => {
                const Icon = ICONS_BY_NAME[b.icon] ?? ICONS_BY_NAME.bolt;
                const c = BLOCK_COLORS[b.color] ?? BLOCK_COLORS.gray;
                return (
                  <button
                    key={b.key}
                    type="button"
                    className="nc-item"
                    aria-label={`Add ${b.label.toLowerCase()}`}
                    onClick={() => onAddBlock(b)}
                  >
                    <span className="nc-item__icon" style={{ background: c.soft, color: c.ink }}>
                      <Icon size={16} />
                    </span>
                    <span className="nc-item__text">
                      <span className="nc-item__name">{b.label}</span>
                      {b.description ? <span className="nc-item__hint">{b.description}</span> : null}
                    </span>
                  </button>
                );
              })}
            </section>
          ) : null}

          {q &&
          !triggerHits.length &&
          !modelHits.length &&
          !presetHits.length &&
          !apps.length &&
          !actionHits.length &&
          !logic.length ? (
            <p className="nc-empty">Nothing matches “{query}”.</p>
          ) : null}
        </div>
      </aside>
    </div>
  );
}
