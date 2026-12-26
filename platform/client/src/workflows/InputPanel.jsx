import ToolIcon from "../tools/ToolIcon.jsx";
import { valueAt } from "./graph.js";
import { ICONS_BY_NAME, NODE_ICONS } from "./icons.jsx";

const TYPE_MARK = { text: "T", longtext: "T", number: "#", boolean: "✓", datetime: "⏱", list: "[ ]", object: "{ }" };

/** Put `text` where the cursor is in a React-controlled input or textarea. */
export function insertAtCursor(el, text) {
  const start = el.selectionStart ?? el.value.length;
  const end = el.selectionEnd ?? start;
  const next = el.value.slice(0, start) + text + el.value.slice(end);
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  // React tracks the value itself: set it the native way, then announce it.
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, next);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.focus();
  el.setSelectionRange?.(start + text.length, start + text.length);
}

/** True for a box a reference can go into. */
export function takesReferences(el) {
  if (!el || el.readOnly || el.disabled) return false;
  if (el.tagName === "TEXTAREA") return true;
  return el.tagName === "INPUT" && ["text", "search", ""].includes(el.getAttribute("type") ?? "");
}

function preview(value) {
  if (value === undefined) return null;
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text.length > 48 ? `${text.slice(0, 47)}…` : text;
}

function FieldRow({ source, field, depth, onInsert }) {
  const ref = `{{${source.nodeId}.${field.path}}}`;
  const value = source.output ? preview(valueAt(source.output, field.path)) : null;
  const row = (
    <button
      type="button"
      className="nd-field"
      style={{ paddingLeft: `${0.4 + depth * 0.9}rem` }}
      draggable
      title={`${ref} (drag into a box, or click to insert)`}
      aria-label={`Insert ${ref}`}
      onDragStart={(e) => {
        e.dataTransfer.setData("text/plain", ref);
        e.dataTransfer.effectAllowed = "copy";
      }}
      onClick={() => onInsert(ref)}
    >
      {field.children?.length ? <span className="nd-field__caret" aria-hidden="true">›</span> : null}
      <span className="nd-field__type">{TYPE_MARK[field.type] ?? "T"}</span>
      <span className="nd-field__key">{field.key}</span>
      {value !== null ? <span className="nd-field__value">{value}</span> : null}
    </button>
  );
  if (!field.children?.length) return row;
  return (
    <details className="nd-field__group" open={depth < 1}>
      <summary>{row}</summary>
      {field.children.map((child) => (
        <FieldRow key={child.path} source={source} field={child} depth={depth + 1} onInsert={onInsert} />
      ))}
    </details>
  );
}

/**
 * The n8n-style input column: every earlier step and what it hands on. A
 * field drags into any text box as `{{step.field}}`, or a click puts it
 * where the cursor last was.
 */
export function InputPanel({ sources, onInsert }) {
  const anyData = sources.some((s) => s.output !== null);
  return (
    <aside className="nd-input" aria-label="Input from earlier steps">
      <header className="nd-input__head">
        <h3>Input</h3>
        <p>Drag a field into a box, or click to insert it at the cursor.</p>
      </header>
      {sources.length === 0 ? (
        <p className="nd-input__empty">Connect a step before this one to use what it returns.</p>
      ) : null}
      {sources.map((source, index) => {
        const manual = source.type === "trigger" && source.source === "manual";
        const Icon = manual ? ICONS_BY_NAME.bolt : NODE_ICONS[source.type];
        return (
          <details key={source.nodeId} className="nd-input__node" open={index === 0}>
            <summary>
              <span className="nd-input__icon">
                {source.provider ? <ToolIcon id={source.provider} className="tool-icon nc-logo" /> : Icon ? <Icon size={14} /> : null}
              </span>
              <span className="nd-input__name">{source.name}</span>
              {source.output !== null ? <span className="nd-input__badge">last run</span> : null}
            </summary>
            {source.fields.length ? (
              source.fields.map((field) => (
                <FieldRow key={field.path} source={source} field={field} depth={0} onInsert={onInsert} />
              ))
            ) : (
              <p className="nd-input__empty">
                {manual
                  ? "A manual run starts with no data, so there is nothing to use from it."
                  : "This step hands on nothing yet: choose its action first."}
              </p>
            )}
          </details>
        );
      })}
      {sources.length && !anyData ? (
        <p className="nd-input__hint">Run the workflow to see the values each step returned.</p>
      ) : null}
    </aside>
  );
}
