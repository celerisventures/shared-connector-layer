# Connector Layer: Design

Status: DRAFT for approval. Date: 2026-12-02.

## 1. Intent and why

Today Gmail and Google Calendar are wired directly into the VoiceLink server
(`server/src/integrations/googleCalendar/*`, `integrations/gmail/*`, models
`CalendarMember`, `MailSender`). Each connection is bespoke code tied to this
product's data model. Adding an ERP, HRMS or CRM the same way would mean new
hardcoded code per tool, per product.

We will build a **standalone Connector Service**: one independent system that
connects to many organisation tools (ERP, HR, CRM, ticketing, calendar, mail,
anything with a free public API) and exposes them to *any* product through one
uniform interface, authenticated by a per-product secret. No tool is hardcoded.
Adding a tool is adding a data file, not writing service code.

## 2. Goals, non-goals, anti-goals

Goals
- Independent deployable service; zero imports from VoiceLink code or DB.
- Any product connects with a secret/API key and uses it over HTTPS.
- Tools are described as **data** (connector definitions), executed by one generic engine.
- Credentials never leave the service; products never see raw tokens.
- One workspace (tenant) per product/customer, holding that tenant's connections.
- Gmail and Calendar become connectors on this service (migration, later phase).
- A **visual workflow builder (Zapier-style)**, requested by the senior team: users
  drag and connect a trigger and steps across connected tools ("when a leave request
  is approved in the HR tool, create a calendar event and email the manager"). It is
  built on top of the connector service and uses only its public actions, so it is a
  consumer of the layer and not part of the engine.

Non-goals (v1)
- A full normalized model for every tool category on day one.
- Full parity with Zapier's catalogue or marketplace; we ship a focused set of connectors.
- Paid-only APIs. Launch connectors must have a genuinely free public API.

Anti-goals (failure even if it "works")
- Any `if (tool === "x")` in the core engine.
- The service importing product code or sharing a product's database.
- Tokens or secrets readable by calling products, logs, or the UI.
- A thin proxy that makes callers learn each tool's API (that is approach A, rejected).

## 3. Constraints

- Existing stack is Node.js/Express/MongoDB; reuse team skills where sensible.
- Must handle OAuth2 (code + refresh), API keys, basic auth, and per-tool rate limits.
- Must be safe to call from other products over the public internet.
- Use cases are not yet defined (to be supplied by the author). The design must not depend on them.

## 4. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Thin gateway/proxy | Fast, but callers still need each tool's API. Not a real abstraction. Rejected. |
| **B** | **Config-driven connector definitions + generic engine + unified models** | Truly independent and scalable; mapping work is real and some tools need small custom hooks. **Chosen.** |
| C | Adopt an open-source integration platform (Nango, Activepieces, etc.) | Solves OAuth/tools quickly, but adds a dependency, licence checks, and is harder to present as our design. May be used *inside* B for OAuth only. |

## 5. Key concepts (glossary)

- **Tenant / Workspace**: one isolated customer-or-product space. Holds its connections. "One singular workspace" = one tenant per consuming product.
- **Client (product) credential**: the secret a product (VoiceLink, another app) uses to call the service. Scoped to a tenant.
- **Connector definition**: a JSON/YAML file describing one tool: auth type, base URL, endpoints ("actions"), pagination, rate limits, field mappings.
- **Connection**: one tenant's authorised link to one tool (holds encrypted credentials).
- **Action**: a named operation, e.g. `employees.list`, `leave.create`.
- **Unified model**: a common shape (Employee, LeaveRequest, Contact...) so callers don't care which tool is behind it.
- **Raw passthrough**: call any endpoint of the tool directly, with auth injected by the service.
- **Webhook/sync**: changes in the tool flowing back to the calling product.
- **Trigger**: an event that starts a workflow (a tool event or a schedule).
- **Workflow**: a trigger plus steps, each step an action, saved as data and run by the workflow runner.

## 6. Architecture

```
Product X ──(client secret)──► CONNECTOR SERVICE ──► Gmail / Calendar / HRMS / ERP / CRM
                               ├ API layer (REST, versioned /v1)
                               ├ Connector catalog (definitions + versions)
                               ├ Execution engine (reads definition, runs action)
                               ├ Auth manager (OAuth flow, refresh, key storage)
                               ├ Credential vault (AES-256-GCM, envelope keys)
                               ├ Mapping layer (tool shape <-> unified model)
                               ├ Event/sync worker (webhooks in, delivery out, retries)
                               └ Tenancy, audit log, rate limiting, usage metering
```

### 6.1 Public API (sketch)

```
GET    /v1/connectors                              list available tools
POST   /v1/connections                             start a connection {connector, tenant}
GET    /v1/connections/{id}                        status/health
POST   /v1/connections/{id}/actions/{action}       run an action (unified in/out)
ANY    /v1/connections/{id}/raw/{path...}          raw passthrough, auth injected
POST   /v1/webhooks/{connectorId}                  inbound tool events
POST   /v1/subscriptions                           product registers a callback URL
```
Calling products send `Authorization: Bearer <client secret>`. For end-user
OAuth, the service returns a short-lived **connect link**; the user authorises
in the tool's own consent screen, and the service stores the tokens.

### 6.2 Connector definition (sketch)

```yaml
id: bamboohr
version: 1
auth: { type: api_key, header: Authorization, format: "Basic {key}:x" }
baseUrl: "https://api.bamboohr.com/api/gateway.php/{subdomain}/v1"
rateLimit: { perMinute: 60 }
apiAccess: { plan: "paid", note: "API requires a paid BambooHR plan; third parties use OAuth" }
hosting: cloud            # or "self_hosted" (then baseUrl is supplied per connection)
actions:
  employees.list:
    request: { method: GET, path: /employees/directory }
    response: { items: "$.employees", map: employee }
mappings:
  employee: { id: "$.id", name: "$.displayName", email: "$.workEmail" }
```
The engine only interprets this file. Mapping expressions use a small
expression language (e.g. JSONPath/JSONata) so mappings stay data.
Definitions are versioned; a tenant's connection pins a version.

### 6.3 Workflow builder

Three parts, kept separate from the connector engine:
- **Workflow definition**: stored as data (JSON): one **trigger** (a webhook event or a
  schedule from a connection) plus an ordered or branching list of **steps**. Each step is
  an action from section 6.1, with inputs that can reference earlier steps
  (`{{step1.employee.email}}`), plus simple conditions and loops.
- **Workflow runner**: a worker that listens for triggers, runs steps through the same
  action API, retries on failure, and records every run (inputs, outputs, errors).
- **Visual editor**: a web canvas (nodes and edges). It reads the connector catalog to
  list triggers and actions and to build each step's form from the action's schema.
  Suggested library: React Flow. This is my call.

Design consequence: every connector action and trigger must declare an input/output
schema in its definition. The editor, the runner and validation all depend on it, so
this is required from phase 1, not added later.

Workflows are tenant-scoped, and a run uses only that tenant's connections.

### 6.4 Security
- Client secrets stored hashed; scoped per tenant; rotatable.
- Tool credentials encrypted at rest (AES-256-GCM); master key from env/KMS.
- Tokens never returned by any endpoint; redacted in logs.
- Tenant isolation enforced in every query; audit log of every action.
- Outbound calls restricted to the connector's declared base URL (SSRF guard).

## 7. Organisation and HR tools: how they connect

### 7.1 Does the tool type affect the design?

The tool's category (HR, ERP, CRM) does not change the engine, the vault, tenancy or the
workflow runner. The tool's *technical behaviour* does, so the definition format must
describe each of these as data:

| Difference | Examples | Expressed in the definition as |
|---|---|---|
| Auth type | OAuth2 (Google, HubSpot), API key/secret (ERPNext), bearer key (Odoo) | `auth` block: type, token URLs, scopes, refresh rules |
| Protocol | REST (most), JSON-RPC (older Odoo) | request style; unusual protocols use a plugin (7.2) |
| Where it lives | Cloud (HubSpot, Google) vs self-hosted (ERPNext, Odoo, OrangeHRM) | `hosting`; self-hosted tools take a per-connection `baseUrl` |
| Pagination, rate limits | cursor, offset; HubSpot 100 requests per 10 seconds | `pagination` and `rateLimit` blocks |
| Plan requirement | BambooHR needs a paid plan for API access | `apiAccess` field, surfaced to the admin before connecting |
| Events | webhooks vs polling only | trigger type per event: `webhook` or `poll` |

The category only matters for unified models (tier 2): HR tools map to Employee and
LeaveRequest, CRMs to Contact and Deal. Models are added one category at a time.

### 7.2 Plugin hook (stated limitation)

"Nothing hardcoded" holds for most REST tools. A tool whose protocol data cannot describe
(for example a legacy RPC or SOAP API) gets a small, isolated **adapter plugin** that
implements the same action interface. The engine core never contains tool-specific code.

### 7.3 Connecting a self-hosted tool

ERPNext, OrangeHRM and Odoo run on each customer's own server, so there is no fixed URL.
1. The tenant admin supplies the base URL and credentials (API key, or OAuth client).
2. The service runs the definition's `healthCheck` action to validate them.
3. The credentials go to the vault; the connection becomes `active`.
**Security:** user-supplied URLs are an SSRF risk. The service blocks private and loopback
addresses by default, allows only HTTPS, and permits internal hosts only through an
explicit per-tenant allowlist.

### 7.4 Launch connectors and how each one connects

Free-API status below was checked online on 2026-12-02 unless marked "unverified".

| Connector | Category | Hosting | Auth | Protocol | Events | Status |
|---|---|---|---|---|---|---|
| Google Calendar | Calendar | Cloud | OAuth2 (code + refresh) | REST | Webhook (push channels) | Existing in VoiceLink; migrate to a definition |
| Gmail | Mail | Cloud | OAuth2 (code + refresh) | REST | Webhook (watch) or poll | Existing in VoiceLink; migrate |
| Frappe HR / ERPNext | HR + ERP | Self-hosted or Frappe Cloud | API key + secret (token header) | REST (`/api/resource/{DocType}`) | Webhook (Frappe webhooks) | Open source; unverified, check first |
| OrangeHRM (open source) | HR | Self-hosted | OAuth2 | REST v2 | Poll | API confirmed to exist; test on a real instance |
| Odoo Community | ERP + HR | Self-hosted | API key (bearer) | JSON-2 (new); legacy RPC for old versions | Poll | Self-hosted only; Odoo Online API is limited to paid Custom plans. Legacy RPC is the first plugin case. |
| HubSpot | CRM | Cloud | Private-app token (own account) or OAuth2 (many customers) | REST, cursor pagination | Webhook (app subscriptions) | Free API confirmed: 100 requests/10 s per app, 250,000/day per account |
| Jira Cloud or Slack | Work / chat | Cloud | OAuth2 | REST | Webhook | Unverified; used for the workflow demo |

Demo-only (not free in production): BambooHR (trial on dummy data, third parties must use
OAuth), Microsoft 365 (needs a developer or Entra tenant; free sandbox is restricted),
Calendly (webhooks on the free plan are unclear). Excluded as not free: Zoho People
(free edition has no API access, per a third-party source), Freshdesk (free plan has no API).

### 7.5 Unified models for the HR connectors

| Unified model | Frappe HR | OrangeHRM | Odoo |
|---|---|---|---|
| Employee | `Employee` | PIM employee | `hr.employee` |
| LeaveRequest | `Leave Application` | Leave request | `hr.leave` |
| Attendance | `Attendance` | Time/attendance | `hr.attendance` |

The mapping for each is a block in the connector definition (6.2). Field names above are
my understanding and are verified when each connector is built.

### 7.6 Example workflow across tools (for the demo)

Trigger: a leave request is approved in Frappe HR (webhook). Steps: create an all-day
Google Calendar event for the employee, then post a message in Slack (or send a Gmail
message) to the manager. It uses three connectors and no tool-specific engine code.

## 8. Decisions (my calls, correctable)

- Language/stack: Node.js + Express/Fastify, MongoDB, Redis-backed job queue. Reason: matches the team; not a user-stated choice.
- Definition format: YAML/JSON validated by a schema; mapping via JSONata. My call.
- Two tiers: raw passthrough from day one; unified models added per category as use cases demand.
- Separate repository/folder with its own deploy, DB and config.
- Launch connectors: see 7.4. Frappe HR, Jira/Slack and OrangeHRM field names still need verification when built.

## 9. Phasing (agreed order of work)

1. Core service: tenants, client keys, vault, definition loader, execution engine, raw passthrough.
2. First connectors: Google Calendar + Gmail rebuilt as definitions; VoiceLink calls them through the service (proves independence).
3. Two or three new free-API tools, including one HR tool.
4. Unified models for the first real use case.
5. Webhooks/sync (triggers), rate limiting, audit UI.
6. Workflow runner (triggers, steps, retries, run history).
7. Visual workflow editor on top of the runner.

Phase 1 must already include input/output schemas on actions, because phases 6-7 depend on them.

## 10. Open items (owner: author)

- The first real use case(s) products need from this layer. Drives unified models.
- Whether a "bridge platform" exists outside this repo that the service must interoperate with.
- Hosting/deployment target and who operates it.
- Final launch connector list after free-API check.

## 11. Left to the builder

Exact framework, schema of the definition format, token refresh strategy details,
retry/backoff policy, pagination handling per tool, UI for admins.
