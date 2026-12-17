# Workflow Builder Demo (Gmail) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Workflows page in CelerisBridge where a user drags Trigger, Condition (keyword rule), Action (Gmail reply) and End nodes onto a canvas, saves the flow, runs it on a sample email, and sees every step.

**Architecture:** Flows are JSON saved in MongoDB (Mongoose). A small engine module in the existing platform server walks a flow one node at a time, resolves `{{node.field}}` references, calls the existing connector service through the platform's existing ownership/allow-list/idempotency helpers, and saves each step. The client adds a React Flow canvas page. No queue, no new service, no new database.

**Tech Stack:** Node 22 + Express 5 + Mongoose (`node --test`, supertest); React 19 + Vite + react-router + vitest; new client dependency `@xyflow/react`.

**Spec:** `docs/superpowers/specs/2026-12-17-workflow-builder-demo-design.md`

## Global Constraints

- Mongoose/MongoDB only. Do not add Prisma, Redis, BullMQ, or any new server process or container.
- No AI, Agent, Execute Flow, HTTP, Code, or approval nodes; no versions or publishing; no `/v1` API for other products.
- Four node types only: `trigger`, `condition`, `action`, `end`. Exactly one trigger per flow, and its id is `"trigger"`.
- Node code never mentions Gmail or any provider. Providers are reached only through a connection + skill (`email.reply`, …) checked against `ALLOWED_ACTIONS` in `platform/server/src/connector/policy.js`.
- One path at a time: no loops, no parallel branches. A run stops after 50 steps.
- Write skills use `Idempotency-Key = "<runId>-<nodeId>"` (must match `/^[A-Za-z0-9-]{8,128}$/`, so node ids match `/^[A-Za-z][A-Za-z0-9-]{0,39}$/`).
- A Run that would call a write skill on a connection whose connector catalog `auth` is not `"fake"` is refused with `409 CONFIRMATION_REQUIRED` unless the body has `confirmRealSend: true`. The server enforces this; the client shows the existing `ConfirmDialog`.
- Every flow, run and step query filters by the signed-in user. Another user's id answers `404 NOT_FOUND`.
- Connector results pass through `stripHtmlKeys` (`connector/sanitize.js`) before they are stored or returned.
- Server tests use database `connector_platform_test` (`assertTestDatabase`); route tests need MongoDB on `127.0.0.1:27017`. Client tests run with `VITE_SAMPLE_DATA=true` (vite config), so client API tests use `sampleApi`.
- Fake mode is refused in production: the all-fake demo runs locally.

## Review Focus

1. A reference to a node/field that does not exist (or to a node that runs later) must fail the step or the save. It must never send the literal text `{{…}}` in an email. Pinned in Tasks 1 and 2.
2. An email whose body contains `{{trigger.body}}` or similar must not be re-expanded when substituted into another field. Pinned in Tasks 1 and 2.
3. A Run against a real (non-fake) connection must not send without confirmation, even if the client forgets to ask. Pinned in Task 3 (server) and Task 6 (dialog).
4. A condition with an empty keyword is always true (`contains ""`); it must be rejected on save. Pinned in Task 1.
5. Another user's flow, run, or connection id must never be readable, runnable, or usable in an action node. Pinned in Task 3.

---

### Task 1: Reference resolver and flow validator

**Files:**
- Create: `platform/server/src/workflows/refs.js`
- Create: `platform/server/src/workflows/validate.js`
- Test: `platform/server/src/tests/workflows-refs.test.js`, `platform/server/src/tests/workflows-validate.test.js` (pure; no database)

**Interfaces:**
- Produces (`refs.js`):
  - `class FlowError extends Error { code: string }`
  - `NODE_ID_RE = /^[A-Za-z][A-Za-z0-9-]{0,39}$/`
  - `findRefs(template: string): { node: string, path: string }[]`
  - `resolveTemplate(template: string, state: Record<string, unknown>): string`. Replaces each `{{node.path}}` with the value at `state[node]` followed by `path` (dot-separated). Objects become `JSON.stringify`. Substituted values are **not** re-scanned. A missing node or path throws `FlowError("UNRESOLVED_REFERENCE", …)`.
  - `resolveDeep(value: unknown, state): unknown` applies `resolveTemplate` to every string inside plain objects and arrays.
