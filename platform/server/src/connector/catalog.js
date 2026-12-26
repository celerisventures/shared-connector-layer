/**
 * The Connector Service's catalog, as Bridge reads it.
 *
 * The service states what every action takes and returns, derived from the
 * dataclasses it actually sends (`connector_service/application/schemas.py`).
 * Bridge keeps no second copy: `policy.js` decides only which actions are on.
 *
 * It is read on most requests, so it is cached briefly. A new action appears
 * within `TTL_MS` of the service offering it.
 */

export const TTL_MS = 60_000;

let cached = null; // { at, value }
let inFlight = null;

/**
 * An action's inputs, as `pickAllowedFields` and the canvas forms want them.
 *
 * The service sends a list, in the order a form should show them.
 */
function fieldList(input) {
  if (!Array.isArray(input)) return null;
  return input
    .filter((spec) => typeof spec?.name === "string" && spec.name)
    .map((spec) => ({
      name: spec.name,
      type: spec.type ?? "text",
      required: Boolean(spec.required),
      ...(spec.of ? { of: spec.of } : {}),
      ...(spec.note ? { note: spec.note } : {}),
    }));
}

export function indexCatalog(data) {
  const list = Array.isArray(data?.connectors) ? data.connectors : [];
  const types = data?.types && typeof data.types === "object" ? data.types : {};

  const connectors = new Map();
  for (const connector of list) {
    const actions = new Map();
    for (const action of Array.isArray(connector.actions) ? connector.actions : []) {
      if (!action?.name) continue;
      actions.set(action.name, {
        name: action.name,
        writes: Boolean(action.writes),
        // `fields` is null where the service has not described the inputs:
        // that is not the same as an action that takes none.
        fields: fieldList(action.input),
        required: Array.isArray(action.required) ? action.required : [],
        output: action.output ?? null,
      });
    }
    connectors.set(connector.id, {
      id: connector.id,
      kind: connector.type ?? null,
      auth: connector.auth ?? null,
      passthrough: Boolean(connector.passthrough),
      actions,
    });
  }

  return {
    mode: list.some((c) => c.auth === "fake") ? "fake" : "live",
    connectors,
    types,

    /** One action as the service describes it, or null. */
    action(connectorId, name) {
      return connectors.get(connectorId)?.actions.get(name) ?? null;
    },

    /** The fields of a result type, following `ref`. `[]` when not described. */
    fieldsOf(ref) {
      const described = types[ref];
      if (!described) return [];
      return Object.entries(described.fields).map(([name, spec]) => ({
        name,
        ...spec,
      }));
    },

    /** What an action's result looks like: its type name, and whether it is a list. */
    outputRef(connectorId, name) {
      const output = this.action(connectorId, name)?.output;
      if (!output) return null;
      const inner = output.of ?? output;
      return inner.ref ? { ref: inner.ref, many: output.type === "list" } : null;
    },
  };
}

/**
 * The catalog, from cache when it is fresh enough.
 *
 * Callers asking at the same time share one request, so a cold cache under
 * load does not become a burst at the service.
 */
export async function loadCatalog(callService, { maxAgeMs = TTL_MS } = {}) {
  if (cached && Date.now() - cached.at < maxAgeMs) return cached.value;
  if (inFlight) return inFlight;

  inFlight = (async () => {
    try {
      const data = await callService("GET", "/v1/connectors");
      cached = { at: Date.now(), value: indexCatalog(data) };
      return cached.value;
    } catch (err) {
      // Serve a stale catalog rather than fail: what an action takes changes
      // rarely, and refusing every action because the service blinked is worse.
      if (cached) return cached.value;
      throw err;
    } finally {
      inFlight = null;
    }
  })();

  return inFlight;
}

/** Tests, and anything that must see the next change at once. */
export function resetCatalogCache() {
  cached = null;
  inFlight = null;
}
