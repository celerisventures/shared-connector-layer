import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../test/render.jsx";
import { resetSampleState, sampleApi } from "../api/sample.js";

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

/** Sample tools are all fake; give one a real sign-in kind. */
function signsInWith(id, auth) {
  const tool = { id, name: id, kind: "x", auth, available: true, actions: [] };
  vi.spyOn(sampleApi, "tools").mockResolvedValue({ mode: "live", tools: [tool] });
}

function connectResolves(data) {
  return vi.spyOn(sampleApi, "connect").mockResolvedValue(data);
}

describe("extra connect inputs", () => {
  it("jira site is optional and gets https", async () => {
    signsInWith("jira", "oauth");
    const spy = connectResolves({});
    const user = userEvent.setup();
    renderApp("/connected-apps/jira/accounts");
    await user.click(await connectButton());
    expect(spy).toHaveBeenLastCalledWith("jira", {});
    await user.type(
      screen.getByLabelText("Jira site address (optional)"),
      "acme.atlassian.net",
    );
    await user.click(await connectButton());
    expect(spy).toHaveBeenLastCalledWith("jira", {
      siteUrl: "https://acme.atlassian.net",
    });
  });

  it("whatsapp on a bridge asks for a phone", async () => {
    signsInWith("whatsapp", "bridge");
    const spy = connectResolves({});
    const user = userEvent.setup();
    renderApp("/connected-apps/whatsapp/accounts");
    await user.click(await connectButton());
    expect(screen.getByText("Enter a phone number")).toBeTruthy();
    expect(spy).not.toHaveBeenCalled();
  });

  it("whatsapp shows the pairing code", async () => {
    signsInWith("whatsapp", "bridge");
    const spy = connectResolves({ connectionId: "wa_1", pairingCode: "ABCD-1234" });
    const list = vi.spyOn(sampleApi, "connections").mockResolvedValue({
      connections: [
        {
          id: "wa_1",
          connector: "whatsapp",
          status: "needs_attention",
          accountLabel: "919800000000",
        },
      ],
    });
    const user = userEvent.setup();
    renderApp("/connected-apps/whatsapp/accounts");
    await connectButton();
    await user.type(screen.getByLabelText("Phone number"), "919800000000");
    await user.click(await connectButton());
    expect(spy).toHaveBeenCalledWith("whatsapp", { phone: "919800000000" });
    expect(await screen.findByText("ABCD-1234")).toBeTruthy();
    expect(screen.getByRole("option").textContent).toContain(
      "waiting or needs reconnect",
    );
    const calls = list.mock.calls.length;
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await connectButton();
    expect(list.mock.calls.length).toBe(calls + 1);
  });

  it("drops the pairing code once the account is connected", async () => {
    signsInWith("whatsapp", "bridge");
    connectResolves({ connectionId: "wa_1", pairingCode: "ABCD-1234" });
    const row = { id: "wa_1", connector: "whatsapp", accountLabel: "919800000000" };
    const list = vi.spyOn(sampleApi, "connections").mockResolvedValue({
      connections: [{ ...row, status: "needs_attention" }],
    });
    const user = userEvent.setup();
    renderApp("/connected-apps/whatsapp/accounts");
    await connectButton();
    await user.type(screen.getByLabelText("Phone number"), "919800000000");
    await user.click(await connectButton());
    await screen.findByText("ABCD-1234");
    list.mockResolvedValue({ connections: [{ ...row, status: "connected" }] });
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await connectButton();
    expect(screen.queryByText("ABCD-1234")).toBeNull();
  });

  it("fake whatsapp connects in one click", async () => {
    renderApp("/connected-apps/whatsapp/accounts");
    await connectButton();
    expect(screen.queryByLabelText("Phone number")).toBeNull();
  });

  it("site_required explains what to do", async () => {
    renderApp("/connected?status=error&error=site_required");
    expect(
      await screen.findByText(
        "Jira needs to know which site to connect. Open Jira in Connected Apps, enter your site address (for example yourteam.atlassian.net), check it is right and connect again.",
      ),
    ).toBeTruthy();
  });
});
