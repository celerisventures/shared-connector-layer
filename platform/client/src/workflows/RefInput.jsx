import { createContext, useContext, useLayoutEffect, useMemo, useRef, useState } from "react";
import { describeRef, openRefBefore, previewValue, refAt, refEndingAt, tokenize } from "./refText.js";

/**
 * What the open node dialog can refer to: `{ sources, options }` from the
 * input panel. Without it (outside a dialog) a RefInput is a plain box.
 */
export const RefContext = createContext(null);

// Copied from the real box onto the layer behind it, so the coloured text
// lines up character for character.
const MIRRORED = [
  "fontFamily",
  "fontSize",
  "fontWeight",
  "fontStyle",
  "letterSpacing",
  "lineHeight",
  "textTransform",
  "wordSpacing",
  "textIndent",
  "paddingTop",
  "paddingRight",
  "paddingBottom",
  "paddingLeft",
  "borderTopWidth",
  "borderRightWidth",
  "borderBottomWidth",
  "borderLeftWidth",
  "boxSizing",
  "tabSize",
];

/** Change a React-controlled box's text the native way, so onChange runs. */
export function setBoxValue(el, next, caret) {
  const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, next);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  if (caret !== undefined) el.setSelectionRange?.(caret, caret);
}

const STATUS_TEXT = {
  "unknown-step": "This step is not before this one, so it has no value here.",
  "unknown-field": "That step does not return this field.",
};

/**
 * A text box where `{{step.field}}` references show as coloured chips, read
 * out in words underneath, and are offered as you type `{{`. A reference
 * selects as one piece on click and deletes as one with Backspace.
 */
export function RefInput({ multiline = false, value, onChange, className = "", ...rest }) {
  const context = useContext(RefContext);
  const boxRef = useRef(null);
  const mirrorRef = useRef(null);
  const [menu, setMenu] = useState(null); // { start, query, index }
  const text = String(value ?? "");
  const segments = useMemo(() => tokenize(text), [text]);
  const used = segments.filter((s) => s.ref);

  useLayoutEffect(() => {
    const box = boxRef.current;
    const mirror = mirrorRef.current;
    if (!box || !mirror) return;
    const style = window.getComputedStyle(box);
    for (const prop of MIRRORED) mirror.style[prop] = style[prop];
  });

  const Box = multiline ? "textarea" : "input";
  if (!context) {
    return <Box {...rest} className={className} value={text} onChange={(e) => onChange(e.target.value)} />;
  }

  const { sources, options } = context;
  const matches = menu
    ? options
        .filter((o) => {
          const q = menu.query.toLowerCase();
          return !q || o.ref.toLowerCase().includes(q) || o.label.toLowerCase().includes(q);
        })
        .slice(0, 8)
    : [];

  function syncScroll() {
    if (mirrorRef.current && boxRef.current) {
      mirrorRef.current.scrollTop = boxRef.current.scrollTop;
      mirrorRef.current.scrollLeft = boxRef.current.scrollLeft;
    }
  }

  function updateMenu(el) {
    const open = openRefBefore(el.value, el.selectionStart ?? 0);
    setMenu(open && options.length ? { ...open, index: 0 } : null);
  }

  function pick(option) {
    const el = boxRef.current;
    if (!el || !menu) return;
    const caret = el.selectionStart ?? el.value.length;
    // Swallow a "}}" already typed after the caret.
    const after = el.value.slice(caret).match(/^\s*\}\}/)?.[0].length ?? 0;
    const next = el.value.slice(0, menu.start) + option.ref + el.value.slice(caret + after);
    setBoxValue(el, next, menu.start + option.ref.length);
    setMenu(null);
    el.focus();
  }

  function selectRef(segment) {
    const el = boxRef.current;
    if (!el) return;
    el.focus();
    el.setSelectionRange(segment.start, segment.end);
  }

  return (
    <div className={`ref-field${multiline ? " ref-field--multi" : ""}`}>
      <div className="ref-field__box">
        <div ref={mirrorRef} className="ref-field__mirror" aria-hidden="true">
          {segments.map((s, i) =>
            s.ref ? (
              <span
                key={i}
                className={`ref-chip ref-chip--${describeRef(s.ref, options, sources).status}`}
              >
                {s.text}
              </span>
            ) : (
              <span key={i}>{s.text}</span>
            ),
          )}
          {/* Keeps a final empty line as tall as the box's. */}
          {multiline ? "​" : null}
        </div>
        <Box
          {...rest}
          ref={boxRef}
          className={`${className} ref-field__input`}
          value={text}
          spellCheck={false}
          onChange={(e) => {
            onChange(e.target.value);
            updateMenu(e.target);
          }}
          onScroll={syncScroll}
          onBlur={(e) => {
            setMenu(null);
            rest.onBlur?.(e);
          }}
          onClick={(e) => {
            const el = e.currentTarget;
            if (el.selectionStart === el.selectionEnd) {
              const hit = refAt(el.value, el.selectionStart);
              if (hit) el.setSelectionRange(hit.start, hit.end);
            }
            updateMenu(el);
          }}
          onKeyDown={(e) => {
            const el = e.currentTarget;
            if (menu && matches.length) {
              if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                e.preventDefault();
                const step = e.key === "ArrowDown" ? 1 : -1;
                setMenu({ ...menu, index: (menu.index + step + matches.length) % matches.length });
                return;
              }
              if (e.key === "Enter" || e.key === "Tab") {
                e.preventDefault();
                pick(matches[menu.index]);
                return;
              }
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                setMenu(null);
                return;
              }
            }
            if (e.key === "Backspace" && el.selectionStart === el.selectionEnd) {
              const hit = refEndingAt(el.value, el.selectionStart);
              if (hit) {
                e.preventDefault();
                setBoxValue(el, el.value.slice(0, hit.start) + el.value.slice(hit.end), hit.start);
              }
            }
          }}
        />
        {menu && matches.length ? (
          <ul className="ref-menu" role="listbox" aria-label="Insert a field">
            {matches.map((o, i) => (
              <li
                key={o.ref}
                role="option"
                aria-selected={i === menu.index}
                className={`ref-menu__item${i === menu.index ? " is-active" : ""}`}
                onMouseDown={(e) => {
                  e.preventDefault(); // keep the cursor in the box
                  pick(o);
                }}
              >
                <span className="ref-menu__label">{o.label}</span>
                <code className="ref-menu__ref">{o.ref}</code>
                {o.value !== undefined ? <span className="ref-menu__value">{previewValue(o.value, 40)}</span> : null}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      {used.length ? (
        <ul className="ref-uses" aria-label="Fields used here">
          {used.map((s, i) => {
            const meaning = describeRef(s.ref, options, sources);
            const shown = previewValue(meaning.value);
            return (
              <li key={`${s.start}-${i}`}>
                <button
                  type="button"
                  className={`ref-use ref-use--${meaning.status}`}
                  title={STATUS_TEXT[meaning.status] ?? s.text}
                  onClick={() => selectRef(s)}
                >
                  <span className="ref-use__label">{meaning.label}</span>
                  {meaning.status !== "ok" ? (
                    <span className="ref-use__value">{STATUS_TEXT[meaning.status]}</span>
                  ) : shown !== null ? (
                    <span className="ref-use__value">= {shown}</span>
                  ) : null}
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
