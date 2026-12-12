export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;

/** Build the action payload from form values; omit empty optionals; coerce types. */
export function buildPayload(fields, values) {
  const payload = {};
  for (const field of fields || []) {
    const raw = values[field.name];
    if (raw === undefined || raw === null || raw === "") continue;
    if (field.type === "number") {
      const n = typeof raw === "number" ? raw : Number(raw);
      if (Number.isNaN(n)) continue;
      payload[field.name] = Math.trunc(n);
    } else if (field.type === "boolean") {
      payload[field.name] = raw === true || raw === "true";
    } else if (field.type === "list") {
      payload[field.name] = Array.isArray(raw)
        ? raw
        : String(raw)
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean);
    } else if (field.type === "file") {
      payload[field.name] = raw;
    } else {
      payload[field.name] = raw;
    }
  }
  return payload;
}

export function payloadFingerprint(payload) {
  return JSON.stringify(payload);
}

export function confirmMessage(actionName, payload) {
  switch (actionName) {
    case "message.send":
      return `Send message to ${payload.target || "the selected channel"}?`;
    case "email.send":
      return `Send email to ${(payload.to || []).join(", ") || "recipients"}?`;
    case "email.reply":
      return `Reply to message ${payload.messageId || ""}?`;
    case "calendar.createEvent":
      return `Create event "${payload.title || ""}"?`;
    case "calendar.updateEvent":
      return `Replace event ${payload.eventId || ""} with these values?`;
    case "calendar.cancelEvent":
      return `Cancel event ${payload.eventId || ""}? This cannot be undone.`;
    case "drive.upload":
      return `Upload file "${payload.name || ""}"?`;
    case "drive.delete":
      return `Delete file ${payload.fileId || ""}? This cannot be undone.`;
    default:
      return `Run ${actionName}?`;
  }
}

export function isDestructiveWrite(actionName) {
  return (
    actionName === "drive.delete" || actionName === "calendar.cancelEvent"
  );
}

/** Map getEvent / create-shaped result into updateEvent form values (camelCase fields). */
export function eventResultToFormValues(event) {
  if (!event || typeof event !== "object") return {};
  return {
    eventId: event.id || "",
    title: event.title || "",
    startAt: event.start_at || "",
    endAt: event.end_at || "",
    description: event.description || "",
    location: event.location || "",
    allDay: Boolean(event.all_day),
    attendees: Array.isArray(event.attendees) ? event.attendees.join(", ") : "",
    calendarId: event.calendar_id || "",
  };
}

export function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    if (file.size > MAX_UPLOAD_BYTES) {
      reject(new Error("File is larger than 5 MB"));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const base64 = result.includes(",") ? result.split(",")[1] : result;
      resolve({
        name: file.name,
        mimeType: file.type || "application/octet-stream",
        contentBase64: base64,
      });
    };
    reader.onerror = () => reject(new Error("Failed to read file"));
    reader.readAsDataURL(file);
  });
}

export function triggerDownload({ name, mime_type, contentBase64 }) {
  const binary = atob(contentBase64 || "");
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  const blob = new Blob([bytes], {
    type: mime_type || "application/octet-stream",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name || "download";
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
