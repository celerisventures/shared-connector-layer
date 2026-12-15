export default function Placeholder({ title = "Module" }) {
  return (
    <div className="page">
      <header className="page__header">
        <h1>{title}</h1>
        <p className="page__subtitle">Coming soon</p>
      </header>
      <div className="empty-state" data-testid="placeholder-empty">
        This module has no content yet.
      </div>
    </div>
  );
}
