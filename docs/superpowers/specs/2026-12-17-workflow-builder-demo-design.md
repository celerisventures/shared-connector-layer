# Workflow builder demo (Gmail) — design

Status: draft for approval, 2026-12-17.
Source: "Celeris Bridge Technical Implementation" (draft v0.1, 8 Dec 2026). This spec is the
smallest slice of that document that can be shown working. Everything not listed here stays in
the document's later phases.

## Intent and why

CelerisBridge users should be able to build a small automation by dragging boxes onto a canvas,
as in the Flowise screenshots the team uses today (email arrives → decide what it is → act).
The immediate need is **a simple demo of that flow for one tool, Gmail**, to show what the
platform will become. The demo must also be the first real piece of the architecture in the
document, not a throwaway, so the later phases (queue, AI, approvals, sub-flows) extend it
instead of replacing it.

## Goals

1. A new **Workflows** page in the platform client with a drag-and-drop canvas.
2. Four node types: **Trigger (new email)**, **Condition (rule)**, **Action (skill)**, **End**.
3. Flows saved as JSON, per user, and reloaded.
4. An **engine** that walks a flow one node at a time, resolves `{{node.field}}` references,
   and records every step (input, output, error, duration).
5. A **Run** button: the user types or picks a sample email, runs the flow, and sees which path
   was taken and what each step returned, on the canvas and in a run panel.
6. The Action node calls the existing connector service through the platform server, so the
   demo exercises the real path (ownership check, allow-list, idempotency).
7. One shipped example flow (template): keyword-based email triage with Gmail replies.

## Non-goals (this demo)

AI/Agent nodes and the model gateway; queue and workers; human approval; Execute Flow and
sub-flows; HTTP and Code nodes; flow versions and publishing; the `/v1` API for other products
and MCP; evaluation on sample emails; providers other than Gmail in the UI; the live
"new email arrives" trigger (stretch, see Open items).

## Anti-goals

- A demo click must never send a real email by surprise. A Run that would call a real (non-fake)
  connection asks for confirmation first.
- No second database, no second server process, no new always-on service on the 1 GB droplet.
- No node code that knows about Gmail. Gmail is reached only through skills and connections.

## Constraints found in the project

