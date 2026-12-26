import { useEffect, useState } from "react";
import { fieldSettings, groupOperations, isModelConnector, splitList } from "./blocks.js";
import { toolMeta } from "../tools/meta.js";
import { RefInput } from "./RefInput.jsx";

const REFERENCE_FIELDS = new Set(["field", "result"]);

// Fallback labels and help for the node types' own fields, used when the
// node's block (from the database) does not set them.
const FIELD_TEXT = {
  source: { label: "Source", help: "The event that starts this workflow." },
  field: {
    label: "Field to check",
    help: "Insert email fields with the picker below, e.g. {{trigger.subject}}.",
  },
  operator: { label: "Operator" },
  value: { label: "Value (keyword)", help: "Not case-sensitive." },
  result: {
    label: "Result message",
    help: "Recorded in the run when the workflow ends here.",
  },
};

function ReferencePicker({ name, references, value, onPick }) {
  if (!references.length) return null;
  return (
    <select
      aria-label={`Insert reference into ${name}`}
      value=""
      onChange={(e) => {
        if (e.target.value) onPick(`${value ?? ""}${e.target.value}`);
      }}
    >
      <option value="">Insert reference…</option>
      {references.map((ref) => (
        <option key={ref} value={ref}>
          {ref}
        </option>
      ))}
    </select>
  );
}

function Field({
  id,
  name,
  label: text,
  help,
  type,
  required,
  options,
  hint,
  value,
  onChange,
}) {
  // One child only: the app's label style lays children out in a column.
  const label = (
    <span>
      {text ?? name}
      {required ? <span className="node-form__req"> *</span> : null}
    </span>
  );
  let control;
  if (type === "select" || type === "boolean") {
    const list = type === "boolean" ? ["", "true", "false"] : options || [];
    control = (
      <select
        id={id}
        value={value ?? ""}
        required={required}
        onChange={(e) => onChange(e.target.value)}
      >
        {list.map((o) => (
          <option key={o} value={o}>
            {o === "" ? "(not set)" : o}
          </option>
        ))}
      </select>
    );
  } else if (type === "longtext") {
    control = (
      <RefInput multiline id={id} rows={4} value={value ?? ""} required={required} onChange={onChange} />
    );
  } else {
    control = (
      <RefInput id={id} value={value ?? ""} required={required} placeholder={hint} onChange={onChange} />
    );
  }
  return (
    <div className="node-form__field">
      <label htmlFor={id}>{label}</label>
      {control}
      {help ? <small className="node-form__help">{help}</small> : null}
    </div>
  );
}

