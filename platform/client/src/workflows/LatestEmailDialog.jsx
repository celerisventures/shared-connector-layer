/** Shows the email a real run will act on, before anything is sent. */
export function LatestEmailDialog({ email, sends, onRun, onClose }) {
  if (!email) return null;
  return (
    <div className="confirm-dialog" role="dialog" aria-modal="true" aria-label="Latest email">
      <h3 className="confirm-dialog__title">Latest email</h3>
      <p>
        <strong>From:</strong> {email.sender}
      </p>
      <p>
        <strong>Subject:</strong> {email.subject}
      </p>
      <pre className="code-block">{email.text}</pre>
      {sends ? <p>If a rule matches, a real reply goes to this sender.</p> : null}
      <div className="panel__row">
        <button type="button" className="btn btn--primary" onClick={() => onRun(email)}>
          {sends ? "Run and send for real" : "Run"}
        </button>
        <button type="button" className="btn btn--ghost" onClick={onClose}>
          Cancel
        </button>
      </div>
    </div>
  );
}
