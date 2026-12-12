export class ApiError extends Error {
  constructor(code, message, status = 400, retryable = false) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.message = message;
    this.status = status;
    this.retryable = retryable;
  }
}

export function sendOk(res, data, status = 200) {
  return res.status(status).json({ ok: true, data });
}

export function sendError(res, err) {
  if (err instanceof ApiError) {
    return res.status(err.status).json({
      ok: false,
      error: {
        code: err.code,
        message: err.message,
        retryable: Boolean(err.retryable),
      },
    });
  }
  console.error("Unhandled error");
  return res.status(500).json({
    ok: false,
    error: {
      code: "INTERNAL_ERROR",
      message: "Internal error",
      retryable: false,
    },
  });
}

export function publicUser(user) {
  return {
    id: String(user._id || user.id),
    email: user.email,
    role: user.role,
  };
}
