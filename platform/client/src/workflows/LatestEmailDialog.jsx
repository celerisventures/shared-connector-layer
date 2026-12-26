/** Shows the email a real run will act on, before anything is sent. */
export function LatestEmailDialog({ email, sends, onRun, onClose }) {
  if (!email) return null;
  return (
    <div className="modal-backdrop">
      <div className="modal modal--narrow" role="dialog" aria-modal="true" aria-label="Latest email">
        <header className="modal__header">
          <h2>Latest email</h2>
          <p className="modal__subtitle">The workflow will run on the newest email you received.</p>
        </header>
        <dl className="email-preview">
          <dt>From</dt>
          <dd>{email.sender}</dd>
          <dt>Subject</dt>
          <dd>{email.subject}</dd>
        </dl>
        <pre className="code-block email-preview__body">{email.text}</pre>
        {sends ? (
          <p className="modal__warning">If a rule matches, a real reply goes to this sender.</p>
        ) : null}
        <footer className="modal__footer">
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className={sends ? "btn btn--danger" : "btn btn--primary"}
            onClick={() => onRun(email)}
          >
            {sends ? "Run and send for real" : "Run"}
          </button>
        </footer>
      </div>
    </div>
  );
}