function ActionFields({
  node,
  block,
  actions,
  connections,
  references,
  onChange,
}) {
  const config = node.config;
  // A block can preset the connector and the skill: offer only the accounts
  // that can do it, and keep the skill fixed.
  const lockedSkill = block?.executor === "action" ? block.skill : null;
  const usable = connections.filter((c) => {
    if (block?.connector && c.connector !== block.connector) return false;
    if (lockedSkill && !actions?.[c.connector]?.[lockedSkill]) return false;
    return true;
  });
  const connection = connections.find((c) => c.id === config.connectionId);
  const skills = connection
    ? lockedSkill
      ? [lockedSkill]
      : Object.keys(actions?.[connection.connector] ?? {})
    : [];
  const skill = connection
    ? actions?.[connection.connector]?.[config.skill]
    : null;
  const values = config.fields ?? {};

  return (
    <>
      <div className="node-form__field">
        <label htmlFor={`${node.id}-connection`}>
          Connection <span className="node-form__muted">(account)</span>
        </label>
        <select
          id={`${node.id}-connection`}
          value={config.connectionId ?? ""}
          onChange={(e) => {
            // Keep a prepared skill and its fields when the new connection supports them.
            const next = connections.find((c) => c.id === e.target.value);
            const keep = Boolean(
              lockedSkill ||
              (next && actions?.[next.connector]?.[config.skill]),
            );
            onChange({
              ...config,
              connectionId: e.target.value,
              skill: keep ? config.skill : "",
              fields: keep ? values : {},
            });
          }}
        >
          <option value="">(choose a connection)</option>
          {usable.map((c) => (
            <option key={c.id} value={c.id}>
              {(c.accountLabel || c.id) + ` (${c.connector})`}
            </option>
          ))}
        </select>
      </div>
      <div className="node-form__field">
        <label htmlFor={`${node.id}-skill`}>
          Skill <span className="node-form__muted">(what to do)</span>
        </label>
        <select
          id={`${node.id}-skill`}
          value={config.skill ?? ""}
          disabled={!connection || Boolean(lockedSkill)}
          onChange={(e) =>
            onChange({ ...config, skill: e.target.value, fields: {} })
          }
        >
          <option value="">(choose a skill)</option>
          {skills.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>
      {block?.connector && usable.length === 0 ? (
        <small className="node-form__help">
          No {block.connector} account is connected yet. Connect one under
          Connected Apps.
        </small>
      ) : null}
      {skill
        ? skill.fields.map((f) => {
            const settings = fieldSettings(block, f.name);
            if (settings?.hidden) return null;
            const hint =
              f.type === "list"
                ? "comma-separated"
                : f.type === "datetime"
                  ? "date and time"
                  : undefined;
            const textual = f.type === "text" || f.type === "longtext";
            return (
              <div key={f.name} className="node-form__group">
                <Field
                  id={`${node.id}-field-${f.name}`}
                  name={f.name}
                  label={settings?.label ?? undefined}
                  type={
                    f.type === "datetime" ||
                    f.type === "list" ||
                    f.type === "number"
                      ? "text"
                      : f.type
                  }
                  required={f.required || Boolean(settings?.required)}
                  hint={hint}
                  help={settings?.help ?? f.note}
                  value={values[f.name]}
                  onChange={(v) =>
                    onChange({ ...config, fields: { ...values, [f.name]: v } })
                  }
                />
                {textual ? (
                  <ReferencePicker
                    name={f.name}
                    references={references}
                    value={values[f.name]}
                    onPick={(v) =>
                      onChange({
                        ...config,
                        fields: { ...values, [f.name]: v },
                      })
                    }
                  />
                ) : null}
              </div>
            );
          })
        : null}
    </>
  );
}

/**
 * An app step (n8n style): the app is fixed, so the form asks which of its
 * accounts to use and which operation to run, then that operation's inputs.
 * Inputs come from the catalog; labels, help, defaults and hidden fields from
 * the operation's settings in the database.
 */
function AppActionFields({ node, provider, actions, connections, references, onChange, onRename }) {
  const config = node.config;
  const values = config.fields ?? {};
  const accounts = connections.filter((c) => c.connector === provider.id);
  const operations = provider.operations.filter(
    (o) => o.enabled !== false || o.skill === config.skill,
  );
  const operation = provider.operations.find((o) => o.skill === config.skill) ?? null;
  const inputs = actions?.[provider.id]?.[config.skill]?.fields ?? [];

  function setValue(name, value) {
    onChange({ ...config, fields: { ...values, [name]: value } });
  }

  return (
    <>
      <div className="node-form__field">
        <label htmlFor={`${node.id}-connection`}>
          Connection <span className="node-form__muted">({provider.label} account)</span>
        </label>
        <select
          id={`${node.id}-connection`}
          value={config.connectionId ?? ""}
          onChange={(e) => onChange({ ...config, connectionId: e.target.value })}
        >
          <option value="">(choose an account)</option>
          {accounts.map((c) => (
            <option key={c.id} value={c.id}>
              {c.accountLabel || c.id}
            </option>
          ))}
        </select>
        {accounts.length === 0 ? (
          <small className="node-form__help">
            No {provider.label} account is connected yet.{" "}
            <a href={`/connected-apps/${provider.id}/accounts`} target="_blank" rel="noreferrer">
              Connect one
            </a>
            .
          </small>
        ) : null}
      </div>
      <div className="node-form__field">
        <label htmlFor={`${node.id}-skill`}>Operation</label>
        <select
          id={`${node.id}-skill`}
          value={config.skill ?? ""}
          onChange={(e) => {
            const next = provider.operations.find((o) => o.skill === e.target.value);
            const fields = {};
            for (const f of next?.fields ?? []) {
              if (f.default !== null && f.default !== undefined) fields[f.name] = f.default;
            }
            onChange({ ...config, skill: e.target.value, fields });
            // A step still named after its old action takes the new one's name.
            if (next && onRename && (node.name === operation?.label || node.name === provider.label)) {
              onRename(next.label);
            }
          }}
        >
          {config.skill ? null : <option value="">(choose an operation)</option>}
          {groupOperations(operations).map((g) => (
            <optgroup key={g.group} label={g.group}>
              {g.operations.map((o) => (
                <option key={o.skill} value={o.skill}>
                  {o.label}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
        {operation?.description ? (
          <small className="node-form__help">{operation.description}</small>
        ) : null}
      </div>
      {inputs.map((f) => {
        const settings = fieldSettings(operation, f.name);
        if (settings?.hidden) return null;
        const hint =
          f.type === "list" ? "comma-separated" : f.type === "datetime" ? "date and time" : undefined;
        const textual = f.type === "text" || f.type === "longtext";
        return (
          <div key={f.name} className="node-form__group">
            <Field
              id={`${node.id}-field-${f.name}`}
              name={f.name}
              label={settings?.label ?? undefined}
              type={f.type === "datetime" || f.type === "list" || f.type === "number" ? "text" : f.type}
              required={f.required || Boolean(settings?.required)}
              hint={hint}
              help={settings?.help ?? f.note}
              value={values[f.name]}
              onChange={(v) => setValue(f.name, v)}
            />
            {textual ? (
              <ReferencePicker
                name={f.name}
                references={references}
                value={values[f.name]}
                onPick={(v) => setValue(f.name, v)}
              />
            ) : null}
          </div>
        );
      })}
    </>
  );
}

const AGENT_TEXT = {
  system: {
    label: "Instructions",
    help: "Who the agent is and the rules it follows. Applies to every run.",
  },
  prompt: {
    label: "Task",
    help: "What to do this time. Insert email fields, e.g. {{trigger.text}}.",
  },
  outputFields: {
    label: "Answer fields",
    help: "Names the agent must fill in, comma-separated, e.g. category, reply.",
  },
  maxTurns: { label: "Most turns", help: "How many times it may call the model (1 to 10)." },
  temperature: { label: "Temperature", help: "0 to 2. Lower is steadier. Leave empty for the model's default." },
};

/** Paste a key to connect a model provider without leaving the dialog. */
function ConnectKey({ provider, onConnectKey }) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function connect() {
    if (!key.trim()) return;
    setBusy(true);
    setError("");
    try {
      await onConnectKey(provider.id, key.trim());
      setKey("");
    } catch (err) {
      setError(err?.message ?? "Could not connect");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="agent-key">
      <label htmlFor={`key-${provider.id}`}>{provider.label} API key</label>
      <div className="agent-key__row">
        <input
          id={`key-${provider.id}`}
          type="password"
          autoComplete="off"
          placeholder="Paste your API key"
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
        <button type="button" className="btn" disabled={busy || !key.trim()} onClick={connect}>
          {busy ? "Checking…" : "Connect"}
        </button>
      </div>
      <small className="node-form__help">
        Checked with {provider.label}, then stored encrypted. Runs are billed to this key.
      </small>
      {error ? (
        <small className="node-form__error" role="alert">
          {error}
        </small>
      ) : null}
    </div>
  );
}

/** The models an account can use, fetched once per account. */
function useModels(connectionId, loadModels) {
  const [state, setState] = useState({ id: null, models: [], status: "idle" });
  useEffect(() => {
    if (!connectionId || !loadModels) return undefined;
    let cancelled = false;
    setState({ id: connectionId, models: [], status: "loading" });
    loadModels(connectionId).then(
      (models) => !cancelled && setState({ id: connectionId, models, status: "ready" }),
      () => !cancelled && setState({ id: connectionId, models: [], status: "error" }),
    );
    return () => {
      cancelled = true;
    };
  }, [connectionId, loadModels]);
  return state.id === connectionId ? state : { models: [], status: connectionId ? "loading" : "idle" };
}

/**
 * The apps the agent may use: each connected account's enabled operations.
 * Write operations are marked, since the agent decides when to use them.
 */
function ToolPicker({ config, providers, connections, onChange }) {
  const picked = config.tools ?? [];
  const isPicked = (connectionId, skill) =>
    picked.some((t) => t.connectionId === connectionId && t.skill === skill);
  function toggle(connectionId, skill) {
    const tools = isPicked(connectionId, skill)
      ? picked.filter((t) => !(t.connectionId === connectionId && t.skill === skill))
      : [...picked, { connectionId, skill }];
    onChange({ ...config, tools });
  }
  const accounts = connections
    .filter((c) => c.status !== "disconnected" && !isModelConnector(c.connector, providers))
    .map((c) => ({ connection: c, provider: providers.find((p) => p.id === c.connector && p.enabled !== false) }))
    .filter((a) => a.provider);

  return (
    <fieldset className="node-form__field agent-tools">
      <legend>
        Tools <span className="node-form__muted">({picked.length} chosen)</span>
      </legend>
      <small className="node-form__help">
        What the agent may do in your apps. It decides when. Tick a sending action only if it should send on its own.
      </small>
      {accounts.length === 0 ? (
        <small className="node-form__help">No apps connected yet. The agent can still read and answer.</small>
      ) : null}
      {accounts.map(({ connection, provider }) => {
        const ops = provider.operations.filter((o) => o.enabled !== false);
        const count = ops.filter((o) => isPicked(connection.id, o.skill)).length;
        return (
          <details key={connection.id} className="agent-tools__app" open={count > 0}>
            <summary>
              <strong>{provider.label}</strong>
              <span className="node-form__muted"> · {connection.accountLabel || connection.id}</span>
              {count ? <span className="agent-tools__count">{count}</span> : null}
            </summary>
            {groupOperations(ops).map((g) => (
              <div key={g.group} className="agent-tools__group">
                {g.operations.map((o) => (
                  <label key={o.skill} className="agent-tools__op">
                    <input
                      type="checkbox"
                      checked={isPicked(connection.id, o.skill)}
                      onChange={() => toggle(connection.id, o.skill)}
                      aria-label={`${provider.label} ${connection.accountLabel || ""}: ${o.label}`.replace(/\s+/g, " ")}
                    />
                    <span>{o.label}</span>
                    {o.writes ? <span className="agent-tools__writes">changes data</span> : null}
                  </label>
                ))}
              </div>
            ))}
          </details>
        );
      })}
      {picked
        .filter((t) => !connections.some((c) => c.id === t.connectionId))
        .map((t) => (
          <p key={`${t.connectionId}-${t.skill}`} className="node-form__help">
            {t.skill} uses an account that is no longer connected.{" "}
            <button type="button" className="btn btn--small btn--ghost" onClick={() => toggle(t.connectionId, t.skill)}>
              Remove
            </button>
          </p>
        ))}
    </fieldset>
  );
}

/**
 * An AI agent step: which model account and model, what it is told, the
 * apps it may use, and the answer fields later steps can refer to.
 */
function AgentFields({ node, block, providers, connections, references, onChange, onConnectKey, loadModels }) {
  const config = node.config ?? {};
  const provider = node.provider ? providers.find((p) => p.id === node.provider) ?? { id: node.provider, label: toolMeta(node.provider).name } : null;
  const accounts = connections.filter((c) =>
    provider ? c.connector === provider.id : isModelConnector(c.connector, providers),
  );
  const { models, status } = useModels(config.connectionId, loadModels);
  const text = (name) => ({
    label: fieldSettings(block, name)?.label ?? AGENT_TEXT[name].label,
    help: fieldSettings(block, name)?.help ?? AGENT_TEXT[name].help,
    hidden: Boolean(fieldSettings(block, name)?.hidden),
  });
  const set = (patch) => onChange({ ...config, ...patch });
  const listId = `${node.id}-models`;

  return (
    <>
      <div className="node-form__field">
        <label htmlFor={`${node.id}-connection`}>
          Account <span className="node-form__muted">({provider ? `${provider.label} key` : "model provider"})</span>
        </label>
        <select
          id={`${node.id}-connection`}
          value={config.connectionId ?? ""}
          onChange={(e) => set({ connectionId: e.target.value })}
        >
          <option value="">(choose an account)</option>
          {accounts.map((c) => (
            <option key={c.id} value={c.id}>
              {c.accountLabel || c.id}
              {provider ? "" : ` (${toolMeta(c.connector).name})`}
            </option>
          ))}
        </select>
        {accounts.length === 0 && provider && onConnectKey ? (
          <ConnectKey provider={provider} onConnectKey={onConnectKey} />
        ) : null}
        {accounts.length === 0 && !provider ? (
          <small className="node-form__help">
            Connect Anthropic, OpenAI or Gemini under Connected Apps first.
          </small>
        ) : null}
      </div>

      <div className="node-form__field">
        <label htmlFor={`${node.id}-model`}>
          Model<span className="node-form__req"> *</span>
        </label>
        <input
          id={`${node.id}-model`}
          list={listId}
          value={config.model ?? ""}
          placeholder={status === "loading" ? "Loading models…" : "Choose or type a model id"}
          disabled={!config.connectionId}
          onChange={(e) => set({ model: e.target.value.trim() })}
        />
        <datalist id={listId}>
          {models.map((m) => (
            <option key={m.id} value={m.id}>
              {m.label}
            </option>
          ))}
        </datalist>
        {status === "error" ? (
          <small className="node-form__help">Could not list the models. Type a model id instead.</small>
        ) : status === "ready" && models.length ? (
          <small className="node-form__help">{models.length} models available with this key.</small>
        ) : null}
      </div>

      {["system", "prompt"].map((name) =>
        text(name).hidden ? null : (
          <div key={name} className="node-form__group">
            <Field
              id={`${node.id}-${name}`}
              name={name}
              label={text(name).label}
              help={text(name).help}
              type="longtext"
              required={name === "prompt"}
              value={config[name]}
              onChange={(v) => set({ [name]: v })}
            />
            <ReferencePicker
              name={name}
              references={references}
              value={config[name]}
              onPick={(v) => set({ [name]: v })}
            />
          </div>
        ),
      )}

      <ToolPicker config={config} providers={providers} connections={connections} onChange={onChange} />

      {text("outputFields").hidden ? null : (
        <AnswerFields
          id={`${node.id}-outputFields`}
          {...text("outputFields")}
          value={config.outputFields ?? []}
          nodeId={node.id}
          onChange={(list) => set({ outputFields: list })}
        />
      )}

      <details className="node-form__advanced">
        <summary>Advanced</summary>
        {["maxTurns", "temperature"].map((name) =>
          text(name).hidden ? null : (
            <Field
              key={name}
              id={`${node.id}-${name}`}
              name={name}
              label={text(name).label}
              help={text(name).help}
              type="text"
              value={config[name] ?? ""}
              onChange={(v) => set({ [name]: v.trim() === "" ? "" : v.trim() })}
            />
          ),
        )}
      </details>
    </>
  );
}

/** Comma-separated names, kept as typed until the field loses focus. */
function AnswerFields({ id, label, help, value, nodeId, onChange }) {
  const [draft, setDraft] = useState(value.join(", "));
  useEffect(() => setDraft(value.join(", ")), [value]);
  return (
    <div className="node-form__field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={draft}
        placeholder="e.g. category, reply"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={() => onChange(splitList(draft))}
      />
      <small className="node-form__help">
        {help}
        {value.length && !String(help ?? "").includes("{{") ? (
          <>
            {" "}
            Later steps use <code>{`{{${nodeId}.${value[0]}}}`}</code>.
          </>
        ) : null}
      </small>
    </div>
  );
}

/**
 * The settings form for one node. Generic fields come from the node type's
 * `configSchema`; an action's skill fields come from the connector's allow-list.
 */
export function NodeForm({
  node,
  block = null,
  provider = null,
  nodeTypes,
  actions,
  connections,
  references,
  onChange,
  onRename,
  providers = [],
  onConnectKey = null,
  loadModels = null,
}) {
  const nodeType = nodeTypes.find((t) => t.type === node.type);
  const config = node.config ?? {};
  const manualTrigger = node.type === "trigger" && config.source === "manual";

  return (
    <form
      className="node-form"
      aria-label={`Settings for ${node.name}`}
      onSubmit={(e) => e.preventDefault()}
    >
      <div className="node-form__field">
        <label htmlFor={`${node.id}-name`}>Name</label>
        <input
          id={`${node.id}-name`}
          value={node.name ?? ""}
          maxLength={100}
          onChange={(e) => onRename(e.target.value)}
        />
      </div>
      {/* A manual trigger hands nothing on, and nothing comes after an End. */}
      {manualTrigger || node.type === "end" ? null : (
        <p className="node-form__id">
          Later steps refer to this one as <code>{`{{${node.id}.…}}`}</code>
        </p>
      )}

      {node.type === "trigger" ? (
        // What starts the flow is chosen when the trigger is added; to change
        // it, delete the trigger and pick another. Only the name is editable.
        manualTrigger ? null : (
          <p className="node-form__help node-form__trigger">
            Starts when a new email arrives
            {node.provider ? ` in ${toolMeta(node.provider).name}` : ""}.
          </p>
        )
      ) : node.type === "agent" ? (
        <AgentFields
          node={node}
          block={block}
          providers={providers}
          connections={connections}
          references={references}
          onChange={onChange}
          onConnectKey={onConnectKey}
          loadModels={loadModels}
        />
      ) : node.type === "action" && provider ? (
        <AppActionFields
          node={node}
          provider={provider}
          actions={actions}
          connections={connections}
          references={references}
          onChange={onChange}
          onRename={onRename}
        />
      ) : node.type === "action" ? (
        <ActionFields
          node={node}
          block={block}
          actions={actions}
          connections={connections}
          references={references}
          onChange={onChange}
        />
      ) : (
        (nodeType?.configSchema?.fields ?? []).map((f) => {
          const settings = fieldSettings(block, f.name);
          if (settings?.hidden) return null;
          return (
            <div key={f.name} className="node-form__group">
              <Field
                id={`${node.id}-${f.name}`}
                name={f.name}
                label={settings?.label ?? FIELD_TEXT[f.name]?.label}
                help={settings?.help ?? FIELD_TEXT[f.name]?.help}
                type={f.type}
                required={f.required || Boolean(settings?.required)}
                options={settings?.options ?? f.options}
                value={config[f.name]}
                onChange={(v) => onChange({ ...config, [f.name]: v })}
              />
              {REFERENCE_FIELDS.has(f.name) ? (
                <ReferencePicker
                  name={f.name}
                  references={references}
                  value={config[f.name]}
                  onPick={(v) => onChange({ ...config, [f.name]: v })}
                />
              ) : null}
            </div>
          );
        })
      )}
    </form>
  );
}