- Platform server is Node + Express 5 + Mongoose/MongoDB (ESM, `node --test`); client is
  React 19 + Vite + react-router (vitest). The document says Prisma; **we use Mongoose**
  (builder's note: do not add Prisma).
- The platform already has, per connector, an allow-list of actions with typed fields
  (`platform/server/src/connector/policy.js`). Gmail has `email.list`, `email.get`,
  `email.send`, `email.reply`, `email.listNew`. This list drives the Action node's form.
- Write actions need an `Idempotency-Key`. The engine derives it from run id + node id, so a
  retried step cannot send twice (matches the document's failure table).
- Connections are owned per user (`ConnectionOwner`, `getOwned`). Flows are owned the same way;
  every flow and run query filters by the signed-in user.
- Fake mode (`USE_FAKE_ADAPTERS`) is **refused in production**. The fake-mode demo therefore
  runs locally. Running it on the deployed site needs a real Gmail test account, and Gmail has
  only been tried against recorded responses, not live.
- Incoming connector events already reach the platform and are stored per user
  (`events/routes.js`, `Event` model). This is the future live trigger.

## Approaches considered

| | What | Trade-off |
|---|---|---|
| **A (chosen)** | Canvas page in CelerisBridge; flows in the existing MongoDB; engine as a module in the existing platform server, behind the document's interfaces | Looks like the platform; no new servers; engine shares a process with the API for now |
| B | Install Flowise or n8n and write connector nodes for it | Fast canvas, but a separate product, sign-in, database and memory cost; teaches nothing about your own design |
| C | Separate engine service now (queue, workers) | The document's end state; too much to deploy and secure for a basic demo |

Chosen: A, shaped like the document so C is a later move, not a rewrite.

## Design

### Parts

```
Canvas (React Flow, new page)         client
   │ save / list / run
Bridge API  /api/flows, /api/runs     existing server, new routers
   │
Engine (engine/ module)               runs inline, no queue
   │  node registry: trigger, condition, action, end
   ▼
Connector service (existing)  →  Gmail (fake mode locally)
```

### Node types (each one module, same shape as document section 5)

```
{ type, configSchema, run(config, input, ctx) → { status:"done", output, branch? } }
```

| Type | User fills in | Output | Notes |
|---|---|---|---|
| trigger | source = "new email" (only option) | the email: `from`, `subject`, `body`, `messageId` | exactly one per flow; in a Run it is the sample email |
| condition (rule) | field (reference), operator (`contains`, `not contains`, `equals`), value | branch `true` / `false` | case-insensitive; no model call |
| action (skill) | connection, skill, field mapping | the skill's result | form generated from `policy.js` fields; `{{…}}` allowed in text fields |
| end | optional result text | final result | |

Three-way triage is two chained conditions (e.g. contains "price" → Pricing reply; else contains
"complaint" → Complaint reply; else End). No special multi-branch node in this demo.

### References

`{{trigger.subject}}`, `{{trigger.from}}`, `{{reply.messageId}}`. The form offers earlier nodes'
fields in a dropdown. Saving or running flags a reference to a node or field that does not
exist. Unresolved references fail the step; they are never sent as literal text.

### Saved flow

```
{ id, ownerUserId, name, nodes:[{id,type,name,config,position}], edges:[{from,branch?,to}],
  createdAt, updatedAt }
```

Validation on save: exactly one trigger; no cycles (v1 follows one path, no loops or parallel);
every edge points at an existing node; every condition has both branches or an explicit end.

### Engine (document section 5 loop)

```
node = flow.trigger
while node:
  input  = resolve(node.config, run.state)
  result = registry[node.type].run(node.config, input, ctx)
  save_step(run, node, input, result)        # before moving on
  run.state[node.id] = result.output
  node = flow.next(node, result.branch)
finish(run)
```

A step error stops the run with status `failed` and keeps the earlier steps. Hard limit of 50
steps per run as a loop guard. Retry/backoff is not in this demo.

### Data (MongoDB, Mongoose)

- `Flow` as above.
- `Run`: `id, flowId, ownerUserId, status (running|done|failed), triggerData, startedAt, finishedAt`.
- `RunStep`: `id, runId, nodeId, input, output, error, branch, durationMs`.
  Secrets and mail bodies beyond what the user typed are not stored beyond the step output;
  the connector's own results are passed through `stripHtmlKeys` like other platform responses.

### API (all behind the existing session + `X-Requested-With` rules)

`GET/POST /api/flows`, `GET/PUT/DELETE /api/flows/:id`,
`POST /api/flows/:id/runs` (body: sample email; returns the run with its steps),
`GET /api/runs/:id`, `GET /api/node-types` (schemas and the Gmail skill fields).

### Screens

Sidebar entry **Workflows** → list (name, updated, Run, delete, "New from template") →
editor: left palette (4 node types), center canvas, right panel for the selected node's form,
top bar (name, Save, **Run**). Run opens a dialog with an editable sample email (defaults filled),
then a run panel: ordered steps, each expandable to input/output; the path taken is highlighted
on the canvas and failed steps are red. Real-connection Runs show the existing confirm dialog.

### Demo script

1. Open Workflows → New from template "Email triage (keywords)".
2. Pick a Gmail connection in the two Gmail reply nodes.
3. Run with a sample email "How much does the pro plan cost?" → price branch → fake reply sent.
4. Edit the keyword, Run again → other branch. Show the run log.

## Testing

Server: node-registry and engine unit tests (branching, reference resolution, missing reference,
step-limit, failed step keeps earlier steps, idempotency key is stable per run+node); route tests
with the existing stub connector service (ownership, validation, one user cannot read another's
flow or run). Client: form generation from schema, reference dropdown, save/load round trip.
One manual end-to-end pass in fake mode, locally.

## Left to the builder

File layout, React Flow version and styling, exact form components, error wording, the template's
exact text.

## Calls I made (not yet agreed)

- Mongoose/MongoDB instead of Prisma.
- Inline engine, no queue; interfaces kept so a queue can be added.
- Chained conditions instead of a multi-branch rule node.
- Demo runs locally in fake mode; production demo needs a real Gmail test account.
- Real-connection Runs require confirmation.

## Open items

1. **Fake Gmail details:** does the fake adapter accept any `messageId` for `email.reply`, and
   can the platform UI create a fake connection? The builder checks first; if not, a small
   local-only helper is added.
2. **Live trigger (stretch):** matching stored `mail.received` events to enabled flows. Needs an
   "enabled" switch on a flow and is deliberately not in the first pass.
3. Who may publish or run flows beyond their own owner, and deployment model (shared vs
   per-client): open in the source document, out of scope here.
