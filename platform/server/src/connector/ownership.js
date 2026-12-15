import { ConnectionOwner } from "../models/ConnectionOwner.js";
import { ApiError } from "../respond.js";

export const CONNECTION_ID_RE = /^[A-Za-z0-9_.:-]{1,128}$/;

export function assertConnectionId(id) {
  if (typeof id !== "string" || !CONNECTION_ID_RE.test(id)) {
    throw new ApiError("INVALID_INPUT", "Invalid connection id", 400, false);
  }
  return id;
}

function publicConnection(conn) {
  return {
    id: conn.id,
    connector: conn.connector,
    status: conn.status,
    accountLabel: conn.account_label ?? conn.accountLabel ?? null,
    createdAt: conn.created_at ?? conn.createdAt ?? null,
  };
}

async function ownedIdsForUser(userId) {
  const rows = await ConnectionOwner.find({ userId }).lean();
  return new Set(rows.map((r) => r.connectionId));
}

function isOwned(conn, userId, fakeOwnedIds) {
  if (conn.reference != null && String(conn.reference) === String(userId)) {
    return true;
  }
  if (
    (conn.reference === null || conn.reference === undefined) &&
    fakeOwnedIds.has(conn.id)
  ) {
    return true;
  }
  return false;
}

/**
 * List connections owned by the user. Hides disconnected and ownerless ones.
 * Returns only the five public fields.
 */
export async function listOwned(userId, callService) {
  const data = await callService("GET", "/v1/connections");
  const all = Array.isArray(data.connections) ? data.connections : [];
  const fakeOwnedIds = await ownedIdsForUser(userId);

  return all
    .filter((c) => c.status !== "disconnected")
    .filter((c) => isOwned(c, userId, fakeOwnedIds))
    .map(publicConnection);
}

/**
 * Get one owned connection or throw NOT_FOUND (without calling mutating APIs).
 */
export async function getOwned(userId, id, callService) {
  assertConnectionId(id);
  const data = await callService("GET", "/v1/connections");
  const all = Array.isArray(data.connections) ? data.connections : [];
  const fakeOwnedIds = await ownedIdsForUser(userId);
  const conn = all.find((c) => c.id === id);
  if (!conn || conn.status === "disconnected" || !isOwned(conn, userId, fakeOwnedIds)) {
    throw new ApiError("NOT_FOUND", "Connection not found", 404, false);
  }
  return publicConnection(conn);
}

export async function recordFakeOwnership(connectionId, userId) {
  await ConnectionOwner.findOneAndUpdate(
    { connectionId },
    { connectionId, userId },
    { upsert: true, new: true },
  );
}
