/**
 * What a trigger hands to the rest of the flow.
 *
 * A trigger's source says which kind of event starts the run; the Connector
 * Service's catalog says what that event looks like. Only the mapping from a
 * source to its result type is Bridge's to know, so only that is written here
 * — never the fields, which would go stale the moment the service adds one.
 */

/**
 * Trigger source → the catalog type its event is, and the apps it can come
 * from. "manual" has no event: the run starts when someone clicks Run.
 */
export const TRIGGER_SOURCES = {
  email: { type: "EmailMessage", label: "New email", connectors: ["gmail", "outlook"] },
  manual: { type: null, label: "Run manually", connectors: [] },
};

/** The trigger fields a run of this source cannot do without. */
export const REQUIRED_TRIGGER_FIELDS = {
  email: ["id", "sender", "subject", "text"],
  manual: [],
};

export const TRIGGER_SOURCE_NAMES = Object.keys(TRIGGER_SOURCES);

export function triggerType(source) {
  return TRIGGER_SOURCES[source]?.type ?? null;
}

/**
 * The fields `{{trigger.…}}` may use, from the catalog.
 *
 * `null` when they cannot be told (an unknown source, or a catalog that does
 * not describe the type) so a caller can skip the check rather than reject
 * every reference.
 */
export function triggerFields(catalog, source = "email") {
  const type = triggerType(source);
  if (!type) return null;
  const fields = catalog?.fieldsOf?.(type) ?? [];
  return fields.length ? fields.map((field) => field.name) : null;
}

/** The trigger's source, from the flow itself. */
export function sourceOf(flow) {
  const trigger = (flow?.nodes ?? []).find((node) => node?.type === "trigger");
  return trigger?.config?.source ?? "email";
}
