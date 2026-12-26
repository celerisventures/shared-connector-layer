import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../api/index.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { ConfirmDialog } from "../components/ConfirmDialog.jsx";
import { ErrorNotice } from "../components/ErrorNotice.jsx";
import { BLOCK_COLORS } from "../workflows/blocks.js";
import { ICONS_BY_NAME } from "../workflows/icons.jsx";
import ToolIcon from "../tools/ToolIcon.jsx";

const EXECUTOR_TEXT = {
  trigger: { label: "Trigger", hint: "Starts the workflow." },
  condition: { label: "Condition", hint: "Checks a keyword and splits into yes / no." },
  action: { label: "Action", hint: "Runs a skill on a connected account." },
  end: { label: "End", hint: "Finishes the run with a result." },
};

function slugify(text) {
  return String(text)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .replace(/^[^a-z]+/, "")
    .slice(0, 40);
}

function colorVars(name) {
  const c = BLOCK_COLORS[name] ?? BLOCK_COLORS.gray;
  return { "--block-main": c.main, "--block-ink": c.ink, "--block-soft": c.soft };
}

function BlockIcon({ icon, size = 16 }) {
  const Icon = ICONS_BY_NAME[icon] ?? ICONS_BY_NAME.bolt;
  return <Icon size={size} />;
}

/** The fields an admin can tune for this block, with their base definition. */
function tunableFields(draft, nodeTypes, actions) {
  if (draft.executor === "action") {
    if (!draft.skill) return [];
    const connectors = draft.connector ? [draft.connector] : Object.keys(actions);
    const out = new Map();
    for (const c of connectors) {
      for (const f of actions[c]?.[draft.skill]?.fields ?? []) {
        if (!out.has(f.name)) out.set(f.name, f);
      }
    }
    return [...out.values()];
  }
  const type = nodeTypes.find((t) => t.type === draft.executor);
  return type?.configSchema?.fields ?? [];
}

function emptyDraft() {
  return {
    key: "",
    executor: "action",
    label: "",
    description: "",
    icon: "bolt",
    color: "green",
    order: 100,
    enabled: true,
    connector: "",
    skill: "",
    fields: [],
  };
}

