# Connector Service: Dev B plan (Mail + Drive + Calendar)

**Date:** 5 December 2026
**Owner:** Dev B
**Branch:** `connector/email` (shared Dev B branch; open PRs into `connector-layer`)
**Base plan (unchanged):** `docs/CONNECTOR_SERVICE_PLAN.md`
**Architecture reference:** `docs/Connector-Layer-Architecture.pdf`

**Purpose:** extend Dev B beyond Gmail/Outlook mail to also cover **Drive** and **Calendar**, without changing Dev A’s Slack/Darwinbox work or rewriting the base plan.

---

## 0. Relationship to the base plan

| Rule | Detail |
|---|---|
| Base plan stays source of truth for Dev A | Do **not** edit Dev A tasks, Slack/Darwinbox adapters, or merge points that only belong to A |
| Shared rules still apply | Replies/errors, auth, tenancy, encryption, idempotency, fakes, async, vendor host rules from base plan §3 |
| Existing mail contracts stay | `ports/email_service.py` and `core/email.py` already agreed; do not change them without both developers |
| New work is additive | Drive and Calendar get **new** ports, types, adapters, and action files |
| Shared files | In `config/registry.py`, `requirements.txt`, `.env.example`: **add lines only, never reorder** |
| Never | Commit `.env` or secrets; touch `server/` or `client/` |

If this plan conflicts with the base plan on mail (B1–B10), **prefer the base plan** for mail and treat this file as the extension for Drive/Calendar plus the Dev B sequencing.

---

## 1. Scope

### In scope (Dev B)

| Area | Connectors | Notes |
|---|---|---|
| Mail | `gmail`, `outlook` | As in base plan B2–B6 |
| Drive | `google_drive`, `onedrive` | List/get/upload/download metadata; no full file sync engine |
| Calendar | `google_calendar`, `outlook_calendar` | List/get/create/update/cancel events; primary calendar first |
| Platform | Task queue, idempotency, mail events, rate limits | Base plan B7–B10 |

### Out of scope (this plan)

- Slack, Darwinbox (Dev A)
- Changing existing Chat/HR/OAuth/Metadata/Secret ports
- Full Drive sync clients, sharing ACL UIs, Meet/Teams meeting bots
- Workflow Builder, `/mcp`, VoiceLink SDK migration
- Editing `docs/CONNECTOR_SERVICE_PLAN.md` Dev A sections

### Product shape

Each Google/Microsoft capability is its **own connector name** in the registry (not one mega “google” connector). That keeps OAuth scopes and fake connections clear:

```
gmail              → EmailService
outlook            → EmailService
google_drive       → DriveService
onedrive           → DriveService
google_calendar    → CalendarService
outlook_calendar   → CalendarService
```

One Google Cloud OAuth client (or one Entra app) may back several connectors, but each connection row still has one `connector` value and one sealed credential.

---

## 2. Folder additions (Dev B only)

Do not move or rename Dev A folders. Add:

```
connector_service/
├── ports/
│   ├── email_service.py              (existing, B — do not change without agreement)
│   ├── task_queue_service.py         (existing, B)
│   ├── drive_service.py              NEW
│   └── calendar_service.py           NEW
├── core/
│   ├── email.py                      (existing)
│   ├── jobs.py                       (existing)
│   ├── drive.py                      NEW
│   └── calendar.py                   NEW
├── adapters/
│   ├── email/                        gmail_*, outlook_*, fake_email.py
│   ├── drive/                        google_drive.py, onedrive.py, fake_drive.py, *_oauth.py as needed
│   ├── calendar/                     google_calendar.py, outlook_calendar.py, fake_calendar.py, *_oauth.py as needed
│   └── task_queue/                   atlas_task_queue.py, memory_task_queue.py
├── application/
│   ├── email_actions.py              NEW (B2)
│   ├── drive_actions.py              NEW
│   ├── calendar_actions.py           NEW
│   └── (idempotency / events / queue workers as B7–B10 require)
```

Register new connectors only by **appending** lines in `config/registry.py` and `CONNECTORS`.

---

## 3. Contracts (propose → agree → code)

