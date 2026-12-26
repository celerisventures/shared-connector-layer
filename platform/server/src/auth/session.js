import { createHash, randomBytes } from "node:crypto";
import { Session } from "../models/Session.js";
import { User } from "../models/User.js";
import { ApiError } from "../respond.js";

export const SESSION_COOKIE = "platform_session";
const SESSION_DAYS = 7;

export function hashToken(token) {
  return createHash("sha256").update(token).digest("hex");
}

export function newSessionToken() {
  return randomBytes(32).toString("base64url");
}

export function sessionCookieOptions(config) {
  return {
    httpOnly: true,
    sameSite: "lax",
    secure: config.nodeEnv === "production",
    path: "/",
    maxAge: SESSION_DAYS * 24 * 60 * 60 * 1000,
  };
}

export async function createSession(userId) {
  const token = newSessionToken();
  const expiresAt = new Date(Date.now() + SESSION_DAYS * 24 * 60 * 60 * 1000);
  await Session.create({
    tokenHash: hashToken(token),
    userId,
    expiresAt,
  });
  return { token, expiresAt };
}

export async function destroySession(token) {
  if (!token) return;
  await Session.deleteOne({ tokenHash: hashToken(token) });
}

export async function requireUser(req, _res, next) {
  try {
    const token = req.cookies?.[SESSION_COOKIE];
    if (!token) {
      throw new ApiError("UNAUTHORIZED", "Not signed in", 401, false);
    }
    const session = await Session.findOne({ tokenHash: hashToken(token) });
    if (!session || session.expiresAt.getTime() < Date.now()) {
      if (session) await Session.deleteOne({ _id: session._id });
      throw new ApiError("UNAUTHORIZED", "Not signed in", 401, false);
    }
    const user = await User.findById(session.userId);
    if (!user) {
      throw new ApiError("UNAUTHORIZED", "Not signed in", 401, false);
    }
    req.user = {
      id: String(user._id),
      email: user.email,
      role: user.role,
    };
    req.sessionToken = token;
    next();
  } catch (err) {
    next(err);
  }
}

/** Non-GET browser routes must send this header. */
export function requirePlatformHeader(req, _res, next) {
  if (req.method === "GET" || req.method === "HEAD" || req.method === "OPTIONS") {
    next();
    return;
  }
  if (req.get("X-Requested-With") !== "platform") {
    next(new ApiError("FORBIDDEN", "Missing platform request header", 403, false));
    return;
  }
  next();
}

/** After `requireUser`: only these roles may go on. */
export function requireRole(...roles) {
  return (req, _res, next) => {
    if (!req.user || !roles.includes(req.user.role)) {
      next(new ApiError("FORBIDDEN", "You do not have access to this", 403, false));
      return;
    }
    next();
  };
}
