import { useState } from "react";

// The field names the connector itself uses, so `{{trigger.sender}}` in the
// canvas and this form mean the same thing.
const SAMPLE = {
  id: "FAKE-M3",
  sender: "meera@example.com",
  subject: "How much does the pro plan cost?",
  text: "Hi, what is the price of the pro plan?",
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
          <label htmlFor="run-sender">From</label>
          <input id="run-sender" value={values.sender} onChange={set("sender")} />
        </div>
        <div className="node-form__field">
          <label htmlFor="run-subject">Subject</label>
          <input id="run-subject" value={values.subject} onChange={set("subject")} />
        </div>
        <div className="node-form__field">
          <label htmlFor="run-text">Body</label>
          <textarea id="run-text" rows={4} value={values.text} onChange={set("text")} />
        </div>
        <div className="node-form__field">
          <label htmlFor="run-message-id">Message id</label>
          <input id="run-message-id" value={values.id} onChange={set("id")} />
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
