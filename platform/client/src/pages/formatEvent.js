function pick(data, ...keys) {
  if (!data || typeof data !== "object") return [];
  return keys
    .map((key) => {
      const value = data[key];
      if (value === undefined || value === null || value === "") return null;
      return `${key}=${value}`;
    })
    .filter(Boolean);
}

/**
 * Human-readable one-liner for an activity event. Never throws on missing fields.
 */
export function formatEventLine(event) {
  const type = event?.type || "unknown";
  const data = event?.data && typeof event.data === "object" ? event.data : {};
  const connector = event?.connector || "";

  if (type === "message.received") {
    const parts = pick(data, "channelId", "userId", "text", "ts");
    return parts.length
      ? `message.received · ${parts.join(" · ")}`
      : "message.received";
  }

  if (type === "mail.received") {
    const parts = pick(data, "subject", "sender", "messageId", "id");
    return parts.length
      ? `mail.received · ${parts.join(" · ")}`
      : "mail.received";
  }

  if (type === "calendar.updated") {
    const parts = pick(data, "eventId", "id", "title", "status");
    return parts.length
      ? `calendar.updated · ${parts.join(" · ")}`
      : "calendar.updated";
  }

  if (type === "drive.fileChanged") {
    const parts = pick(data, "fileId", "id", "name", "mime_type");
    return parts.length
      ? `drive.fileChanged · ${parts.join(" · ")}`
      : "drive.fileChanged";
  }

  if (/^(contact|deal|company)\.(created|updated|deleted)$/.test(type)) {
    const parts = pick(data, "id", "property", "value", "name", "email");
    return parts.length ? `${type} · ${parts.join(" · ")}` : type;
  }

  return connector ? `${type} · ${connector}` : type;
}
