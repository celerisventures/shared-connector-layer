# Celeris Bridge as a product on the Connector Service

## Intent

Celeris Bridge was a control panel only. It now also uses the Connector Service like any other product
(Memry, VoiceLink): people connect their tools inside Bridge, and Bridge is listed among the connected products.

## Goals

- A signed-in person can connect and disconnect all ten tools from Bridge.
- Connected Apps keeps listing each tool and the products connected to it, with counts.
- Bridge appears in that list as **Celeris Bridge** once it has at least one connection to the tool.
- Credentials, Variables, API Keys and Workflows stay.

## Not included

- Running Jira or Teams actions from Bridge (connecting only).
- Showing other products' accounts or users. They stay counts only.
- Changing how other products connect.
- Renaming the internal product ID `platform`, so no data or settings move.

## Approaches

- **A. One page per tool:** accounts, actions and connected products together. Everything in one place, longer page.
- **B. Two pages per tool (chosen):** the product list stays as it is, with a button to a second page for accounts
  and actions. The current page barely changes, at the cost of one more click to connect.

## Design

**Screens**

- `/connected-apps/:connector`: today's product list plus a **Manage your accounts** button. The `platform` row
  reads "Celeris Bridge".
- `/connected-apps/:connector/accounts`: the existing connect page (`ToolDetail.jsx`): your accounts, Connect,
  Disconnect (with confirmation) and the action form. Its back link goes to the tool's product list. Its
  "View activity" link is removed, since that route only redirects.
- `/connected`: the existing sign-in return page (`Connected.jsx`) is routed again and lands on the tool's
  accounts page.

**Rules**

- A person sees and manages only their own accounts (the server's existing ownership check).
- Product counts include every Bridge user's connections.

**Tools that cannot connect today**

- **Jira and Teams:** add them to the server's allow list with no actions. The accounts page shows no action
  panel for a tool with none.
- **Jira with several sites:** the service answers `site_required`. The page offers an optional site address
  field for Jira, sent as `siteUrl`, and the return page says to fill it in and connect again.
- **WhatsApp (live mode):** Connect asks for a phone number. The server forwards it, and the page shows the
  returned pairing code. The account shows as waiting until the service's worker finishes pairing; a refresh
  button reloads the list. Fake mode connects in one click, as other tools do.

## Testing

Test-first. Client: the button and both new routes, the Celeris Bridge label, the return page, the Jira site
field, the WhatsApp pairing code, sample-data mode. Server: Jira and Teams can start a connection, `phone` and
`siteUrl` are forwarded, another user's connection is still refused. Real provider sign-ins are not covered by
tests and need a manual check with configured credentials.

## Documentation

Update `platform/README.md`, which says end users do not connect tools in Bridge, and note the change of
direction in `platform/docs/plan.md`.