- Produces (`validate.js`):
  - `TRIGGER_FIELDS = ["from", "subject", "body", "messageId"]`
  - `validateFlow(flow: {nodes, edges}, opts?: { forRun?: boolean }): string[]`. Returns problem messages; `[]` means valid. Node shape `{id, type, name?, config, position?}`, edge shape `{from, to, branch?}`.

- [ ] **Step 1: Write `workflows-refs.test.js`.** Tests (each with exact assertions):
  - `resolves a plain reference`: `resolveTemplate("Hi {{trigger.from}}", {trigger:{from:"a@b.c"}}) === "Hi a@b.c"`
  - `resolves nested path and hyphenated node ids`: `{{reply-1.data.id}}` with `{"reply-1":{data:{id:"X"}}}` gives `"X"`
  - `object values become JSON`
  - `unknown node throws UNRESOLVED_REFERENCE` and `unknown field throws UNRESOLVED_REFERENCE` (check `error.code`)
  - `substituted text is not expanded again`: state `{trigger:{subject:"{{trigger.body}}", body:"SECRET"}}`, template `"{{trigger.subject}}"` gives the literal `"{{trigger.body}}"`
  - `findRefs lists every reference`
  - `resolveDeep walks objects and arrays and leaves numbers alone`
- [ ] **Step 2: Run** `cd platform/server && node --test --test-concurrency=1 src/tests/workflows-refs.test.js`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `refs.js`** as specified above. Use one global regex `/\{\{\s*([A-Za-z][A-Za-z0-9-]*)\.([A-Za-z0-9_.]+)\s*\}\}/g` with a single `replace` pass (this is what guarantees no re-scan).
- [ ] **Step 4: Run the same command.** Expected: PASS.
- [ ] **Step 5: Write `workflows-validate.test.js`.** Use a helper `ok()` returning a minimal valid flow (`trigger → condition(contains "price" in "{{trigger.subject}}") → true: action(email.reply, fields.text "Hi {{trigger.from}}") → end; false: end`). Tests, each asserting the returned array has a problem whose text matches the quoted regex:
  - `valid flow has no problems` → `[]`
  - `more than 50 nodes` → `/at most 50 nodes/`
  - `bad node id` (`"1 bad"`) → `/node id/`; `duplicate id` → `/duplicate/`
  - `zero triggers` and `two triggers` → `/exactly one trigger/`; trigger with id other than `"trigger"` → `/trigger.*id/`
  - `unknown node type` → `/unknown node type/`
  - `edge to missing node` → `/unknown node/`
  - `condition edge branch must be true or false`; `non-condition edge must not have a branch`
  - `two edges from one node on the same branch` → `/one edge per branch/`
  - `cycle` → `/cycle/`
  - `empty keyword` (condition `value: "  "`) → `/keyword/`; unknown operator → `/operator/`
  - `reference to unknown node` → `/unknown node "ghost"/`; `reference to unknown trigger field` (`{{trigger.nope}}`) → `/trigger has no field "nope"/`; `reference to a node that runs later` → `/runs later|not upstream/`
  - `forRun: action without connectionId or skill` → `/choose a connection/` and `/choose a skill/`; the same flow without `forRun` has no such problem (drafts may be saved incomplete)
  - `forRun: a condition with only one outgoing branch is allowed` (missing branch simply ends the run)