**Stop and agree with Dev A before merging new `ports/` or `core/` types.** Until agreed, implement fakes behind draft types on `connector/email` only.

### 3.1 Drive types (`core/drive.py`)

| Type | Fields |
|---|---|
| `DriveFile` | `id, name, mime_type, size, parent_id, modified_at, web_url` |
| `DriveFilePage` | `items: list[DriveFile], next_page_token` |
| `DriveUpload` | `name, mime_type, content: bytes, parent_id: str \| None` |
| `DriveDownload` | `id, name, mime_type, content: bytes` |

### 3.2 Calendar types (`core/calendar.py`)

| Type | Fields |
|---|---|
| `CalendarRef` | `id, name, primary: bool` |
| `CalendarEvent` | `id, calendar_id, title, description, location, start_at, end_at, all_day, attendees: list[str], status, updated_at` |
| `EventDraft` | `title, description, location, start_at, end_at, all_day, attendees: list[str], calendar_id: str \| None` |
| `EventPage` | `items: list[CalendarEvent], next_page_token` |
| `EventFilter` | `calendar_id: str \| None, after, before, query: str \| None` |

Times are UTC `datetime` unless `all_day` is true (then date-only semantics in the adapter).

### 3.3 Ports (all methods `async`)

```python
class DriveService(ABC):
    list_files(credential, page_token: str | None = None, limit: int = 50,
               query: str | None = None) -> DriveFilePage
    get_file(credential, file_id: str) -> DriveFile
    download(credential, file_id: str) -> DriveDownload
    upload(credential, draft: DriveUpload) -> DriveFile
    delete(credential, file_id: str) -> None

class CalendarService(ABC):
    list_calendars(credential) -> list[CalendarRef]
    list_events(credential, filters: EventFilter, page_token: str | None = None,
                limit: int = 50) -> EventPage
    get_event(credential, event_id: str, calendar_id: str | None = None) -> CalendarEvent
    create_event(credential, draft: EventDraft) -> CalendarEvent
    update_event(credential, event_id: str, draft: EventDraft,
                 calendar_id: str | None = None) -> CalendarEvent
    cancel_event(credential, event_id: str, calendar_id: str | None = None) -> None
```

Mail port remains exactly as in the base plan / existing code.

### 3.4 Actions (registered in Dev B action files)

**Mail (existing plan):**  
`email.send`, `email.reply`, `email.get`, `email.list`, `email.listNew`

**Drive:**  
`drive.list {query?, pageToken?, limit?}`  
`drive.get {fileId}`  
`drive.download {fileId}`  
`drive.upload {name, mimeType, contentBase64, parentId?}`  
`drive.delete {fileId}`  (writes; needs `Idempotency-Key` once B7 is live)

**Calendar:**  
`calendar.listCalendars`  
`calendar.listEvents {calendarId?, after?, before?, query?, pageToken?, limit?}`  
`calendar.getEvent {eventId, calendarId?}`  
`calendar.createEvent {...}`  
`calendar.updateEvent {eventId, ...}`  
`calendar.cancelEvent {eventId, calendarId?}`

Write actions (`drive.upload`, `drive.delete`, `calendar.createEvent`, `calendar.updateEvent`, `calendar.cancelEvent`, plus mail send/reply) follow base plan idempotency rules once B7 is merged.

### 3.5 Environment (append only)

Add to `connector_service/.env.example` (and local `.env`, never committed):

```
# Google (one OAuth client can serve gmail + google_drive + google_calendar)
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=

# Microsoft (one Entra app can serve outlook + onedrive + outlook_calendar)
MICROSOFT_CLIENT_ID=
MICROSOFT_CLIENT_SECRET=
MICROSOFT_TENANT=common
```

Redirect URIs (tunnel → port 5100):

```
{PUBLIC_BASE_URL}/v1/oauth/gmail/callback
{PUBLIC_BASE_URL}/v1/oauth/outlook/callback
{PUBLIC_BASE_URL}/v1/oauth/google_drive/callback
{PUBLIC_BASE_URL}/v1/oauth/onedrive/callback
{PUBLIC_BASE_URL}/v1/oauth/google_calendar/callback
{PUBLIC_BASE_URL}/v1/oauth/outlook_calendar/callback
```

