import { useEffect, useMemo, useRef, useState } from "react";
import ToolIcon from "../tools/ToolIcon.jsx";
import { groupOperations } from "./blocks.js";
import { CloseIcon, TrashIcon, WarnIcon } from "./icons.jsx";
import { InputPanel, insertAtCursor, takesReferences } from "./InputPanel.jsx";
import { RefContext } from "./RefInput.jsx";
import { flattenSources } from "./refText.js";

/** The app's actions, grouped, for a step that has no action yet. */
function ActionChooser({ provider, onChoose }) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const ops = provider.operations.filter(
    (o) =>
      o.enabled !== false &&
      (!q || `${o.label} ${o.description} ${o.group}`.toLowerCase().includes(q)),
  );
  return (
    <div className="nd-chooser">
      <p className="nd-chooser__lead">What should {provider.label} do?</p>
      <div className="nc-search">
        <input
          type="search"
          aria-label={`Search ${provider.label} actions`}
          placeholder={`Search ${provider.label} actions`}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {groupOperations(ops).map((g) => (
        <section key={g.group} className="nc-section">
          <h3 className="nc-section__title">{g.group} actions</h3>
          <div className="nd-chooser__grid">
            {g.operations.map((o) => (
              <button
                key={o.skill}
                type="button"
                className="nd-action"
                onClick={() => onChoose(o)}
              >
                <span className="nd-action__name">{o.label}</span>
                {o.description ? <span className="nd-action__hint">{o.description}</span> : null}
              </button>
            ))}
          </div>
        </section>
      ))}
      {ops.length === 0 ? <p className="nc-empty">Nothing matches “{query}”.</p> : null}
    </div>
  );
}

/**
 * The dialog a step opens in when clicked, like n8n's node view. An app step
 * with no action yet first asks which action to run; after that, and for
 * every other step, it shows the step's settings form (`children`).
 */
export function NodeDialog({
  node,
  look,
  provider,
  problems = [],
  notice = null,
  onChooseOperation,
  onDelete,
  onClose,
  inputs = null,
  children,
}) {
  // The text box the cursor was last in, for a clicked input field.
  const lastBox = useRef(null);
  // What the step's text boxes can refer to, for their chips and suggestions.
  const refs = useMemo(
    () => (Array.isArray(inputs) ? { sources: inputs, options: flattenSources(inputs) } : null),
    [inputs],
  );
  useEffect(() => {
    if (!node) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [node, onClose]);

  if (!node) return null;
  const choosing = Boolean(provider) && !node.config?.skill;
  const withInputs = Array.isArray(inputs) && node.type !== "trigger" && !choosing;
  function insert(ref) {
    const box = lastBox.current;
    if (box && box.isConnected && takesReferences(box)) insertAtCursor(box, ref);
  }
  const Icon = look?.Icon;
  const colors = look?.color
    ? { "--block-main": look.color.main, "--block-ink": look.color.ink, "--block-soft": look.color.soft }
    : undefined;

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div
        className={`modal nd${withInputs ? " nd--wide" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-label={`Step: ${node.name}`}
        style={colors}
      >
        <header className="nd__head">
          <span className={`nd__icon${look?.logo ? " nd__icon--logo" : ""}`}>
            {look?.logo ? (
              <ToolIcon id={look.logo} className="tool-icon nc-logo nc-logo--lg" />
            ) : Icon ? (
              <Icon size={20} />
            ) : null}
          </span>
          <div className="nd__title">
            <span className="nd__kind">{look?.label}</span>
            <h2>{node.name}</h2>
          </div>
          <button type="button" className="wf-icon-btn" aria-label="Close" onClick={onClose}>
            <CloseIcon size={18} />
          </button>
        </header>

        <div className={withInputs ? "nd__split" : "nd__single"}>
        {withInputs ? <InputPanel sources={inputs} onInsert={insert} /> : null}
        <div
          className="nd__body"
          onFocus={(e) => {
            if (takesReferences(e.target)) lastBox.current = e.target;
          }}
        >
          {notice ? <p className="wf-inspector__notice">{notice}</p> : null}
          {choosing ? (
            <ActionChooser provider={provider} onChoose={onChooseOperation} />
          ) : (
            <>
              {problems.map((p) => (
                <p key={p.message} className="wf-inspector__problem">
                  <WarnIcon size={14} /> {p.message}
                </p>
              ))}
              <RefContext.Provider value={refs}>{children}</RefContext.Provider>
            </>
          )}
        </div>
        </div>

        <footer className="nd__foot">
          {onDelete ? (
            <button type="button" className="btn btn--small btn--ghost btn--danger-text" onClick={onDelete}>
              <TrashIcon size={14} /> Delete step
            </button>
          ) : (
            <span />
          )}
          <button type="button" className="btn btn--primary" onClick={onClose}>
            Done
          </button>
        </footer>
      </div>
    </div>
  );
}
