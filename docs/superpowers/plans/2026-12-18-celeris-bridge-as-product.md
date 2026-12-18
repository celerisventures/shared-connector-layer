# Celeris Bridge as a Product Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a signed-in person connect tools from Celeris Bridge, and list Bridge among the connected products.

**Architecture:** The platform server already connects accounts per user as product `platform`; it gains Jira, Teams and the extra inputs Jira and WhatsApp need. The client routes the existing `ToolDetail.jsx` and `Connected.jsx` pages again. The Connector Service does not change.

**Tech Stack:** Node 22, Express 5, Mongoose, `node:test` + supertest; React 19, React Router 7, Vitest + Testing Library; plain JavaScript.

**Spec:** [docs/superpowers/specs/2026-12-18-celeris-bridge-as-product-design.md](../specs/2026-12-18-celeris-bridge-as-product-design.md)

## Global Constraints

- Display name is exactly `Celeris Bridge`; the product ID stays `platform`.
- A person sees and manages only their own accounts; other products show counts only.
- Credentials, Variables, API Keys and Workflows stay.
- No Jira or Teams actions from Bridge (connecting only).
- No change under `connector_service/`. Leave the existing uncommitted change to `connector_service/.gitignore` alone.
- No new dependencies.
- The browser never sets `reference` or `returnUrl`.
- Server tests need MongoDB on `127.0.0.1:27017`.

## Review Focus

- WhatsApp Connect with an empty phone number: a message, and nothing is started (Tasks 1, 3).
- Double-clicking Connect: one account, not two (Task 2).
- Connect fails, for example the provider is not configured: the error shows and the page stays usable (Task 2).
- Jira site typed as `acme.atlassian.net` without `https://`: accepted (Task 3).
- The sign-in return reports `site_required`: the person is told what to do, not "something went wrong" (Task 3).

---

### Task 1: Server can start every connection

**Files:**
- Modify: `platform/server/src/connector/policy.js`, `platform/server/src/routes/connections.js`
- Test: `platform/server/src/tests/connections.test.js`

**Interfaces:**
- Produces: `GET /api/tools` items gain `auth: "fake" | "oauth" | "bridge" | "key"`.
- Produces: `POST /api/connections/session` accepts `{ connector, phone?, siteUrl? }` and returns `{ connection }` (fake), `{ connectUrl }` (oauth) or `{ connectionId, pairingCode }` (bridge).

- [ ] **Step 1: Write the failing tests** in `connections.test.js`, adding `teams` (chat, oauth), `jira` (issues, oauth) and `whatsapp` (messaging, bridge) to `store.connectors`. The stub session handler returns `{ connectionId: "wa_1", pairingCode: "ABCD-1234" }` when `entry.json.connector === "whatsapp"`.

  - `"teams and jira can start a connection"`: both return 200 with a `connectUrl`.
  - `"jira forwards siteUrl; other connectors drop it"`: the stub receives `siteUrl: "https://acme.atlassian.net"` for jira, and no `siteUrl` key for slack.
  - `"whatsapp forwards phone and returns the pairing code"`: stub receives `phone: "919800000000"` and `reference === userId`; response data deep-equals `{ connectionId: "wa_1", pairingCode: "ABCD-1234" }`.
  - `"whatsapp without a phone is refused before the service is asked to connect"`: status 400, `error.code === "INVALID_INPUT"`, no session request reaches the stub.
  - `"browser reference and returnUrl are ignored"` (if not already covered): the stub receives the user's ID and `http://localhost:5174/connected`.
  - `"tools include auth"`: `GET /api/tools` reports `auth: "bridge"` for whatsapp.

- [ ] **Step 2: Run** `cd platform/server; node --test src/tests/connections.test.js`. Expected: the new tests FAIL (404 for teams and jira).

- [ ] **Step 3: Implement.** In `policy.js` add `teams: {}` and `jira: {}` to `ALLOWED_ACTIONS`, and `auth: connector.auth` to each merged tool. In `connections.js`: when `meta.auth === "bridge"`, require a non-empty string `phone` and return `{ connectionId, pairingCode }`; forward `siteUrl` only when `connector === "jira"` and it is a non-empty string. The service validates the number's format.

- [ ] **Step 4: Run** `npm test` in `platform/server`. Expected: all PASS.

- [ ] **Step 5: Commit** the three files: `feat(server): let Bridge connect Teams, Jira and WhatsApp`.

---

### Task 2: Accounts page, return page and the Celeris Bridge row

**Files:**
- Create: `platform/client/src/tools/productName.js`, `platform/client/src/pages/Accounts.test.jsx`
- Modify: `platform/client/src/App.jsx`, `pages/ToolProducts.jsx`, `pages/ToolDetail.jsx`, `pages/Connected.jsx`, `pages/ConnectedApps.jsx` (subtitle only if needed), `api/sample.js` (all under `platform/client/src/`)

**Interfaces:**
- Consumes: the session replies from Task 1.
- Produces: `productName(id: string): string`, returning `"Celeris Bridge"` for `"platform"` and `id` otherwise.
- Produces: routes `/connected-apps/:connector/accounts` (`ToolDetail`) and `/connected` (`Connected`).
- Produces: `sampleApi.connect` works for `teams` and `jira`; `sampleApi.adminUsage` adds `{ id: "platform", connectedCount, needsAttentionCount }` to a connector that has sample connections.

