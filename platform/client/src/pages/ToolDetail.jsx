import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api/index.js";
import { toolMeta } from "../tools/meta.js";
import { ActionForm } from "../components/ActionForm.jsx";
import { ConfirmDialog } from "../components/ConfirmDialog.jsx";
import { ErrorNotice } from "../components/ErrorNotice.jsx";

export default function ToolDetail() {
  const { connector } = useParams();
  const meta = toolMeta(connector);
  const [tool, setTool] = useState(null);
  const [connections, setConnections] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState(null);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [revokedNote, setRevokedNote] = useState("");
  const [connecting, setConnecting] = useState(false);
  const [siteAddress, setSiteAddress] = useState("");
  const [phone, setPhone] = useState("");
  const [phoneError, setPhoneError] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [pairing, setPairing] = useState(null);

  async function load() {
    setStatus("loading");
    setError(null);
    try {
      const [toolsData, connData] = await Promise.all([
        api.tools(),
        api.connections(),
      ]);
      const found = toolsData.tools.find((t) => t.id === connector) || {
        id: connector,
        name: meta.name,
        kind: meta.kind,
        available: true,
        actions: [],
      };
      const mine = connData.connections.filter((c) => c.connector === connector);
      setTool(found);
      setConnections(mine);
      setSelectedId((prev) => {
        if (prev && mine.some((c) => c.id === prev)) return prev;
        return mine[0]?.id || "";
      });
      setStatus("success");
    } catch (err) {
      setStatus("error");
      setError(err);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connector]);

  // What a provider needs from the person before it can sign them in.
  const asksSite = connector === "jira" && tool?.auth === "oauth";
  const asksPhone = tool?.auth === "bridge";
  const asksKey = tool?.auth === "key";

  async function onConnect() {
    setError(null);
    setPhoneError("");
    const extra = {};
    if (asksPhone) {
      if (!phone.trim()) {
        setPhoneError("Enter a phone number");
        return;
      }
      extra.phone = phone.trim();
    }
    if (asksKey) {
      if (!apiKey.trim()) {
        setPhoneError("Paste your API key");
        return;
      }
      extra.apiKey = apiKey.trim();
    }
    const site = siteAddress.trim().replace(/^https?:\/\//i, "");
    if (asksSite && site) extra.siteUrl = `https://${site}`;
    setConnecting(true);
    try {
      const data = await api.connect(connector, extra);
      if (data.pairingCode) {
        setPairing({ id: data.connectionId, code: data.pairingCode });
        setSelectedId(data.connectionId);
        await load();
      } else if (data.connection) {
        setApiKey("");
        await load();
      } else if (data.connectUrl) {
        window.location.href = data.connectUrl;
      }
    } catch (err) {
      setError(err);
    } finally {
      setConnecting(false);
    }
  }

  async function onDisconnect() {
    if (!selectedId) return;
    setError(null);
    try {
      const data = await api.disconnect(selectedId);
      setConfirmDisconnect(false);
      if (data.revoked === false) {
        setRevokedNote("Remove the app in the provider's settings too.");
      } else {
        setRevokedNote("");
      }
      await load();
    } catch (err) {
      setError(err);
    }
  }

  if (status === "loading") {
    return <div className="page-status">Loading…</div>;
  }
  if (status === "error" && !tool) {
    return (
      <div className="page">
        <ErrorNotice error={error} />
      </div>
    );
  }

  const accountLabel =
    connections.find((c) => c.id === selectedId)?.accountLabel || "this account";

  // The code is only useful while that account is still waiting for it.
  const showPairing = connections.some(
    (c) => c.id === pairing?.id && c.status === "needs_attention",
  );
  const hasActions = (tool?.actions || []).some((a) => a.enabled !== false);

  return (
    <div className="page">
      <header className="page__header">
        <nav className="page__crumb" aria-label="Breadcrumb">
          <Link to={`/connected-apps/${encodeURIComponent(connector)}`}>
            <span className="page__crumb-chevron" aria-hidden="true">
              ←
            </span>
            {tool?.name || meta.name}
          </Link>
        </nav>
        <h1>{tool?.name || meta.name}</h1>
        <p className="page__subtitle">{tool?.kind || meta.kind}</p>
      </header>

      <ErrorNotice
        error={error}
        onReconnect={onConnect}
      />
      {revokedNote ? <p className="page__subtitle">{revokedNote}</p> : null}

      <section className="panel">
        <div className="panel__row">
          <h2>Accounts</h2>
          <button
            type="button"
            className="btn btn--primary"
            onClick={onConnect}
            disabled={connecting}
          >
            Connect
          </button>
        </div>
        {asksSite ? (
          <label>
            Jira site address (optional)
            <input
              value={siteAddress}
              onChange={(e) => setSiteAddress(e.target.value)}
              placeholder="yourteam.atlassian.net"
            />
          </label>
        ) : null}
        {asksPhone ? (
          <label>
            Phone number
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="Country code and number"
            />
          </label>
        ) : null}
        {asksKey ? (
          <label>
            API key
            <input
              type="password"
              autoComplete="off"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={`Your ${tool?.name || meta.name} API key`}
            />
            <span className="field-help">
              Checked with {tool?.name || meta.name}, then stored encrypted. Calls are billed to this key.
            </span>
          </label>
        ) : null}
        {phoneError ? (
          <p className="form-error" role="alert">
            {phoneError}
          </p>
        ) : null}
        {showPairing ? (
          <div role="status">
            <p>
              Pairing code: <strong>{pairing.code}</strong>
            </p>
            <p>Enter this code in WhatsApp under Linked devices.</p>
            <button type="button" className="btn btn--ghost" onClick={load}>
              Refresh
            </button>
          </div>
        ) : null}
        {connections.length === 0 ? (
          <div className="empty-state">No accounts connected.</div>
        ) : (
          <>
            <label>
              Account
              <select
                value={selectedId}
                onChange={(e) => setSelectedId(e.target.value)}
              >
                {connections.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.accountLabel || c.id} (
                    {connector === "whatsapp" && c.status === "needs_attention"
                      ? "waiting or needs reconnect"
                      : c.status}
                    )
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="btn btn--danger"
              disabled={!selectedId}
              onClick={() => setConfirmDisconnect(true)}
            >
              Disconnect
            </button>
          </>
        )}
      </section>

      <ConfirmDialog
        open={confirmDisconnect}
        title="Disconnect"
        message={`Disconnect ${accountLabel}?`}
        confirmLabel="Disconnect"
        danger
        onCancel={() => setConfirmDisconnect(false)}
        onConfirm={onDisconnect}
      />

      {hasActions ? (
        <section className="panel">
          <h2>Actions</h2>
          {!selectedId ? (
            <div className="empty-state">Connect an account to run actions.</div>
          ) : (
            <ActionForm
              connectionId={selectedId}
              actions={tool.actions}
              runAction={(id, action, payload, key) =>
                api.runAction(id, action, payload, key)
              }
              onReconnect={onConnect}
            />
          )}
        </section>
      ) : null}
    </div>
  );
}
