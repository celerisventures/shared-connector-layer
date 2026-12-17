const REFERENCE_FIELDS = new Set(["field", "result"]);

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

function Field({ id, name, type, required, options, hint, value, onChange }) {
  // One child only: the app's label style lays children out in a column.
  const label = (
    <span>
      {name}
      {required ? " *" : ""}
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
      <textarea
        id={id}
        rows={4}
        value={value ?? ""}
        required={required}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  } else {
    control = (
      <input
        id={id}
        value={value ?? ""}
        required={required}
        placeholder={hint}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  }
  return (
    <div className="node-form__field">
      <label htmlFor={id}>{label}</label>
      {control}
    </div>
  );
}

function ActionFields({ node, actions, connections, references, onChange }) {
  const config = node.config;
  const connection = connections.find((c) => c.id === config.connectionId);
  const skills = connection ? Object.keys(actions?.[connection.connector] ?? {}) : [];
  const skill = connection ? actions?.[connection.connector]?.[config.skill] : null;
  const values = config.fields ?? {};

  return (
    <>
      <div className="node-form__field">
        <label htmlFor={`${node.id}-connection`}>connection</label>
        <select
          id={`${node.id}-connection`}
          value={config.connectionId ?? ""}
          onChange={(e) => {
            // Keep a prepared skill and its fields when the new connection supports them.
            const next = connections.find((c) => c.id === e.target.value);
            const keep = Boolean(next && actions?.[next.connector]?.[config.skill]);
            onChange({
              ...config,
              connectionId: e.target.value,
              skill: keep ? config.skill : "",
              fields: keep ? values : {},
            });
          }}
        >
          <option value="">(choose a connection)</option>
          {connections.map((c) => (
            <option key={c.id} value={c.id}>
              {(c.accountLabel || c.id) + ` (${c.connector})`}
            </option>
          ))}
        </select>
      </div>
      <div className="node-form__field">
        <label htmlFor={`${node.id}-skill`}>skill</label>
        <select
          id={`${node.id}-skill`}
          value={config.skill ?? ""}
          disabled={!connection}
          onChange={(e) => onChange({ ...config, skill: e.target.value, fields: {} })}
        >
          <option value="">(choose a skill)</option>
          {skills.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>
      {skill
        ? skill.fields.map((f) => {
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
                  type={f.type === "datetime" || f.type === "list" || f.type === "number" ? "text" : f.type}
                  required={f.required}
                  hint={hint}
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
                      onChange({ ...config, fields: { ...values, [f.name]: v } })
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
 * The settings form for one node. Generic fields come from the node type's
 * `configSchema`; an action's skill fields come from the connector's allow-list.
 */
export function NodeForm({
  node,
  nodeTypes,
  actions,
  connections,
  references,
  onChange,
  onRename,
}) {
  const nodeType = nodeTypes.find((t) => t.type === node.type);
  const config = node.config ?? {};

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
      <p className="node-form__id">
        id: <code>{node.id}</code> ({nodeType?.label ?? node.type})
      </p>

      {node.type === "action" ? (
        <ActionFields
          node={node}
          actions={actions}
          connections={connections}
          references={references}
          onChange={onChange}
        />
      ) : (
        (nodeType?.configSchema?.fields ?? []).map((f) => (
          <div key={f.name} className="node-form__group">
            <Field
              id={`${node.id}-${f.name}`}
              name={f.name}
              type={f.type}
              required={f.required}
              options={f.options}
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
        ))
      )}
    </form>
  );
}