- [ ] **Step 1: Write the failing tests** in `Accounts.test.jsx`, using the mock and `signIn` setup from `ConnectedApps.test.jsx`.

  - `"goes from the product list to the accounts page"`: at `/connected-apps/gmail`, click link `Manage your accounts`; button `Connect` and text `No accounts connected.` appear.
  - `"a connected account makes Celeris Bridge appear"`: connect on `/connected-apps/gmail/accounts`, click the back link; `[data-product="platform"]` contains `Celeris Bridge` and `1 connected`.
  - `"lists Celeris Bridge only once something is connected"`: at `/connected-apps/gmail` with nothing connected, no `[data-product="platform"]`.
  - `"a tool with no enabled actions has no action panel"`: after connecting on `/connected-apps/teams/accounts`, no heading `Actions` and no `action-select`.
  - `"double click connects once"`: make `sampleApi.connect` a spy that stays pending; `user.dblClick` on `Connect`; called once, button disabled.
  - `"a failed connect shows the error"`: spy rejects with `new ApiError("INVALID_INPUT", "Gmail is not configured")`; the alert has that text and `Connect` is enabled again.
  - `"the sign-in return lands on the accounts page"`: connect through `sampleApi`, render `/connected?status=connected&connectionId=<id>`; the `Connect` button for that tool appears.

- [ ] **Step 2: Run** `cd platform/client; npx vitest run src/pages/Accounts.test.jsx`. Expected: FAIL (no `Manage your accounts` link).

- [ ] **Step 3: Implement.**
  - `App.jsx`: add the accounts route; render `Connected` at `/connected` in place of the redirect.
  - `ToolProducts.jsx`: add the `Manage your accounts` link and use `productName(p.id)`.
  - `ToolDetail.jsx`: back link and breadcrumb text go to the tool's product list (`/connected-apps/:connector`, text is the tool name); remove `View activity`; render the Actions panel only when some action has `enabled !== false`; disable Connect while a request is running.
  - `Connected.jsx`: navigate to `/connected-apps/<connector>/accounts`.
  - `sample.js`: add `teams: {}` and `jira: {}` to its allow list and tool names, and the `platform` row to `adminUsage`.

- [ ] **Step 4: Run** `npm test` in `platform/client`. Expected: all PASS.

- [ ] **Step 5: Commit** the files listed above: `feat(client): connect accounts from Connected Apps`.

---

### Task 3: Jira site and WhatsApp pairing

**Files:**
- Create: `platform/client/src/pages/ConnectInputs.test.jsx`
- Modify: `platform/client/src/pages/ToolDetail.jsx`, `pages/Connected.jsx`, `api/http.js`, `api/sample.js`
- Test also: `platform/client/src/api/http.test.js`

**Interfaces:**
- Consumes: `tool.auth` and the session replies from Task 1; the accounts page from Task 2.
- Produces: `api.connect(connector: string, extra?: { phone?: string, siteUrl?: string })`, posting `{ connector, ...extra }`.

- [ ] **Step 1: Write the failing tests.** In `http.test.js`: `connect("jira", { siteUrl: "https://a.atlassian.net" })` posts both keys. In `ConnectInputs.test.jsx` (spy on `sampleApi.tools` and `sampleApi.connect` as needed):

  - `"jira site is optional and gets https"`: type `acme.atlassian.net` in `Jira site address (optional)`, click Connect; `connect` called with `("jira", { siteUrl: "https://acme.atlassian.net" })`. Left empty: called with `("jira", {})`.
  - `"whatsapp on a bridge asks for a phone"`: tool `auth: "bridge"`; empty `Phone number` shows `Enter a phone number` and `connect` is not called.
  - `"whatsapp shows the pairing code"`: `connect` resolves `{ connectionId: "wa_1", pairingCode: "ABCD-1234" }`; text `ABCD-1234` appears; `connections` returns `wa_1` as `needs_attention` and its option reads `waiting or needs reconnect`; button `Refresh` calls `connections` again.
  - `"fake whatsapp connects in one click"`: no `Phone number` field.
  - `"site_required explains what to do"`: render `/connected?status=error&error=site_required`; message is `This Atlassian account has several Jira sites. Open Jira in Connected Apps, enter the site address and connect again.`

- [ ] **Step 2: Run** `npx vitest run src/pages/ConnectInputs.test.jsx src/api/http.test.js`. Expected: FAIL.

- [ ] **Step 3: Implement.** Extend `connect` in `http.js` and `sample.js`. In `ToolDetail.jsx` show the Jira field when `connector === "jira" && tool.auth === "oauth"`, and the phone field when `tool.auth === "bridge"`; add the pairing code with `Enter this code in WhatsApp under Linked devices.` and the Refresh button. In `Connected.jsx` handle `site_required`.

- [ ] **Step 4: Run** `npm test` and `npm run build` in `platform/client`. Expected: all PASS, build succeeds.

- [ ] **Step 5: Commit** the files listed above: `feat(client): Jira site and WhatsApp pairing`.

---

### Task 4: Documentation and end-to-end check

**Files:**
- Modify: `platform/README.md`, `platform/docs/plan.md`

- [ ] **Step 1: Update the docs.** README: Bridge is a product on the Connector Service; end users can connect tools here as well as in Memry or VoiceLink; describe the two Connected Apps pages. `plan.md`: add a dated note (2026-12-18) under the 2026-12-09 pivot linking the spec.

- [ ] **Step 2: Run the app in fake mode** (README, "Run it with made-up data"). Connect Gmail, Jira, Teams and WhatsApp; each shows `Celeris Bridge` in its product list. Then run the pricing workflow template with the Gmail connection. Expected: the run completes.

- [ ] **Step 3: Commit** the two files: `docs: Celeris Bridge is a product on the Connector Service`.

Real provider sign-ins need a manual check with configured credentials; report them as untested unless that was done.
