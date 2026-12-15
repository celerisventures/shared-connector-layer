export class ApiError extends Error {
  constructor(code, message, { retryable = false, status = 400 } = {}) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.message = message;
    this.retryable = retryable;
    this.status = status;
  }
}
