import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RunDialog } from "./RunDialog.jsx";

describe("RunDialog", () => {
  it("shows nothing when closed", () => {
    render(<RunDialog open={false} onRun={() => {}} onClose={() => {}} />);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("is prefilled with a sample email and a real-account hint", () => {
    render(<RunDialog open onRun={() => {}} onClose={() => {}} />);
    expect(screen.getByLabelText(/^from/i).value).toBe("meera@example.com");
    expect(screen.getByLabelText(/^subject/i).value).toBe("How much does the pro plan cost?");
    expect(screen.getByLabelText(/^body/i).value).toBe("Hi, what is the price of the pro plan?");
    expect(screen.getByLabelText(/^message id/i).value).toBe("FAKE-M3");
    expect(screen.getByText(/real Gmail account, use a real message id/i)).toBeTruthy();
  });

  it("Run is disabled while a field is empty", async () => {
    render(<RunDialog open onRun={() => {}} onClose={() => {}} />);
    await userEvent.clear(screen.getByLabelText(/^subject/i));
    expect(screen.getByRole("button", { name: /run now/i }).disabled).toBe(true);
  });

  it("Run passes the four values, named as the connector names them", async () => {
    const onRun = vi.fn();
    render(<RunDialog open onRun={onRun} onClose={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: /run now/i }));
    expect(onRun).toHaveBeenCalledWith({
      id: "FAKE-M3",
      sender: "meera@example.com",
      subject: "How much does the pro plan cost?",
      text: "Hi, what is the price of the pro plan?",
    });
  });

  it("Cancel closes", async () => {
    const onClose = vi.fn();
    render(<RunDialog open onRun={() => {}} onClose={onClose} />);
    await userEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onClose).toHaveBeenCalled();
  });
});
