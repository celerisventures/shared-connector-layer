import { NODE_ICONS } from "./icons.jsx";

const STATUS_TEXT = { done: "Run finished", failed: "Run failed", running: "Running" };

function totalMs(steps) {
  return steps.reduce((sum, s) => sum + (Number(s.durationMs) || 0), 0);
}

/** One run: its steps in order as a timeline, each expandable to input and output. */
export function RunPanel({ run, steps, names = {}, selectedId = null, onSelectNode }) {
  return (
    <section className="run-panel" data-testid="run-panel" aria-label="Run result">
      <div className={`run-panel__summary run-panel__summary--${run.status}`}>
        <h3>{STATUS_TEXT[run.status] ?? run.status}</h3>
        {run.result ? <p className="run-panel__result">{run.result}</p> : null}
        <p className="run-panel__meta">
          {steps.length} steps · {totalMs(steps)} ms
        </p>
      </div>
      {run.error ? (
        <p className="run-panel__error" role="alert">
          {run.error.code}: {run.error.message}
        </p>
      ) : null}
      <ol className="run-panel__steps">
        {steps.map((step) => {
          const Icon = NODE_ICONS[step.type];
          return (
            <li
              key={step.seq}
              data-testid="run-step"
              data-node-id={step.nodeId}
              className={`run-panel__step${step.error ? " is-failed" : ""}${
                selectedId === step.nodeId ? " is-selected" : ""
              }`}
            >
              <span className={`run-panel__dot run-panel__dot--${step.type}`}>
                {Icon ? <Icon size={13} /> : null}
              </span>
              <div className="run-panel__content">
                <div className="run-panel__line">
                  <button
                    type="button"
                    className="run-panel__name"
                    onClick={() => onSelectNode?.(step.nodeId)}
                  >
                    {names[step.nodeId] ?? step.nodeId}
                  </button>
                  <span className="run-panel__ms">{step.durationMs} ms</span>
                </div>
                {step.branch ? (
                  <span
                    className={`run-panel__branch run-panel__branch--${step.branch}`}
                  >
                    took {step.branch === "true" ? "yes" : "no"}
                  </span>
                ) : null}
                {step.error ? (
                  <strong className="run-panel__step-error">
                    {step.error.code}: {step.error.message}
                  </strong>
                ) : null}
                <details className="run-panel__details">
                  <summary>Details</summary>
                  <pre className="code-block">
                    {JSON.stringify({ input: step.input, output: step.output }, null, 2)}
                  </pre>
                </details>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