### 3.6 Suggested OAuth scopes (confirm when creating apps)

| Connector | Scopes (starting set) |
|---|---|
| `gmail` | Gmail send + readonly as needed for get/list/history |
| `google_drive` | `https://www.googleapis.com/auth/drive.file` (prefer narrow); widen only if product requires |
| `google_calendar` | `https://www.googleapis.com/auth/calendar.events` |
| `outlook` | Graph `Mail.ReadWrite`, `Mail.Send`, offline_access |
| `onedrive` | Graph `Files.ReadWrite` |
| `outlook_calendar` | Graph `Calendars.ReadWrite` |

Prefer the narrowest scopes that still pass the “done when” checks. Document final scopes in the adapter module docstring.

---

## 4. Tasks (Dev B only)

Sizes: S = 1, M = 2, L = 3. Same discipline as the base plan: failing test → implement → all tests pass → one commit per task. Tests use fakes / recorded responses, never live vendors in CI.

### Track M — Mail & platform (from base plan)

- [x] **B1 (S)** Contracts review (base plan §3–4). *Done.*
- [x] **B2 (M) Fake email adapter and five email actions.**
  *Needs:* A2 (merged).
  *Done when:* all five answer in fake mode with shared email types.
- [x] **B3 (L) Google OAuth + Gmail `send`, `reply`.** *(Outlook deferred while Azure is blocked.)*
- [x] **B4 (L) Gmail `get_message`, `list_messages`, `list_new`.**
- [x] **B5 (L) Microsoft OAuth + Outlook `send`, `reply`.**
- [x] **B6 (L) Outlook read/list/`list_new` (inbox only).**
- [x] **B7 (M) Idempotency** on write actions (base §3.4).
- [x] **B8 (M) Task queue + scheduler** (memory + Mongo).
- [x] **B9 (M) Event delivery + `mail.received`.**
- [x] **B10 (S) Rate limiting + connection health.**

### Track D — Drive (new; does not block Dev A)

- [ ] **BD1 (S) Agree Drive contracts** (`core/drive.py`, `ports/drive_service.py`) with Dev A; merge types only after agreement.
  *Needs:* B1.
- [ ] **BD2 (M) Fake drive adapter + drive actions.**
  *Needs:* BD1, A2.
  *Done when:* list/get/download/upload/delete work in fake mode.
- [ ] **BD3 (L) Google Drive real adapter** (OAuth reuse pattern from B3).
  *Needs:* BD2, B3 (Google OAuth client exists).
  *Done when:* upload then get returns same id; delete is idempotent at the vendor or mapped cleanly; revoked token → `NEEDS_RECONNECT`.
- [ ] **BD4 (L) OneDrive real adapter** (Graph).
  *Needs:* BD2, B5.
  *Done when:* same checks as BD3.

### Track C — Calendar (new; does not block Dev A)

- [ ] **BC1 (S) Agree Calendar contracts** (`core/calendar.py`, `ports/calendar_service.py`) with Dev A.
  *Needs:* B1.
- [ ] **BC2 (M) Fake calendar adapter + calendar actions.**
  *Needs:* BC1, A2.
  *Done when:* list calendars/events, get, create, update, cancel work in fake mode.
- [ ] **BC3 (L) Google Calendar real adapter.**
  *Needs:* BC2, B3.
  *Done when:* create stays in the chosen calendar; cancel is not a silent no-op; revoked → `NEEDS_RECONNECT`.
- [ ] **BC4 (L) Outlook Calendar real adapter.**
  *Needs:* BC2, B5.
  *Done when:* same checks as BC3; prefer immutable IDs where Graph allows.

### Optional later (not required to close this plan)

- [x] **BX1** Calendar/`drive` change events into the B9 delivery pipeline (`calendar.updated`, `drive.fileChanged`)
- [ ] **BX2** Shared Google/Microsoft OAuth helper module (still one factory registration line per connector)

---

## 5. Implementation order (keeps Dev A unblocked)

