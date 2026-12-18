import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../test/render.jsx";
import { resetSampleState, sampleApi } from "../api/sample.js";
import { ApiError } from "../api/errors.js";

vi.mock("../api/index.js", async () => {
  const actual = await vi.importActual("../api/sample.js");
  const { ApiError } = await vi.importActual("../api/errors.js");
  return {
    api: actual.sampleApi,
    ApiError,
  };
});

beforeEach(async () => {
  resetSampleState();
  await sampleApi.register("admin@example.com", "password1234", "client_admin");
});

afterEach(() => {
  vi.restoreAllMocks();
});

const connectButton = () => screen.findByRole("button", { name: "Connect" });
const platformRow = () => document.querySelector('[data-product="platform"]');

describe("connecting from Connected Apps", () => {
  it("goes from the product list to the accounts page", async () => {
    const user = userEvent.setup();
    renderApp("/connected-apps/gmail");
    await user.click(await screen.findByRole("link", { name: "Manage your accounts" }));
    expect(await connectButton()).toBeTruthy();
    expect(screen.getByText("No accounts connected.")).toBeTruthy();
  });

  it("a connected account makes Celeris Bridge appear", async () => {
    const user = userEvent.setup();
    renderApp("/connected-apps/gmail/accounts");
    await user.click(await connectButton());
    await screen.findByRole("button", { name: "Disconnect" });
    await user.click(screen.getByRole("link", { name: /Gmail/ }));
    await waitFor(() => expect(platformRow()).toBeTruthy());
    expect(platformRow().textContent).toContain("Celeris Bridge");
    expect(platformRow().textContent).toContain("1 connected");
  });

  it("lists Celeris Bridge only once something is connected", async () => {
    renderApp("/connected-apps/gmail");
    await screen.findByTestId("product-list");
    expect(platformRow()).toBeNull();
  });

  it("a tool with no enabled actions has no action panel", async () => {
    const user = userEvent.setup();
    renderApp("/connected-apps/teams/accounts");
    await user.click(await connectButton());
    await screen.findByRole("button", { name: "Disconnect" });
    expect(screen.queryByRole("heading", { name: "Actions" })).toBeNull();
    expect(screen.queryByTestId("action-select")).toBeNull();
  });

  it("double click connects once", async () => {
    const spy = vi
      .spyOn(sampleApi, "connect")
      .mockImplementation(() => new Promise(() => {}));
    const user = userEvent.setup();
    renderApp("/connected-apps/gmail/accounts");
    const button = await connectButton();
    await user.dblClick(button);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(button.disabled).toBe(true);
  });

  it("a failed connect shows the error", async () => {
    vi.spyOn(sampleApi, "connect").mockRejectedValue(
      new ApiError("INVALID_INPUT", "Gmail is not configured"),
    );
    const user = userEvent.setup();
    renderApp("/connected-apps/gmail/accounts");
    const button = await connectButton();
    await user.click(button);
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Gmail is not configured",
    );
    expect(button.disabled).toBe(false);
  });

  it("the sign-in return lands on the accounts page", async () => {
    const { connection } = await sampleApi.connect("gmail");
    renderApp(`/connected?status=connected&connectionId=${connection.id}`);
    expect(await connectButton()).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Gmail" })).toBeTruthy();
  });
});
