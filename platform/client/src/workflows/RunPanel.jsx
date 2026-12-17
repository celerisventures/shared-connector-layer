/** One run: its steps in order, each expandable to input and output. */
export function RunPanel({ run, steps, names = {}, onSelectNode }) {
  return (
    <section className="run-panel" data-testid="run-panel" aria-label="Run result">
      <h3>
        Run {run.status === "done" ? "finished" : run.status}
        {run.result ? `: ${run.result}` : ""}
      </h3>
      {run.error ? (
        <p className="form-error" role="alert">
          {run.error.code}: {run.error.message}
        </p>
      ) : null}
      <ol>
        {steps.map((step) => (
          <li
            key={step.seq}
            data-testid="run-step"
            data-node-id={step.nodeId}
            className={`run-panel__step${step.error ? " is-failed" : ""}`}
          >
            <button
              type="button"
              className="btn btn--link"
              onClick={() => onSelectNode?.(step.nodeId)}
            >
              {names[step.nodeId] ?? step.nodeId}
            </button>{" "}
            <span>
              ({step.type}
              {step.branch ? `, took ${step.branch === "true" ? "yes" : "no"}` : ""}, {step.durationMs} ms)
            </span>
            {step.error ? (
              <strong>
                {" "}
                {step.error.code}: {step.error.message}
              </strong>
            ) : null}
            <details>
              <summary>Details</summary>
              <pre className="code-block">
                {JSON.stringify({ input: step.input, output: step.output }, null, 2)}
              </pre>
            </details>
          </li>
        ))}
      </ol>
    </section>
  );
}
