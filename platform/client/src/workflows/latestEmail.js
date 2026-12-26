/** Turns the mailbox listing into the email a run starts from. */

const addressOf = (sender) => {
  const match = /<([^>]*)>/.exec(sender || "");
  return (match ? match[1] : sender || "").trim().toLowerCase();
};

/** Only what the sender wrote now: quoted earlier mail would match keywords too. */
function newText(text) {
  const own = String(text || "")
    .replace(/\r\n/g, "\n")
    .split(/\nOn [^\n]*(?:\n[^\n]*)?wrote:/)[0];
  return own
    .split("\n")
    .filter((line) => !line.startsWith(">"))
    .join("\n")
    .trim()
    .slice(0, 20000);
}

/**
 * The newest message not sent by `ownAddress`, or null. Items come newest first.
 *
 * The connector's own field names are kept, so `{{trigger.sender}}` means the
 * same thing here, in the catalog and in the adapter. Only `text` is changed:
 * quoted earlier mail is cut off, since it would match keywords too.
 */
export function latestReceived(items, ownAddress) {
  const own = String(ownAddress || "").toLowerCase();
  const email = (items || []).find((m) => addressOf(m.sender) !== own);
  if (!email) return null;
  return {
    ...email,
    sender: email.sender || "(unknown sender)",
    subject: email.subject?.trim() || "(no subject)",
    text: newText(email.text) || "(no text)",
  };
}