- [ ] **Step 6: Run** `node --test --test-concurrency=1 src/tests/workflows-validate.test.js`. Expected: FAIL.
- [ ] **Step 7: Implement `validateFlow`** in `validate.js`. Upstream = ancestors by edges; detect cycles with DFS; collect refs from every string in each node's `config` via `findRefs`. Node-type names come from a constant `NODE_TYPE_NAMES = ["trigger","condition","action","end"]` defined in `validate.js` (Task 2's registry imports it, not the reverse).
- [ ] **Step 8: Run both test files.** Expected: PASS.
- [ ] **Step 9: Commit.** `git add platform/server/src/workflows platform/server/src/tests/workflows-refs.test.js platform/server/src/tests/workflows-validate.test.js && git commit -m "Add workflow reference resolver and flow validator"`

---

### Task 2: Node types and engine

**Files:**
- Create: `platform/server/src/workflows/nodeTypes.js`
- Create: `platform/server/src/workflows/engine.js`
- Test: `platform/server/src/tests/workflows-engine.test.js` (pure)

**Interfaces:**
- Consumes: `resolveDeep`, `FlowError` (Task 1); `NODE_TYPE_NAMES` (Task 1).
- Produces (`nodeTypes.js`):
  - `NODE_TYPES: Record<"trigger"|"condition"|"action"|"end", { type, label, configSchema, run }>`
  - `configSchema: { fields: { name: string, type: "text"|"longtext"|"select"|"fields", required?: boolean, options?: string[] }[] }`. This is what the client form is generated from. condition: `field` (text, holds a template), `operator` (select: `contains`, `not contains`, `equals`), `value` (text). action: `connectionId` (text), `skill` (text), `fields` (an object of skill-field-name → template). end: `result` (longtext). trigger: `source` (select: `email`).
  - `run(config: object /* already resolved */, ctx: { triggerData, runAction, runId, nodeId }): Promise<{ status: "done", output: object, branch?: "true"|"false" }>`
- Produces (`engine.js`):
  - `runFlow({ flow, runId, triggerData, runAction, saveStep, maxSteps = 50 }): Promise<{ status: "done"|"failed", result: unknown, error: {code,message}|null }>`
  - `runAction({ connectionId, skill, payload, idempotencyKey }): Promise<object>` (injected; Task 3 supplies the real one)
  - `saveStep({ seq, nodeId, type, input, output, branch, error, durationMs }): Promise<void>`; awaited before the next node starts.

- [ ] **Step 1: Write `workflows-engine.test.js`.** Build flows inline (the Task 1 `ok()` shape) and a fake `runAction` that records calls. Tests:
  - `walks trigger → condition(true) → action → end`: `saveStep` called in order `["trigger","cond…","reply…","end…"]` with `seq` 1..4; result `{status:"done"}`; trigger output equals `triggerData`
  - `false branch skips the action`: `runAction` not called
  - `contains is case-insensitive`; `not contains`; `equals` is exact after trimming
  - `action resolves references and passes the idempotency key`: `runAction` called with `{connectionId, skill:"email.reply", payload:{messageId:"FAKE-M3", text:"Hi meera@example.com"}, idempotencyKey: "run1234567-reply-price"}` (`runId: "run1234567"`)
  - `later nodes can use an earlier action's output`: end result `"{{reply-price.id}}"` resolves to the fake result's `id`
  - `unresolved reference fails the step, keeps earlier steps, calls nothing`: status `failed`, `error.code === "UNRESOLVED_REFERENCE"`, last saved step has `error.code`, `runAction` not called
  - `runAction error fails the run with its code`: fake throws `{code:"NOT_FOUND", message:"x"}` → `error.code === "NOT_FOUND"`
  - `email body with template text is sent literally`: `triggerData.body = "{{trigger.from}}"` and action text `"{{trigger.body}}"` → payload text is the literal `"{{trigger.from}}"`
  - `a loop that bypassed validation stops at maxSteps` (`maxSteps: 5`) → `error.code === "STEP_LIMIT"`
  - `saveStep is awaited before the next node`: a `saveStep` that delays 20 ms and pushes to a log; the next node's fake `runAction` pushes after it
