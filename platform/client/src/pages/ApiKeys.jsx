import { useEffect, useState } from "react";
import { api, ApiError } from "../api/index.js";

export default function ApiKeys() {
  const [keys, setKeys] = useState([]);
  const [products, setProducts] = useState([]);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [productId, setProductId] = useState("memry");
  const [created, setCreated] = useState(null);
  const [busy, setBusy] = useState(false);

  async function loadKeys() {
    const keysData = await api.listApiKeys();
    setKeys(keysData.keys || []);
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setError("");
      try {
        const [keysData, productsData] = await Promise.all([
          api.listApiKeys(),
          api.adminProducts(),
        ]);
        if (cancelled) return;
        setKeys(keysData.keys || []);
        const list = productsData.products || [];
        setProducts(list);
        if (list.length) setProductId(list[0].id);
        setStatus("success");
      } catch (err) {
        if (cancelled) return;
        setStatus("error");
        setError(
          err instanceof ApiError ? err.message : "Failed to load API keys",
        );
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  async function onCreate(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setCreated(null);
    try {
      const data = await api.createApiKey(name.trim(), productId);
      setCreated(data);
      setName("");
      await loadKeys();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to create API key",
      );
    } finally {
      setBusy(false);
    }
  }

  async function onDelete(id) {
    setBusy(true);
    setError("");
    try {
      await api.deleteApiKey(id);
      await loadKeys();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to delete API key",
      );
    } finally {
      setBusy(false);
    }
  }

  if (status === "loading") {
    return <div className="page-status">Loading API keys…</div>;
  }

  return (
    <div className="page">
      <header className="page__header">
        <h1>API Keys</h1>
        <p className="page__subtitle">
          Generate a product secret and hash for Connector Service{" "}
          <code>PRODUCTS</code>
        </p>
      </header>
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {created ? (
        <div className="notice notice--warn" data-testid="created-secret">
          <p>
            Copy now — the secret is shown once. Add this to the service{" "}
            <code>PRODUCTS</code> list and restart:
          </p>
          <pre className="code-block">{created.productsEntry}</pre>
          <p>
            Secret: <code>{created.secret}</code>
          </p>
        </div>
      ) : null}
      <form className="inline-form" onSubmit={onCreate}>
        <label className="inline-form__grow">
          Name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            maxLength={120}
            placeholder="e.g. Connector Service"
          />
        </label>
        <label>
          Product
          <select
            value={productId}
            onChange={(e) => setProductId(e.target.value)}
          >
            {products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.id}
              </option>
            ))}
            {products.length === 0 ? (
              <option value="memry">memry</option>
            ) : null}
          </select>
        </label>
        <button type="submit" className="btn btn--primary" disabled={busy}>
          Create key
        </button>
      </form>
      <ul className="status-list" data-testid="api-keys-list">
        {keys.length === 0 ? (
          <li className="empty-state">No API keys yet.</li>
        ) : (
          keys.map((key) => (
            <li key={key.id} className="status-list__item">
              <div>
                <strong>{key.name}</strong>
                <div className="status-list__meta">
                  {key.productId} · {key.keyPrefix}… · {key.createdAt}
                </div>
              </div>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => onDelete(key.id)}
              >
                Delete
              </button>
            </li>
          ))
        )}
      </ul>
    </div>
  );
}