```
Already done     B1, merge point 1 (A1–A8 on connector-layer)

Next             B2 (fake email)     ── parallel ──► B8 (task queue)
                 BD1 / BC1 (agree new contracts; ask before merging ports/core)

Then             B7 (idempotency)
                 BD2 / BC2 (fake drive + fake calendar)

Then             B3 → B4 (Gmail)      and/or      B5 → B6 (Outlook)
                 BD3 after B3         BD4 after B5
                 BC3 after B3         BC4 after B5

Then             B9 → B10
```

**Conflict avoidance with Dev A**

1. Work only on `connector/email`.
2. Do not edit `adapters/chat/`, `adapters/hr/`, or Dev A application files.
3. Append-only in shared config files.
4. Ask before any change to existing `ports/` or `core/` (including email).
5. Merge often into `connector-layer` in small PRs (fake mail, then fake drive/calendar, then one real provider at a time).

---

## 6. Merging (Dev B PRs)

| PR theme | Branch → base | Review focus |
|---|---|---|
| Fake email (B2) | `connector/email` → `connector-layer` | Actions + fake only; no port edits |
| Drive/Calendar contracts (BD1/BC1) | same | **Dev A must approve** new ports/types |
| Fake drive + calendar (BD2/BC2) | same | Fakes + actions; registry append |
| Gmail / Outlook real (B3–B6) | same | OAuth, no secrets in logs, NEEDS_RECONNECT |
| Drive/Calendar real (BD3–4, BC3–4) | same | Scopes, host allowlist, error mapping |
| Queue / idempotency / events (B7–B10) | same | Base plan §3.4 and §8 |

Same merge ritual as the base plan: fetch → merge `origin/connector-layer` → `pytest connector_service/tests` → PR into `connector-layer` → ask before push if team rules require it.

---

## 7. Vendor setup checklist (when leaving fake mode)

### Google Cloud

1. Create (or reuse) a project and OAuth 2.0 Web client.
2. Enable APIs: Gmail API, Google Drive API, Google Calendar API.
3. Add all Google redirect URIs above.
4. Put `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` in `connector_service/.env`.

### Microsoft Entra

1. App registration, platform Web, add Outlook/OneDrive/Calendar redirect URIs.
2. API permissions: Mail, Files, Calendars (delegated) + admin consent if required.
3. Put `MICROSOFT_CLIENT_ID` / `MICROSOFT_CLIENT_SECRET` / `MICROSOFT_TENANT` in `.env`.

### Local run

```
USE_FAKE_ADAPTERS=true   # until real OAuth apps exist
MONGODB_URI=mongodb://127.0.0.1:27017/
MONGODB_DB=connector_service
```

Fake connections: `POST /v1/connections/fake` with `{"connector":"gmail"}` (and later `google_drive`, `google_calendar`, etc.).

---

## 8. Review focus (additions for Drive/Calendar)

1. Download/upload responses never log file bytes or access tokens.
2. `drive.delete` / `calendar.cancelEvent` do not invent success if the vendor said not found (`NOT_FOUND`).
3. Query/path parameters cannot redirect the adapter to another host.
4. Fake mode never calls Google or Microsoft.
5. New connectors appear in `GET /v1/connectors` only when registered.

---

## 9. Open items

| Item | Who | Effect |
|---|---|---|
| Agree Drive + Calendar ports/types (BD1, BC1) | B + A | Blocks merging new `ports/` / `core/` files |
| Narrow vs wide Drive scope (`drive.file` vs full drive) | B + product | Security and consent screens |
| OneDrive vs “SharePoint sites” depth | B + product | May keep BD4 to personal OneDrive only |
| Whether calendar/drive events join B9 in this round | B | BX1 optional |
| Update base plan §1 “mail only” wording | B + A + senior | Optional; this file can stand alone |

---

## 10. Immediate next step

1. Keep `docs/CONNECTOR_SERVICE_PLAN.md` as-is for Dev A.
2. On `connector/email`, implement **B2** (fake email + five actions) first — no Drive/Calendar code required for that commit.
3. In parallel, share BD1/BC1 contracts from §3 of this file with Dev A for agreement before adding `ports/drive_service.py` / `ports/calendar_service.py`.
