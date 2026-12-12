function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function SafeText({ value }) {
  return <span className="result-view__text">{String(value)}</span>;
}

function SafeLink({ href, children }) {
  if (typeof href === "string" && href.startsWith("https://")) {
    return (
      <a href={href} target="_blank" rel="noreferrer noopener">
        {children || href}
      </a>
    );
  }
  return <SafeText value={href} />;
}

function renderNode(key, value) {
  if (value === null || value === undefined) {
    return (
      <div key={key} className="result-view__row">
        <span className="result-view__key">{key}</span>
        <SafeText value="" />
      </div>
    );
  }

  if (key === "web_url" || key === "contentBase64") {
    if (key === "contentBase64") {
      return (
        <div key={key} className="result-view__row">
          <span className="result-view__key">{key}</span>
          <SafeText value="[file content omitted]" />
        </div>
      );
    }
    return (
      <div key={key} className="result-view__row">
        <span className="result-view__key">{key}</span>
        <SafeLink href={value} />
      </div>
    );
  }

  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return (
      <div key={key} className="result-view__row">
        <span className="result-view__key">{key}</span>
        <SafeText value={value} />
      </div>
    );
  }

  if (Array.isArray(value)) {
    return (
      <div key={key} className="result-view__block">
        <div className="result-view__key">{key}</div>
        <ul className="result-view__list">
          {value.map((item, i) => (
            <li key={`${key}-${i}`}>
              {isPlainObject(item) ? (
                <ResultView result={item} />
              ) : (
                <SafeText value={item} />
              )}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  if (isPlainObject(value)) {
    return (
      <div key={key} className="result-view__block">
        <div className="result-view__key">{key}</div>
        <ResultView result={value} />
      </div>
    );
  }

  return (
    <div key={key} className="result-view__row">
      <span className="result-view__key">{key}</span>
      <SafeText value={value} />
    </div>
  );
}

export function ResultView({ result }) {
  if (result === null || result === undefined) return null;

  if (!isPlainObject(result) && !Array.isArray(result)) {
    return (
      <div className="result-view" data-testid="result-view">
        <SafeText value={result} />
      </div>
    );
  }

  if (Array.isArray(result)) {
    return (
      <div className="result-view" data-testid="result-view">
        <ul className="result-view__list">
          {result.map((item, i) => (
            <li key={i}>
              {isPlainObject(item) ? <ResultView result={item} /> : <SafeText value={item} />}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className="result-view" data-testid="result-view">
      {Object.entries(result).map(([key, value]) => renderNode(key, value))}
    </div>
  );
}
