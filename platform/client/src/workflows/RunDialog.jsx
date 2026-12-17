import { useState } from "react";

const SAMPLE = {
  from: "meera@example.com",
  subject: "How much does the pro plan cost?",
  body: "Hi, what is the price of the pro plan?",
  messageId: "FAKE-M3",
};

/** Asks for the sample email a run starts from. */
export function RunDialog({ open, onRun, onClose }) {
  const [values, setValues] = useState(SAMPLE);
  if (!open) return null;

  const complete = Object.values(values).every((v) => v.trim() !== "");
  const set = (name) => (e) => setValues((prev) => ({ ...prev, [name]: e.target.value }));

  return (
    <div className="confirm-dialog" role="dialog" aria-modal="true" aria-label="Run workflow">
      <h3 className="confirm-dialog__title">Run with a sample email</h3>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (complete) onRun({ ...values });
        }}
      >
        <div className="node-form__field">
          <label htmlFor="run-from">From</label>
          <input id="run-from" value={values.from} onChange={set("from")} />
        </div>
        <div className="node-form__field">
          <label htmlFor="run-subject">Subject</label>
          <input id="run-subject" value={values.subject} onChange={set("subject")} />
        </div>
        <div className="node-form__field">
          <label htmlFor="run-body">Body</label>
          <textarea id="run-body" rows={4} value={values.body} onChange={set("body")} />
        </div>
        <div className="node-form__field">
          <label htmlFor="run-message-id">Message id</label>
          <input id="run-message-id" value={values.messageId} onChange={set("messageId")} />
          <small>
            FAKE-M1 to FAKE-M3 work in fake mode. With a real Gmail account, use a real message id.
          </small>
        </div>
        <div className="panel__row">
          <button type="submit" className="btn btn--primary" disabled={!complete}>
            Run now
          </button>
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}