function FieldRow({ base, setting, onChange }) {
  const s = setting ?? {};
  const set = (patch) => onChange({ name: base.name, ...s, ...patch });
  const choices = base.options ?? (base.type === "boolean" ? ["true", "false"] : null);
  return (
    <div className="block-field">
      <div className="block-field__head">
        <code>{base.name}</code>
        <span className="block-field__type">{base.type}</span>
        {base.required ? <span className="badge badge--warn">required</span> : null}
      </div>
      <div className="block-field__grid">
        <label>
          Label
          <input
            value={s.label ?? ""}
            placeholder={base.name}
            onChange={(e) => set({ label: e.target.value })}
          />
        </label>
        <label>
          Default
          {choices ? (
            <select
              value={s.default === null || s.default === undefined ? "" : String(s.default)}
              onChange={(e) => set({ default: e.target.value === "" ? null : e.target.value })}
            >
              <option value="">(none)</option>
              {(s.options ?? choices).map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          ) : (
            <input
              value={s.default ?? ""}
              placeholder="e.g. {{trigger.subject}}"
              onChange={(e) => set({ default: e.target.value })}
            />
          )}
        </label>
        <label className="block-field__wide">
          Help text
          <input value={s.help ?? ""} onChange={(e) => set({ help: e.target.value })} />
        </label>
      </div>
      <div className="block-field__checks">
        <label className="check">
          <input
            type="checkbox"
            checked={Boolean(s.hidden)}
            onChange={(e) => set({ hidden: e.target.checked })}
          />
          Hide (always use the default)
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={Boolean(base.required || s.required)}
            disabled={base.required}
            onChange={(e) => set({ required: e.target.checked })}
          />
          Required
        </label>
      </div>
      {base.type === "select" && base.options?.length ? (
        <div className="block-field__options">
          <span>Offer only:</span>
          {base.options.map((o) => {
            const on = (s.options ?? base.options).includes(o);
            return (
              <label key={o} className="check">
                <input
                  type="checkbox"
                  checked={on}
                  onChange={(e) => {
                    const current = s.options ?? base.options;
                    const next = e.target.checked
                      ? base.options.filter((x) => x === o || current.includes(x))
                      : current.filter((x) => x !== o);
                    set({ options: next.length === base.options.length ? undefined : next });
                  }}
                />
                {o}
              </label>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

/** Settings that change nothing are left out, so the block stays tidy. */
function meaningful(field) {
  return Boolean(
    (field.label && field.label.trim()) ||
      (field.help && field.help.trim()) ||
      (field.default !== null && field.default !== undefined && String(field.default) !== "") ||
      field.hidden ||
      field.required ||
      field.options,
  );
}

function BlockEditor({ open, initial, catalog, meta, busy, error, onSave, onCancel }) {
  const isNew = !initial;
  const [draft, setDraft] = useState(emptyDraft());
  const [keyTouched, setKeyTouched] = useState(false);

  useEffect(() => {
    if (!open) return;
    setDraft(
      initial
        ? { ...initial, connector: initial.connector ?? "", skill: initial.skill ?? "" }
        : emptyDraft(),
    );
    setKeyTouched(false);
  }, [open, initial]);

  if (!open) return null;

  const actions = catalog.actions ?? {};
  const connectors = Object.keys(actions).sort();
  const skills = draft.connector
    ? Object.keys(actions[draft.connector] ?? {})
    : [...new Set(connectors.flatMap((c) => Object.keys(actions[c])))].sort();
  const fields = tunableFields(draft, catalog.nodeTypes ?? [], actions).filter(
    (f) => !(draft.executor === "action" && ["connectionId", "skill", "fields"].includes(f.name)),
  );
  const settingOf = (name) => draft.fields.find((f) => f.name === name);
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));

  function setField(next) {
    setDraft((d) => ({
      ...d,
      fields: [...d.fields.filter((f) => f.name !== next.name), next],
    }));
  }

  function submit(event) {
    event.preventDefault();
    const allowed = new Set(fields.map((f) => f.name));
    onSave({
      ...draft,
      order: Number(draft.order),
      connector: draft.executor === "action" ? draft.connector || null : null,
      skill: draft.executor === "action" ? draft.skill || null : null,
      fields: draft.fields
        .filter((f) => allowed.has(f.name) && meaningful(f))
        .map((f) => ({
          ...f,
          label: f.label?.trim() || null,
          help: f.help?.trim() || null,
          default: f.default === "" ? null : f.default ?? null,
        })),
    });
  }

  const executorText = EXECUTOR_TEXT[draft.executor];

  return (
    <div className="modal-backdrop">
      <form
        className="modal modal--wide"
        role="dialog"
        aria-modal="true"
        aria-label={isNew ? "New block" : `Edit ${initial.label}`}
        onSubmit={submit}
      >
        <header className="modal__header">
          <h2>{isNew ? "New block" : `Edit “${initial.label}”`}</h2>
          <p className="modal__subtitle">
            Blocks appear in every workflow editor. Saved workflows keep their own settings, so
            changes here only affect new steps.
          </p>
        </header>
        <ErrorNotice error={error} />

        <div className="block-editor">
          <div className="block-editor__form">
            {isNew ? (
              <fieldset className="template-picker">
                <legend>What it does</legend>
                <div className="block-executors">
                  {meta.executors.map((ex) => (
                    <label
                      key={ex}
                      className={`template-option${draft.executor === ex ? " template-option--selected" : ""}`}
                    >
                      <input
                        type="radio"
                        name="executor"
                        value={ex}
                        checked={draft.executor === ex}
                        onChange={() => set({ executor: ex, fields: [], connector: "", skill: "" })}
                      />
                      <span className="template-option__text">
                        <span className="template-option__name">{EXECUTOR_TEXT[ex].label}</span>
                        <span className="template-option__desc">{EXECUTOR_TEXT[ex].hint}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </fieldset>
            ) : (
              <p className="block-editor__executor">
                Runs as <strong>{executorText.label}</strong>: {executorText.hint}
              </p>
            )}

            <div className="block-editor__row">
              <label>
                Label
                <input
                  required
                  maxLength={60}
                  value={draft.label}
                  onChange={(e) =>
                    set({
                      label: e.target.value,
                      ...(isNew && !keyTouched ? { key: slugify(e.target.value) } : {}),
                    })
                  }
                />
              </label>
              <label>
                Key
                <input
                  value={draft.key}
                  disabled={!isNew}
                  maxLength={40}
                  pattern="[a-z][a-z0-9-]{1,39}"
                  title="Lowercase letters, digits and hyphens"
                  onChange={(e) => {
                    setKeyTouched(true);
                    set({ key: e.target.value });
                  }}
                />
              </label>
            </div>
            <label>
              Description
              <input
                maxLength={200}
                value={draft.description}
                placeholder="Shown under the name in the palette"
                onChange={(e) => set({ description: e.target.value })}
              />
            </label>

            <div className="block-editor__row">
              <div>
                <span className="block-editor__label">Icon</span>
                <div className="icon-picker" role="radiogroup" aria-label="Icon">
                  {meta.icons.map((name) => (
                    <button
                      key={name}
                      type="button"
                      role="radio"
                      aria-checked={draft.icon === name}
                      aria-label={name}
                      title={name}
                      className={`icon-picker__item${draft.icon === name ? " is-on" : ""}`}
                      style={colorVars(draft.color)}
                      onClick={() => set({ icon: name })}
                    >
                      <BlockIcon icon={name} />
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <span className="block-editor__label">Colour</span>
                <div className="color-picker" role="radiogroup" aria-label="Colour">
                  {meta.colors.map((name) => (
                    <button
                      key={name}
                      type="button"
                      role="radio"
                      aria-checked={draft.color === name}
                      aria-label={name}
                      title={name}
                      className={`color-picker__item${draft.color === name ? " is-on" : ""}`}
                      style={{ background: (BLOCK_COLORS[name] ?? BLOCK_COLORS.gray).main }}
                      onClick={() => set({ color: name })}
                    />
                  ))}
                </div>
              </div>
            </div>

            <div className="block-editor__row">
              <label>
                Order in palette
                <input
                  type="number"
                  value={draft.order}
                  onChange={(e) => set({ order: e.target.value })}
                />
              </label>
              <label className="check block-editor__enabled">
                <input
                  type="checkbox"
                  checked={draft.enabled}
                  disabled={draft.executor === "trigger"}
                  onChange={(e) => set({ enabled: e.target.checked })}
                />
                Show in the palette
              </label>
            </div>

            {draft.executor === "action" ? (
              <div className="block-editor__row">
                <label>
                  Connector
                  <select
                    value={draft.connector}
                    onChange={(e) => {
                      const connector = e.target.value;
                      const keepSkill =
                        !connector || Boolean(actions[connector]?.[draft.skill]);
                      set({ connector, skill: keepSkill ? draft.skill : "", fields: keepSkill ? draft.fields : [] });
                    }}
                  >
                    <option value="">Any account</option>
                    {connectors.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Skill
                  <select
                    value={draft.skill}
                    onChange={(e) => set({ skill: e.target.value, fields: [] })}
                  >
                    <option value="">Let the person choose</option>
                    {skills.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            ) : null}

            <h3 className="block-editor__heading">Form fields</h3>
            {fields.length === 0 ? (
              <p className="block-editor__muted">
                {draft.executor === "action"
                  ? "Choose a skill to set labels, defaults and hidden fields for its inputs."
                  : "This kind of block has no settings to tune."}
              </p>
            ) : (
              <div className="block-fields">
                {fields.map((f) => (
                  <FieldRow key={f.name} base={f} setting={settingOf(f.name)} onChange={setField} />
                ))}
              </div>
            )}
          </div>

          <aside className="block-editor__preview" aria-label="Preview">
            <span className="block-editor__label">Palette</span>
            <div className={`wf-block wf-block--${draft.executor}`} style={colorVars(draft.color)}>
              <span className="wf-block__icon">
                <BlockIcon icon={draft.icon} />
              </span>
              <span className="wf-block__text">
                <span className="wf-block__name">{draft.label || "Block name"}</span>
                {draft.description ? (
                  <span className="wf-block__hint">{draft.description}</span>
                ) : null}
              </span>
            </div>
            <span className="block-editor__label">On the canvas</span>
            <div className={`flow-node flow-node--${draft.executor}`} style={colorVars(draft.color)}>
              <div className="flow-node__head">
                <span className="flow-node__icon">
                  <BlockIcon icon={draft.icon} />
                </span>
                <span className="flow-node__type">{draft.label || "Block name"}</span>
              </div>
              <div className="flow-node__name">{draft.label || "Block name"}</div>
              <div className="flow-node__summary">
                {draft.executor === "action"
                  ? [draft.skill || "Skill chosen by the person", draft.connector].filter(Boolean).join(" · ")
                  : executorText.hint}
              </div>
            </div>
          </aside>
        </div>

        <footer className="modal__footer">
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={onCancel}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? "Saving…" : isNew ? "Create block" : "Save block"}
          </button>
        </footer>
      </form>
    </div>
  );
}

function ProviderEditor({ provider, catalog, colors, busy, error, onSave, onCancel }) {
  const [draft, setDraft] = useState(null);
  const [expanded, setExpanded] = useState(null);

  useEffect(() => {
    setDraft(provider ? structuredClone(provider) : null);
    setExpanded(null);
  }, [provider]);

  if (!provider || !draft) return null;
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const setOp = (skill, patch) =>
    setDraft((d) => ({
      ...d,
      operations: d.operations.map((o) => (o.skill === skill ? { ...o, ...patch } : o)),
    }));
  const inputsOf = (skill) => catalog.actions?.[provider.id]?.[skill]?.fields ?? [];

  function submit(event) {
    event.preventDefault();
    onSave({
      label: draft.label,
      description: draft.description,
      color: draft.color,
      order: Number(draft.order),
      enabled: draft.enabled,
      operations: draft.operations.map((o) => {
        const allowed = new Set(inputsOf(o.skill).map((f) => f.name));
        return {
          skill: o.skill,
          label: o.label,
          description: o.description,
          enabled: o.enabled,
          fields: (o.fields ?? [])
            .filter((f) => allowed.has(f.name) && meaningful(f))
            .map((f) => ({
              ...f,
              label: f.label?.trim() || null,
              help: f.help?.trim() || null,
              default: f.default === "" ? null : f.default ?? null,
            })),
        };
      }),
    });
  }

  const on = draft.operations.filter((o) => o.enabled).length;

  return (
    <div className="modal-backdrop">
      <form
        className="modal modal--wide"
        role="dialog"
        aria-modal="true"
        aria-label={`Edit ${provider.label}`}
        onSubmit={submit}
      >
        <header className="modal__header provider-editor__head">
          <ToolIcon id={provider.id} className="tool-icon nc-logo nc-logo--lg" />
          <div>
            <h2>{provider.label}</h2>
            <p className="modal__subtitle">
              What people see when they pick {provider.label} in a workflow. The actions themselves
              come from the Connector Service.
            </p>
          </div>
        </header>
        <ErrorNotice error={error} />

        <div className="block-editor__row">
          <label>
            Name
            <input
              required
              maxLength={60}
              value={draft.label}
              onChange={(e) => set({ label: e.target.value })}
            />
          </label>
          <label>
            Order in the list
            <input
              type="number"
              value={draft.order}
              onChange={(e) => set({ order: e.target.value })}
            />
          </label>
        </div>
        <label>
          Description
          <input
            maxLength={200}
            value={draft.description ?? ""}
            onChange={(e) => set({ description: e.target.value })}
          />
        </label>
        <div className="block-editor__row">
          <div>
            <span className="block-editor__label">Colour</span>
            <div className="color-picker" role="radiogroup" aria-label="Colour">
              {colors.map((name) => (
                <button
                  key={name}
                  type="button"
                  role="radio"
                  aria-checked={draft.color === name}
                  aria-label={name}
                  className={`color-picker__item${draft.color === name ? " is-on" : ""}`}
                  style={{ background: (BLOCK_COLORS[name] ?? BLOCK_COLORS.gray).main }}
                  onClick={() => set({ color: name })}
                />
              ))}
            </div>
          </div>
          <label className="check block-editor__enabled">
            <input
              type="checkbox"
              checked={draft.enabled}
              onChange={(e) => set({ enabled: e.target.checked })}
            />
            Offer {provider.label} in workflows
          </label>
        </div>

        <h3 className="block-editor__heading">
          Actions <span className="block-editor__muted">({on} of {draft.operations.length} on)</span>
        </h3>
        <ul className="op-list">
          {draft.operations.map((o) => {
            const inputs = inputsOf(o.skill);
            const open = expanded === o.skill;
            const tuned = (o.fields ?? []).filter(meaningful).length;
            return (
              <li key={o.skill} className={`op-row${o.enabled ? "" : " is-off"}`}>
                <div className="op-row__main">
                  <label className="switch">
                    <input
                      type="checkbox"
                      checked={o.enabled}
                      aria-label={`Offer ${o.label}`}
                      onChange={(e) => setOp(o.skill, { enabled: e.target.checked })}
                    />
                    <span className="switch__track" aria-hidden="true" />
                  </label>
                  <div className="op-row__inputs">
                    <input
                      aria-label={`Label for ${o.skill}`}
                      value={o.label ?? ""}
                      maxLength={60}
                      onChange={(e) => setOp(o.skill, { label: e.target.value })}
                    />
                    <input
                      aria-label={`Description for ${o.skill}`}
                      value={o.description ?? ""}
                      maxLength={200}
                      placeholder="Description"
                      onChange={(e) => setOp(o.skill, { description: e.target.value })}
                    />
                  </div>
                  <code className="op-row__skill">{o.skill}</code>
                  <button
                    type="button"
                    className="btn btn--small btn--ghost"
                    aria-expanded={open}
                    disabled={!inputs.length}
                    onClick={() => setExpanded(open ? null : o.skill)}
                  >
                    Fields{tuned ? ` (${tuned})` : ""}
                  </button>
                </div>
                {open ? (
                  <div className="block-fields op-row__fields">
                    {inputs.map((f) => (
                      <FieldRow
                        key={f.name}
                        base={f}
                        setting={(o.fields ?? []).find((x) => x.name === f.name)}
                        onChange={(next) =>
                          setOp(o.skill, {
                            fields: [...(o.fields ?? []).filter((x) => x.name !== next.name), next],
                          })
                        }
                      />
                    ))}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>

        <footer className="modal__footer">
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={onCancel}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? "Saving…" : "Save app"}
          </button>
        </footer>
      </form>
    </div>
  );
}

export default function WorkflowBlocks() {
  const { user } = useAuth();
  const [blocks, setBlocks] = useState(null);
  const [meta, setMeta] = useState({ icons: [], colors: [], executors: [] });
  const [catalog, setCatalog] = useState({ nodeTypes: [], actions: {} });
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(null); // null | "new" | block
  const [editorError, setEditorError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(null); // { kind: "delete" | "reset" | "reset-app", block }
  const [providers, setProviders] = useState([]);
  const [editingApp, setEditingApp] = useState(null);

  const isAdmin = user?.role === "super_admin";

  async function load() {
    const data = await api.blocks();
    setBlocks(data.blocks || []);
    setProviders(data.providers || []);
    setMeta({ icons: data.icons || [], colors: data.colors || [], executors: data.executors || [] });
  }

  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;
    (async () => {
      try {
        const [data, types] = await Promise.all([api.blocks(), api.nodeTypes()]);
        if (cancelled) return;
        setBlocks(data.blocks || []);
        setProviders(data.providers || []);
        setMeta({ icons: data.icons || [], colors: data.colors || [], executors: data.executors || [] });
        setCatalog({ nodeTypes: types.nodeTypes || [], actions: types.actions || {} });
      } catch (err) {
        if (!cancelled) {
          setError(err);
          setBlocks([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isAdmin]);

  const sorted = useMemo(
    () => [...(blocks ?? [])].filter((b) => b.executor !== "action").sort((a, b) => a.order - b.order || a.label.localeCompare(b.label)),
    [blocks],
  );

  if (!isAdmin) {
    return (
      <div className="page">
        <header className="page__header">
          <h1>Workflow blocks</h1>
        </header>
        <p className="empty-state">Only a super admin can manage workflow blocks.</p>
      </div>
    );
  }

  async function save(body) {
    setBusy(true);
    setEditorError(null);
    try {
      if (editing === "new") await api.createBlock(body);
      else await api.updateBlock(editing.key, body);
      setEditing(null);
      await load();
    } catch (err) {
      setEditorError(err);
    } finally {
      setBusy(false);
    }
  }

  async function toggle(block) {
    setError(null);
    try {
      await api.updateBlock(block.key, { ...block, enabled: !block.enabled });
      await load();
    } catch (err) {
      setError(err);
    }
  }

  async function saveApp(body) {
    setBusy(true);
    setEditorError(null);
    try {
      await api.updateProvider(editingApp.id, body);
      setEditingApp(null);
      await load();
    } catch (err) {
      setEditorError(err);
    } finally {
      setBusy(false);
    }
  }

  async function toggleApp(provider) {
    setError(null);
    try {
      await api.updateProvider(provider.id, {
        label: provider.label,
        description: provider.description,
        color: provider.color,
        order: provider.order,
        enabled: !provider.enabled,
        operations: provider.operations.map(({ skill, label, description, enabled, fields }) => ({
          skill,
          label,
          description,
          enabled,
          fields,
        })),
      });
      await load();
    } catch (err) {
      setError(err);
    }
  }

  async function confirmPending() {
    const { kind, block } = pending;
    setPending(null);
    setError(null);
    try {
      if (kind === "delete") await api.deleteBlock(block.key);
      else if (kind === "reset-app") await api.resetProvider(block.id);
      else await api.resetBlock(block.key);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err : new Error("That did not work"));
    }
  }

  if (blocks === null) return <div className="page-status">Loading blocks…</div>;

  return (
    <div className="page blocks-page">
      <header className="page__header workflows__header">
        <div>
          <h1>Workflow blocks</h1>
          <p className="page__subtitle">
            What people can add to a workflow: logic steps, and the apps with their actions.
            Changes apply to everyone right away; saved workflows keep working.
          </p>
        </div>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => {
            setEditorError(null);
            setEditing("new");
          }}
        >
          <span aria-hidden="true" className="btn__plus">+</span>
          New logic block
        </button>
      </header>
      <ErrorNotice error={error} />

      <h2 className="blocks-page__section">Logic</h2>

      <ul className="block-list" data-testid="block-list">
        {sorted.map((block) => (
          <li
            key={block.key}
            className={`block-row${block.enabled ? "" : " is-off"}`}
            data-testid="block-row"
            style={colorVars(block.color)}
          >
            <span className="block-row__icon">
              <BlockIcon icon={block.icon} size={18} />
            </span>
            <div className="block-row__main">
              <div className="block-row__title">
                <strong>{block.label}</strong>
                <code>{block.key}</code>
                {block.builtin ? <span className="badge badge--soon">Built-in</span> : null}
              </div>
              <div className="block-row__meta">
                <span className="block-row__executor">{EXECUTOR_TEXT[block.executor]?.label}</span>
                {block.connector || block.skill ? (
                  <span>{[block.connector, block.skill].filter(Boolean).join(" · ")}</span>
                ) : null}
                {block.description ? <span>{block.description}</span> : null}
              </div>
            </div>
            <label className="switch" title={block.executor === "trigger" ? "The trigger is always on" : ""}>
              <input
                type="checkbox"
                checked={block.enabled}
                disabled={block.executor === "trigger"}
                aria-label={`Show ${block.label} in the palette`}
                onChange={() => toggle(block)}
              />
              <span className="switch__track" aria-hidden="true" />
            </label>
            <div className="block-row__actions">
              <button
                type="button"
                className="btn btn--small"
                onClick={() => {
                  setEditorError(null);
                  setEditing(block);
                }}
              >
                Edit
              </button>
              {block.builtin ? (
                <button
                  type="button"
                  className="btn btn--small btn--ghost"
                  onClick={() => setPending({ kind: "reset", block })}
                >
                  Reset
                </button>
              ) : (
                <button
                  type="button"
                  className="btn btn--small btn--ghost btn--danger-text"
                  onClick={() => setPending({ kind: "delete", block })}
                >
                  Delete
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>

      <h2 className="blocks-page__section">Apps</h2>
      <p className="blocks-page__hint">
        Each app lists the actions the Connector Service offers. Rename them, switch them off, or
        preset and hide their fields.
      </p>
      <ul className="block-list" data-testid="app-list">
        {providers.map((p) => {
          const on = p.operations.filter((o) => o.enabled).length;
          return (
            <li
              key={p.id}
              className={`block-row${p.enabled ? "" : " is-off"}`}
              data-testid="app-row"
              style={colorVars(p.color)}
            >
              <span className="block-row__icon block-row__icon--logo">
                <ToolIcon id={p.id} className="tool-icon nc-logo" />
              </span>
              <div className="block-row__main">
                <div className="block-row__title">
                  <strong>{p.label}</strong>
                  <code>{p.id}</code>
                </div>
                <div className="block-row__meta">
                  <span className="block-row__executor">
                    {on} of {p.operations.length} actions on
                  </span>
                  {p.description ? <span>{p.description}</span> : null}
                </div>
              </div>
              <label className="switch">
                <input
                  type="checkbox"
                  checked={p.enabled}
                  aria-label={`Offer ${p.label} in workflows`}
                  onChange={() => toggleApp(p)}
                />
                <span className="switch__track" aria-hidden="true" />
              </label>
              <div className="block-row__actions">
                <button
                  type="button"
                  className="btn btn--small"
                  aria-label={`Edit ${p.label}`}
                  onClick={() => {
                    setEditorError(null);
                    setEditingApp(p);
                  }}
                >
                  Edit
                </button>
                <button
                  type="button"
                  className="btn btn--small btn--ghost"
                  aria-label={`Reset ${p.label}`}
                  onClick={() => setPending({ kind: "reset-app", block: p })}
                >
                  Reset
                </button>
              </div>
            </li>
          );
        })}
        {providers.length === 0 ? (
          <li className="empty-state">
            No apps yet: the Connector Service could not be reached.
          </li>
        ) : null}
      </ul>

      <ProviderEditor
        provider={editingApp}
        catalog={catalog}
        colors={meta.colors}
        busy={busy}
        error={editorError}
        onSave={saveApp}
        onCancel={() => setEditingApp(null)}
      />

      <BlockEditor
        open={editing !== null}
        initial={editing === "new" ? null : editing}
        catalog={catalog}
        meta={meta}
        busy={busy}
        error={editorError}
        onSave={save}
        onCancel={() => setEditing(null)}
      />

      {pending ? (
        <div className="modal-backdrop">
          <ConfirmDialog
            open
            title={
              pending.kind === "delete"
                ? "Delete block"
                : pending.kind === "reset-app"
                  ? "Reset app"
                  : "Reset block"
            }
            message={
              pending.kind === "delete"
                ? `Delete “${pending.block.label}”? Workflows that already use it keep working.`
                : `Put “${pending.block.label}” back to how it shipped? Your changes to it are lost.`
            }
            confirmLabel={
              pending.kind === "delete"
                ? "Delete block"
                : pending.kind === "reset-app"
                  ? "Reset app"
                  : "Reset block"
            }
            danger={pending.kind === "delete"}
            onConfirm={confirmPending}
            onCancel={() => setPending(null)}
          />
        </div>
      ) : null}
    </div>
  );
}
