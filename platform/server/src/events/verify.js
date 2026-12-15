import { createHmac, timingSafeEqual } from "node:crypto";

const MAX_SKEW_SECONDS = 300;

/**
 * Verify Connector-Signature: t=<unix seconds>,v1=<hex>
 * v1 = HMAC-SHA256(secret, "<t>." + raw body)
 */
export function verifySignature(secret, rawBuffer, header, nowSeconds = Math.floor(Date.now() / 1000)) {
  if (!secret || typeof header !== "string" || !header) {
    return false;
  }
  const parts = Object.fromEntries(
    header.split(",").map((piece) => {
      const [k, ...rest] = piece.trim().split("=");
      return [k, rest.join("=")];
    }),
  );
  const t = parts.t;
  const v1 = parts.v1;
  if (!t || !v1 || !/^\d+$/.test(t)) {
    return false;
  }
  const ts = Number(t);
  if (Math.abs(nowSeconds - ts) > MAX_SKEW_SECONDS) {
    return false;
  }

  const body = Buffer.isBuffer(rawBuffer) ? rawBuffer : Buffer.from(rawBuffer || "");
  const expected = createHmac("sha256", secret)
    .update(`${t}.`)
    .update(body)
    .digest("hex");

  try {
    const a = Buffer.from(expected, "utf8");
    const b = Buffer.from(v1, "utf8");
    if (a.length !== b.length) return false;
    return timingSafeEqual(a, b);
  } catch {
    return false;
  }
}
