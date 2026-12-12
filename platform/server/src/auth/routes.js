import { Router } from "express";
import { User, ROLES } from "../models/User.js";
import { ApiError, publicUser, sendOk } from "../respond.js";
import { hashPassword, verifyPassword } from "./password.js";
import {
  SESSION_COOKIE,
  createSession,
  destroySession,
  requireUser,
  sessionCookieOptions,
} from "./session.js";

const AUTH_FAIL_MESSAGE = "Invalid email or password";

function assertEmail(email) {
  if (typeof email !== "string") {
    throw new ApiError("INVALID_INPUT", "email must be a string", 400, false);
  }
  const trimmed = email.trim().toLowerCase();
  if (!trimmed || !trimmed.includes("@")) {
    throw new ApiError("INVALID_INPUT", "Invalid email", 400, false);
  }
  return trimmed;
}

function assertPassword(password) {
  if (typeof password !== "string") {
    throw new ApiError("INVALID_INPUT", "password must be a string", 400, false);
  }
  if (password.length < 10) {
    throw new ApiError(
      "INVALID_INPUT",
      "Password must be at least 10 characters",
      400,
      false,
    );
  }
  return password;
}

function assertRole(role) {
  if (role === undefined || role === null || role === "") {
    return "client_admin";
  }
  if (typeof role !== "string" || !ROLES.includes(role)) {
    throw new ApiError("INVALID_INPUT", "Invalid role", 400, false);
  }
  return role;
}

export function createAuthRouter(config) {
  const router = Router();

  router.post("/register", async (req, res, next) => {
    try {
      const email = assertEmail(req.body?.email);
      const password = assertPassword(req.body?.password);
      const role = assertRole(req.body?.role);

      const existing = await User.findOne({ email });
      if (existing) {
        throw new ApiError("EMAIL_TAKEN", "Email already registered", 409, false);
      }

      const passwordHash = await hashPassword(password);
      const user = await User.create({ email, passwordHash, role });
      const { token } = await createSession(user._id);
      res.cookie(SESSION_COOKIE, token, sessionCookieOptions(config));
      return sendOk(res, { user: publicUser(user) }, 201);
    } catch (err) {
      if (err?.code === 11000) {
        next(new ApiError("EMAIL_TAKEN", "Email already registered", 409, false));
        return;
      }
      next(err);
    }
  });

  router.post("/login", async (req, res, next) => {
    try {
      const email = assertEmail(req.body?.email);
      const password = assertPassword(req.body?.password);
      const user = await User.findOne({ email });
      const ok = user ? await verifyPassword(password, user.passwordHash) : false;
      if (!user || !ok) {
        throw new ApiError("UNAUTHORIZED", AUTH_FAIL_MESSAGE, 401, false);
      }
      const { token } = await createSession(user._id);
      res.cookie(SESSION_COOKIE, token, sessionCookieOptions(config));
      return sendOk(res, { user: publicUser(user) });
    } catch (err) {
      next(err);
    }
  });

  router.post("/logout", requireUser, async (req, res, next) => {
    try {
      await destroySession(req.sessionToken);
      res.clearCookie(SESSION_COOKIE, {
        httpOnly: true,
        sameSite: "lax",
        secure: config.nodeEnv === "production",
        path: "/",
      });
      return sendOk(res, {});
    } catch (err) {
      next(err);
    }
  });

  router.get("/me", requireUser, async (req, res) => {
    return sendOk(res, { user: req.user });
  });

  return router;
}
