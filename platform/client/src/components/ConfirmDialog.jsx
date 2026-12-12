export function ConfirmDialog({
  open,
  title = "Confirm",
  message,
  confirmLabel = "Confirm",
  onConfirm,
  onCancel,
  danger = false,
}) {
  if (!open) return null;
  return (
    <div className="confirm-dialog" role="dialog" aria-modal="true" aria-label={title}>
      <h3 className="confirm-dialog__title">{title}</h3>
      <p className="confirm-dialog__message">{message}</p>
      <div className="panel__row">
        <button
          type="button"
          className={danger ? "btn btn--danger" : "btn btn--primary"}
          onClick={onConfirm}
        >
          {confirmLabel}
        </button>
        <button type="button" className="btn btn--ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