- [ ] **Step 2: Run** `node --test --test-concurrency=1 src/tests/workflows-engine.test.js`. Expected: FAIL.
- [ ] **Step 3: Implement `NODE_TYPES`** per the interface. Condition output: `{ matched: boolean }` with `branch` `"true"`/`"false"`; trigger output is the `triggerData` as given; action output is whatever `runAction` returns; end output is `{ result }` and the engine's final `result` is that string.
- [ ] **Step 4: Implement `runFlow`** following the engine loop in the spec: start at the node with id `"trigger"`; `state[node.id] = output`; next node via the edge matching `branch` (a missing branch edge ends the run as `done`); time each step with `performance.now()`; on any thrown error record the step with `error:{code,message}` (use `error.code` if present, else `"STEP_FAILED"`) and return `failed`.
- [ ] **Step 5: Run the test file.** Expected: PASS.
- [ ] **Step 6: Commit.** `git add platform/server/src/workflows platform/server/src/tests/workflows-engine.test.js && git commit -m "Add workflow node types and engine"`

---

### Task 3: Models, routes, template and wiring

**Files:**
- Create: `platform/server/src/models/Flow.js`, `Run.js`, `RunStep.js` (follow `models/ConnectionOwner.js`: `mongoose.models.X || mongoose.model(...)`)
- Create: `platform/server/src/workflows/templates.js`
- Create: `platform/server/src/routes/flows.js`
- Modify: `platform/server/src/app.js` (mount the router)
- Test: `platform/server/src/tests/workflows-routes.test.js` (model on `actions.test.js`: same boot helper, `stubService`, `_test` database)

**Interfaces:**
- Consumes: `validateFlow` (T1); `runFlow`, `NODE_TYPES` (T2); existing `requireUser`, `getOwned`, `getAllowedAction`, `pickAllowedFields`, `stripHtmlKeys`, `ApiError`, `sendOk`, `ALLOWED_ACTIONS`.
- Produces:
  - Models. `Flow {ownerUserId: ObjectId idx, name: String, nodes: Mixed, edges: Mixed}` (timestamps); `Run {flowId, ownerUserId, status: "running"|"done"|"failed", triggerData: Mixed, result: Mixed, error: {code,message}|null, startedAt, finishedAt}`; `RunStep {runId idx, seq, nodeId, type, input: Mixed, output: Mixed, branch, error, durationMs}`.
  - `TEMPLATES: { id: "email-triage-keywords", name: string, flow: { nodes, edges } }[]`. Template: `trigger → cond-price (contains "price" in "{{trigger.subject}} {{trigger.body}}") → true: reply-price (action, skill email.reply, fields.messageId "{{trigger.messageId}}", text fixed pricing reply) → end-price; false → cond-complaint (contains "complaint") → true: reply-complaint → end-complaint; false → end-other`. Action `connectionId` is `""`.
  - `createFlowsRouter(config, { callService })`, mounted at `/api`. Routes (all `requireUser`):
    - `GET /node-types` → `{ nodeTypes: [{type,label,configSchema}], actions: ALLOWED_ACTIONS }`
    - `GET /flow-templates` → `{ templates: [{id,name}] }`
    - `GET /flows` → `{ flows: [{id,name,updatedAt}] }`; `POST /flows` body `{templateId}` or `{name,nodes,edges}` → `{ flow }` (201); `GET/PUT/DELETE /flows/:id`
    - `POST /flows/:id/runs` body `{ triggerData: {from,subject,body,messageId}, confirmRealSend?: boolean }` → `{ run, steps }`
    - `GET /runs/:id` → `{ run, steps }`
  - Save rules: `PUT`/`POST` run `validateFlow(flow)` (no `forRun`); problems → `ApiError("INVALID_INPUT", problems.join("; "), 400)`. Run rules: `validateFlow(flow, {forRun:true})` first, same error. `triggerData` must have non-empty string `from`, `subject`, `body`, `messageId`.
  - The real `runAction` given to the engine: `getOwned(userId, connectionId, callService)` (404 → step error `NOT_FOUND`); `getAllowedAction(connector, skill)` (missing → `ACTION_NOT_ALLOWED`); payload = `pickAllowedFields(allowed.fields, coerced)` where each field value is coerced by its policy type (`list`: split on commas and trim; `number`: `Number`; `boolean`: `=== "true"`; otherwise string); `callService("POST", "/v1/connections/<id>/actions/<skill>", { body, idempotencyKey, write: allowed.writes })`; return `stripHtmlKeys(result)`.
  - Confirmation guard (before creating the run): `GET /v1/connectors` once; for each action node whose connection resolves (ignore ones that do not; the step will fail properly) and whose skill `writes` and whose connector `auth !== "fake"`: if `confirmRealSend !== true` → `ApiError("CONFIRMATION_REQUIRED", "This flow would send through a real account. Confirm to continue.", 409)`.

