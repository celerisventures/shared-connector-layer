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

/** The newest message not sent by `ownAddress`, or null. Items come newest first. */
export function latestReceived(items, ownAddress) {
  const own = String(ownAddress || "").toLowerCase();
  const email = (items || []).find((m) => addressOf(m.sender) !== own);
  if (!email) return null;
  return {
    from: email.sender || "(unknown sender)",
    subject: email.subject?.trim() || "(no subject)",
    body: newText(email.text) || "(no text)",
    messageId: email.id,
  };
}
