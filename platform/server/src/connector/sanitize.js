import { ApiError } from "../respond.js";

/** Remove every `html` key at any depth. */
export function stripHtmlKeys(value) {
  if (Array.isArray(value)) {
    return value.map(stripHtmlKeys);
  }
  if (value && typeof value === "object") {
    const out = {};
    for (const [key, child] of Object.entries(value)) {
      if (key === "html") continue;
      out[key] = stripHtmlKeys(child);
    }
    return out;
  }
  return value;
}

/** Keep only allow-listed field names from the client payload. */
export function pickAllowedFields(fields, payload) {
  const src = payload && typeof payload === "object" ? payload : {};
  const out = {};
  for (const field of fields || []) {
    if (Object.prototype.hasOwnProperty.call(src, field.name)) {
      out[field.name] = src[field.name];
    }
  }
  return out;
}

export const IDEMPOTENCY_KEY_RE = /^[A-Za-z0-9-]{8,128}$/;

export function assertIdempotencyKey(key, { required }) {
  if (!required) return undefined;
  if (typeof key !== "string" || !IDEMPOTENCY_KEY_RE.test(key)) {
    throw new ApiError(
      "INVALID_INPUT",
      "Idempotency-Key is required for writes",
      400,
      false,
    );
  }
  return key;
}