- [ ] **Step 1: Write `workflows-routes.test.js`.** Stub handlers: `GET /v1/connections` (a gmail connection `conn_gmail`, `reference: userId`), `GET /v1/connectors` (`{connectors:[{id:"gmail",auth:"fake"}]}`, switchable to `"oauth"`), `POST …/actions/email.reply` (returns `{id:"FAKE-R1", html:"<b>x</b>"}`). Tests:
  - `401 without a session` on `GET /api/flows`
  - `creates from the template; lists only my flows`; a second user lists `[]`
  - `rejects an invalid flow with 400 INVALID_INPUT` (two triggers) and keeps the old flow on PUT
  - `another user gets 404 for GET, PUT, DELETE and run` of my flow
  - `the template validates, and only lacks connections for a run`: `validateFlow(template.flow)` is `[]`; with `forRun` the problems all match `/choose a connection/`
  - `run refuses a flow with no connection chosen` (400)
  - `fake-mode run: price email → reply sent`: flow = template with both `connectionId: "conn_gmail"`, triggerData subject "How much is the pro plan? price"; response `run.status === "done"`; steps' `nodeId`s are `["trigger","cond-price","reply-price","end-price"]`; the stub saw one `POST /v1/connections/conn_gmail/actions/email.reply` with header `idempotency-key === "<run.id>-reply-price"` and body `{messageId:"FAKE-M3", text:<template text>}`; the stored step output has no `html` key; `GET /api/runs/:id` returns the same steps
  - `no keyword match → end-other, no action request`
  - `real connection without confirmRealSend → 409 CONFIRMATION_REQUIRED` and the stub saw no action request; with `confirmRealSend:true` it runs
  - `action node using someone else's connection → run failed, step error NOT_FOUND, no action request`
  - `unresolved reference fails the run and sends nothing` (action text `"{{reply-price.nope}}"` is rejected at save; to reach the engine, save a valid flow and then set the field through the model directly)
  - `another user gets 404 for my run`
  - `GET /api/node-types lists email.reply with its fields`
- [ ] **Step 2: Run** `node --test --test-concurrency=1 src/tests/workflows-routes.test.js` (MongoDB must be running). Expected: FAIL.
- [ ] **Step 3: Implement** the models, `templates.js`, `flows.js` and mount in `app.js` with `app.use("/api", createFlowsRouter(config, client))` after the existing routers and before the 404 handler. Per run: create `Run{status:"running"}`, run the engine with `saveStep` writing `RunStep` rows, then update the Run with status/result/error/finishedAt.
- [ ] **Step 4: Run the new test file, then the whole server suite** `npm test` in `platform/server`. Expected: all PASS (existing tests unchanged).
- [ ] **Step 5: Commit.** `git add platform/server && git commit -m "Add workflow flows, runs and templates API"`

---

### Task 4: Client API layer, navigation and the Workflows list page

**Files:**
- Modify: `platform/client/src/api/http.js`, `platform/client/src/api/sample.js`, `platform/client/src/layout/nav.js`, `platform/client/src/layout/nav.test.js`, `platform/client/src/App.jsx`
- Create: `platform/client/src/pages/Workflows.jsx`
- Test: `platform/client/src/api/http.test.js` (extend), `platform/client/src/pages/Workflows.test.jsx`

