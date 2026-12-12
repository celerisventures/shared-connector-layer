import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "../api/errors.js";
import { ErrorNotice } from "./ErrorNotice.jsx";

describe("ErrorNotice", () => {
  it("shows OUTCOME_UNKNOWN copy with no retry button", () => {
    render(
      <ErrorNotice
        error={new ApiError("OUTCOME_UNKNOWN", "unknown", { status: 502 })}
        onRetry={() => {}}
      />,
    );
    expect(
      screen.getByText(
        "It may have happened already. Check in the app before trying again.",
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("offers Reconnect for NEEDS_RECONNECT", async () => {
    const onReconnect = vi.fn();
    render(
      <ErrorNotice
        error={new ApiError("NEEDS_RECONNECT", "Reconnect needed", {
          status: 409,
        })}
        onReconnect={onReconnect}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Reconnect" }));
    expect(onReconnect).toHaveBeenCalled();
  });

  it("shows CONNECTOR_UNREACHABLE and stays informational", () => {
    render(
      <ErrorNotice
        error={new ApiError("CONNECTOR_UNREACHABLE", "service not reachable", {
          status: 503,
        })}
      />,
    );
    expect(screen.getByText("service not reachable")).toBeTruthy();
  });
});