**Interfaces:**
- Produces on both `httpApi` and `sampleApi` (same names and shapes as the server routes in Task 3):
  `nodeTypes()`, `flowTemplates()`, `listFlows()`, `getFlow(id)`, `createFlow(body)`, `updateFlow(id, body)`, `deleteFlow(id)`, `runFlow(id, { triggerData, confirmRealSend })`, `getRun(id)`.
  `sampleApi` keeps flows in memory (reset by `resetSampleState`); its `runFlow` returns a canned `done` run whose steps follow the flow's first-true path (enough for UI tests, not an engine copy); with `confirmRealSend` unset it throws `ApiError("CONFIRMATION_REQUIRED", …)` when the sample connection list contains a connection flagged `real: true`.
- Nav: item `{ id: "workflows", label: "Workflows", path: "/workflows", group: "main" }` placed directly after `agentflows`. Routes `/workflows` (list) and `/workflows/:id` (editor; Task 5 provides `WorkflowEditor.jsx`, so here the route renders `Placeholder` until then).

- [ ] **Step 1: Write tests.** `http.test.js`: `listFlows` GETs `/api/flows`; `createFlow({templateId})` POSTs with the `X-Requested-With: platform` header; `runFlow("f1", {triggerData:{…}})` POSTs `/api/flows/f1/runs` with that body; `deleteFlow` uses DELETE (follow the file's existing fetch-mock pattern). `nav.test.js`: Workflows appears after Agentflows and `activeNavId("/workflows/abc") === "workflows"`. `Workflows.test.jsx` (pattern of `ControlPlane.test.jsx`): lists flows by name; "New from template" creates one and navigates to `/workflows/<id>`; Delete asks for confirmation, then removes the row; empty state text when there are none.
- [ ] **Step 2: Run** `cd platform/client && npx vitest run src/api/http.test.js src/layout/nav.test.js src/pages/Workflows.test.jsx`. Expected: FAIL.
- [ ] **Step 3: Implement** the API methods, nav item, routes (add `"workflows"` to `REAL_PAGES` in `App.jsx`) and `Workflows.jsx` (use `api` from `../api/index.js`, `ConfirmDialog`, `ErrorNotice`; read those components first for their props).
- [ ] **Step 4: Run the three files, then `npx vitest run`.** Expected: all PASS.
- [ ] **Step 5: Commit.** `git add platform/client && git commit -m "Add Workflows list page and client API"`

---

### Task 5: Canvas editor

**Files:**
- Modify: `platform/client/package.json` (`npm install @xyflow/react` in `platform/client`), `platform/client/src/App.jsx` (route to the editor), `platform/client/src/styles.css`, `platform/client/src/test/setup.js` (only if React Flow needs `ResizeObserver`/`DOMMatrixReadOnly` stubs in jsdom)
- Create: `platform/client/src/workflows/graph.js`, `platform/client/src/workflows/NodeForm.jsx`, `platform/client/src/pages/WorkflowEditor.jsx`
- Test: `platform/client/src/workflows/graph.test.js`, `platform/client/src/workflows/NodeForm.test.jsx`, `platform/client/src/pages/WorkflowEditor.test.jsx`

**Interfaces:**
- Consumes: `api.getFlow`, `api.updateFlow`, `api.nodeTypes`, `api.connections` (T4); flow JSON shape (T1).
- Produces (`graph.js`, pure):
  - `newNode(type, existingIds: string[], position): FlowNode`. Id is `<type>-<n>` using the first free `n` (trigger is always `"trigger"`); default `config` per type (condition: operator `contains`, empty value; action: empty `connectionId`/`skill`, `fields: {}`).
  - `toRf(flow): { nodes, edges }` and `fromRf({ nodes, edges }, base: flow): flow` (round-trip preserves ids, config, positions, edge `branch` as the React Flow `sourceHandle`).
  - `referenceOptions(flow, nodeId): string[]`: `{{trigger.from}}`-style strings for every upstream node (trigger: the four `TRIGGER_FIELDS`; other nodes: `{{id.<field>}}` with a free-form note, as their output shape is skill-specific; offer `{{id.id}}` for actions).
  - `highlightRun(steps): { visitedIds: Set<string>, failedId: string|null }` (used in Task 6).
- Produces: `NodeForm({ node, nodeTypes, actions, connections, references, onChange })`. Fields come from the node type's `configSchema`; for an action node, the skill dropdown lists `Object.keys(actions[connection.connector])` and the per-skill fields come from `actions[connector][skill].fields` (required marked); each text field has an "Insert reference" `<select>` filled from `references` that appends the chosen reference to that field's value.
- Produces: `WorkflowEditor` at `/workflows/:id`: top bar (name input, **Save**, **Run** wired in Task 6), left palette (Condition, Action, End; Trigger is already on the canvas; click or drag to add), React Flow canvas (condition nodes have two source handles with ids `true` and `false`), right panel with `NodeForm` for the selected node, delete-node and delete-edge. **Save** calls `api.updateFlow`; a 400 `INVALID_INPUT` message is shown in an `ErrorNotice`; a successful save shows "Saved".

- [ ] **Step 1: Write tests.**
  - `graph.test.js`: `newNode` picks `action-1` then `action-2` given `["action-1"]`; `toRf`→`fromRf` round trip equals the original template flow; `referenceOptions` for `reply-price` includes `{{trigger.subject}}` and excludes `{{end-price.result}}`; `highlightRun` marks visited ids and the failed id.
  - `NodeForm.test.jsx`: a condition node renders field/operator/value inputs and calls `onChange` with the new config; an action node with a gmail connection lists `email.reply` in the skill dropdown and, after choosing it, shows `messageId` and `text` as required fields; choosing a reference appends it to the text field.
  - `WorkflowEditor.test.jsx` (sample api): loads a flow and shows its node names; editing the keyword then Save calls `updateFlow` with the new value; an `INVALID_INPUT` reply from `updateFlow` is displayed.
- [ ] **Step 2: Run** `npx vitest run src/workflows src/pages/WorkflowEditor.test.jsx`. Expected: FAIL.
- [ ] **Step 3: Implement** `graph.js`, `NodeForm.jsx`, `WorkflowEditor.jsx`; install `@xyflow/react`; add its stylesheet import and the editor styles. Use the platform's existing `ErrorNotice` and form styling.
- [ ] **Step 4: Run `npx vitest run`.** Expected: all PASS. Then `npm run build` in `platform/client`. Expected: build succeeds.
- [ ] **Step 5: Commit.** `git add platform/client && git commit -m "Add workflow canvas editor"`

---

### Task 6: Run dialog, run panel and path highlight

**Files:**
- Create: `platform/client/src/workflows/RunDialog.jsx`, `platform/client/src/workflows/RunPanel.jsx`
- Modify: `platform/client/src/pages/WorkflowEditor.jsx`, `platform/client/src/styles.css`
- Test: `platform/client/src/workflows/RunDialog.test.jsx`, extend `WorkflowEditor.test.jsx`

**Interfaces:**
- Consumes: `api.runFlow`, `highlightRun` (T5), `ConfirmDialog`.
- Produces: `RunDialog({ open, onRun(triggerData), onClose })`. Fields from, subject, body, messageId, prefilled with `from: "meera@example.com"`, `subject: "How much does the pro plan cost?"`, `body: "Hi, what is the price of the pro plan?"`, `messageId: "FAKE-M3"`, plus the help text "With a real Gmail account, use a real message id." Run is disabled while any field is empty.
- Produces: `RunPanel({ run, steps, onSelectNode })`: ordered steps (name, type, status, duration); each expands to input and output JSON; a failed step shows `error.code: message` in red.
- Editor behaviour: **Run** saves first (so the run uses what is on screen), opens `RunDialog`, calls `api.runFlow`; on `CONFIRMATION_REQUIRED` it opens `ConfirmDialog` ("This will send a real email through your connected account"); only on confirm does it call again with `confirmRealSend: true`; on success it shows `RunPanel` and highlights visited nodes (and the failed node in red) on the canvas.

- [ ] **Step 1: Write tests.** `RunDialog.test.jsx`: shows the defaults above; clearing a field disables Run; Run calls `onRun` with the four values. Editor tests (sample api): Run → dialog → panel lists steps and visited nodes have the visited marker; a `CONFIRMATION_REQUIRED` reply shows the confirm dialog, Cancel makes no second call, Confirm calls `runFlow` again with `confirmRealSend: true`; a failed step is shown with its error code.
- [ ] **Step 2: Run** `npx vitest run src/workflows/RunDialog.test.jsx src/pages/WorkflowEditor.test.jsx`. Expected: FAIL.
- [ ] **Step 3: Implement** the two components and the editor wiring.
- [ ] **Step 4: Run `npx vitest run`.** Expected: all PASS.
- [ ] **Step 5: Commit.** `git add platform/client && git commit -m "Add workflow run dialog, run panel and path highlight"`

---

### Task 7: End-to-end check in fake mode and docs

**Files:**
- Modify: `platform/README.md` (new section "Workflows demo")

- [ ] **Step 1: Start the stack locally in fake mode.** Connector: per `connector_service/README.md` ("Fake mode", `USE_FAKE_ADAPTERS=true`, `APP_ENV` not production, a `PRODUCTS` entry for `platform` whose secret is the platform's `CONNECTOR_PRODUCT_SECRET`), then `python -m connector_service.app`. Platform: `platform/server` `npm run dev` and `platform/client` `npm run dev`. Write the exact commands you used into the README section.
- [ ] **Step 2: Walk the demo script from the spec** in the browser at `http://localhost:5174`: sign in, Connected Apps → connect Gmail (fake); Workflows → New from template; choose the Gmail connection in both reply nodes; Save; Run with the default sample email → price branch, reply sent; change the sample subject/body to contain "complaint" → complaint branch; change both to something else → "other" end. Reload the page and confirm the flow persisted. Confirm the run panel shows the stored steps.
- [ ] **Step 3: Check the safety paths by hand:** remove a required reference target and see Save refuse it; temporarily run against a connection whose connector auth is not fake (or stop fake mode) and see the confirm dialog.
- [ ] **Step 4: Run both suites.** `cd platform/server && npm test`, `cd platform/client && npx vitest run && npm run build`. Expected: all PASS, build succeeds.
- [ ] **Step 5: Write the README section** (what the page does, how to run the fake-mode demo, what is deliberately not included, link to the spec). Do not claim anything that Step 2 and Step 3 did not show working.
- [ ] **Step 6: Commit.** `git add platform/README.md && git commit -m "Document the workflows demo"`

---

## Self-review notes

- **Spec coverage:** canvas page (T5), four node types (T2), save/reload (T3, T5), engine with references and step records (T1, T2, T3), Run button with sample email and path/step view (T6), Action through the existing connector path (T3), shipped template (T3), real-send confirmation (T3, T6), per-user ownership (T3), fake-mode and live-trigger notes (T7, out of scope for build). Spec open item 1 (fake Gmail reply ids; creating a fake connection from the UI) is settled by reading the code: replies need a known fake id (`FAKE-M1`–`FAKE-M3`, default `FAKE-M3`), and `POST /api/connections/session` already creates fake connections.
- **Type consistency:** node ids/regex, `TRIGGER_FIELDS`, `runFlow`/`runAction`/`saveStep` signatures, API method names and response shapes are used identically in T1 to T6.
- **Left to the implementer:** file-level styling, React Flow props, exact error wording, template reply text.
