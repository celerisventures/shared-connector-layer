import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { api, ApiError } from "../api/index.js";
import { ConfirmDialog } from "../components/ConfirmDialog.jsx";
import { ErrorNotice } from "../components/ErrorNotice.jsx";
import { NodeForm } from "../workflows/NodeForm.jsx";
import { RunDialog } from "../workflows/RunDialog.jsx";
import { RunPanel } from "../workflows/RunPanel.jsx";
import { LatestEmailDialog } from "../workflows/LatestEmailDialog.jsx";
import { latestReceived } from "../workflows/latestEmail.js";
import {
  fromRf,
  highlightRun,
  newNode,
  referenceOptions,
  toRf,
} from "../workflows/graph.js";

const TYPE_LABELS = {
  trigger: "Trigger",
  condition: "Condition",
  action: "Action",
  end: "End",
};
const PALETTE = ["condition", "action", "end"];

function FlowNode({ data, selected }) {
  const type = data.flowType;
  const classes = [
    "flow-node",
    `flow-node--${type}`,
    selected ? "is-selected" : "",
    data.visited ? "is-visited" : "",
    data.failed ? "is-failed" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <div className={classes} data-visited={data.visited ? "true" : undefined}>
      {type !== "trigger" ? <Handle type="target" position={Position.Left} /> : null}
      <div className="flow-node__type">{TYPE_LABELS[type] ?? type}</div>
      <div className="flow-node__name">{data.name}</div>
      {type === "condition" ? (
        <>
          <Handle type="source" position={Position.Right} id="true" style={{ top: "30%" }} />
          <span className="flow-node__branch flow-node__branch--true">yes</span>
          <Handle type="source" position={Position.Right} id="false" style={{ top: "70%" }} />
          <span className="flow-node__branch flow-node__branch--false">no</span>
        </>
      ) : type !== "end" ? (
        <Handle type="source" position={Position.Right} />
      ) : null}
    </div>
  );
}

const RF_NODE_TYPES = { flowNode: FlowNode };

/** React Flow 13 hands over a change-set object; older versions an array. */
function hasChange(changes, types) {
  if (Array.isArray(changes)) return changes.some((c) => types.includes(c.type));
  const seen = changes?.changeTypes ?? {};
  return types.some((t) => seen[t]);
}

function EditorInner() {
  const { id } = useParams();
  const { screenToFlowPosition } = useReactFlow();
  const [state, setState] = useState({ status: "loading" });
  const [name, setName] = useState("");
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [meta, setMeta] = useState({
    nodeTypes: [],
    actions: {},
    connections: [],
    tools: [],
    // The result types and trigger shapes the service describes, for `{{…}}`.
    types: {},
    triggers: [],
  });
  const connectorOfConnection = useCallback(
    (connectionId) =>
      meta.connections.find((c) => c.id === connectionId)?.connector ?? null,
    [meta.connections],
  );

  const [saveState, setSaveState] = useState("idle"); // idle | saving | saved
  const [error, setError] = useState(null);
  const [runDialogOpen, setRunDialogOpen] = useState(false);
  const [pendingTrigger, setPendingTrigger] = useState(null);
  const [runResult, setRunResult] = useState(null);
  const [running, setRunning] = useState(false);
  const [latest, setLatest] = useState(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [flowData, types, conns, catalog] = await Promise.all([
          api.getFlow(id),
          api.nodeTypes(),
          api.connections(),
          api.tools(),
        ]);
        if (cancelled) return;
        const rf = toRf(flowData.flow);
        setName(flowData.flow.name);
        setNodes(rf.nodes);
        setEdges(rf.edges);
        setMeta({
          nodeTypes: types.nodeTypes || [],
          actions: types.actions || {},
          connections: conns.connections || [],
          tools: catalog.tools || [],
          types: types.types || {},
          triggers: types.triggers || [],
        });
        setState({ status: "ready" });
      } catch (err) {
        if (!cancelled) setState({ status: "error", error: err });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, setNodes, setEdges]);

  const touched = useCallback(() => setSaveState("idle"), []);

  const flow = useMemo(() => fromRf({ nodes, edges }, {}), [nodes, edges]);
  const selected = flow.nodes.find((n) => n.id === selectedId) ?? null;

  function patchSelected(patch) {
    touched();
    setNodes((ns) =>
      ns.map((n) =>
        n.id === selectedId ? { ...n, data: { ...n.data, ...patch } } : n,
      ),
    );
  }

  const onConnect = useCallback(
    (params) => {
      touched();
      setEdges((es) => [
        ...es.filter(
          (e) =>
            !(e.source === params.source && (e.sourceHandle ?? null) === (params.sourceHandle ?? null)),
        ),
        {
          id: `${params.source}-${params.sourceHandle ?? "out"}-${params.target}`,
          source: params.source,
          target: params.target,
          sourceHandle: params.sourceHandle ?? null,
        },
      ]);
    },
    [setEdges, touched],
  );

  function addNode(type, position) {
    touched();
    const existing = nodes.map((n) => n.id);
    const spot = position ?? { x: 120 + (existing.length % 6) * 40, y: 340 + (existing.length % 6) * 30 };
    const created = newNode(type, existing, spot);
    const rf = toRf({ nodes: [created], edges: [] }).nodes[0];
    setNodes((ns) => [...ns, rf]);
    setSelectedId(created.id);
  }

  function deleteSelected() {
    if (!selected || selected.type === "trigger") return;
    touched();
    setNodes((ns) => ns.filter((n) => n.id !== selected.id));
    setEdges((es) => es.filter((e) => e.source !== selected.id && e.target !== selected.id));
    setSelectedId(null);
  }

  async function onSave() {
    setSaveState("saving");
    setError(null);
    try {
      await api.updateFlow(id, { name, nodes: flow.nodes, edges: flow.edges });
      setSaveState("saved");
      return true;
    } catch (err) {
      setError(err);
      setSaveState("idle");
      return false;
    }
  }

  // The accounts the email boxes use that are real, not practice ones.
  function emailAccounts() {
    const ids = new Set(
      flow.nodes
        .filter((n) => n.type === "action" && n.config.skill?.startsWith("email."))
        .map((n) => n.config.connectionId),
    );
    const used = meta.connections.filter((c) => ids.has(c.id));
    const real = used.some((c) => {
      const auth = meta.tools.find((t) => t.id === c.connector)?.auth;
      return auth && auth !== "fake";
    });
    return { used, real };
  }

  const sends = flow.nodes.some((n) => {
    if (n.type !== "action") return false;
    const connector = meta.connections.find((c) => c.id === n.config.connectionId)?.connector;
    return Boolean(meta.actions[connector]?.[n.config.skill]?.writes);
  });

  async function showLatestEmail(accounts) {
    if (accounts.length > 1) {
      setError(new Error("Choose the same email account in every reply box."));
      return;
    }
    setRunning(true);
    setError(null);
    try {
      const [account] = accounts;
      const data = await api.runAction(account.id, "email.list", { limit: 10 });
      const email = latestReceived(data.result?.items, account.accountLabel);
      if (email) setLatest(email);
      else setError(new Error("No received email was found in this account."));
    } catch (err) {
      setError(err);
    } finally {
      setRunning(false);
    }
  }

  // Run what is on screen: save first. A real account runs on its latest
  // email; a practice one asks for a sample.
  async function onRunClick() {
    if (!(await onSave())) return;
    const { used, real } = emailAccounts();
    if (real) await showLatestEmail(used);
    else setRunDialogOpen(true);
  }

  async function doRun(triggerData, confirmRealSend = false) {
    if (running) return; // a second click must never start a second send
    setRunDialogOpen(false);
    setLatest(null);
    setPendingTrigger(null);
    setError(null);
    setRunning(true);
    try {
      const data = await api.runFlow(id, { triggerData, confirmRealSend });
      setRunResult(data);
    } catch (err) {
      if (err instanceof ApiError && err.code === "CONFIRMATION_REQUIRED") {
        setPendingTrigger(triggerData);
      } else {
        setError(err);
      }
    } finally {
      setRunning(false);
    }
  }

  const { visitedIds, failedId } = useMemo(
    () => highlightRun(runResult?.steps),
    [runResult],
  );
  const displayNodes = useMemo(
    () =>
      nodes.map((n) => ({
        ...n,
        data: {
          ...n.data,
          visited: visitedIds.has(n.id),
          failed: failedId === n.id,
        },
      })),
    [nodes, visitedIds, failedId],
  );
  const names = useMemo(
    () => Object.fromEntries(flow.nodes.map((n) => [n.id, n.name])),
    [flow],
  );

  function onDrop(event) {
    event.preventDefault();
    const type = event.dataTransfer.getData("application/x-workflow-node");
    if (!PALETTE.includes(type)) return;
    addNode(type, screenToFlowPosition({ x: event.clientX, y: event.clientY }));
  }

  if (state.status === "loading") {
    return <div className="page-status">Loading workflow…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="page">
        <ErrorNotice error={state.error} />
        <Link to="/workflows">Back to workflows</Link>
      </div>
    );
  }

  return (
    <div className="workflow-editor">
      <header className="workflow-editor__bar">
        <Link to="/workflows" className="btn btn--ghost">
          ← Workflows
        </Link>
        <input
          className="workflow-editor__name"
          aria-label="Workflow name"
          value={name}
          maxLength={100}
          onChange={(e) => {
            touched();
            setName(e.target.value);
          }}
        />
        <button
          type="button"
          className="btn btn--primary"
          disabled={saveState === "saving"}
          onClick={onSave}
        >
          Save
        </button>
        <button
          type="button"
          className="btn"
          disabled={saveState === "saving" || running}
          onClick={onRunClick}
        >
          {running ? "Running…" : "Run"}
        </button>
        {saveState === "saved" ? (
          <span className="workflow-editor__saved" role="status">
            Saved
          </span>
        ) : null}
      </header>
      <ErrorNotice error={error} />
      <div className="workflow-editor__body">
        <aside className="workflow-editor__palette" aria-label="Add a node">
          {PALETTE.map((type) => (
            <button
              key={type}
              type="button"
              className="btn"
              draggable
              onDragStart={(e) =>
                e.dataTransfer.setData("application/x-workflow-node", type)
              }
              onClick={() => addNode(type)}
            >
              Add {TYPE_LABELS[type].toLowerCase()}
            </button>
          ))}
          <p className="workflow-editor__hint">
            Click to add, or drag onto the canvas. Drag from a dot to connect.
          </p>
        </aside>
        <div
          className="workflow-editor__canvas"
          onDragOver={(e) => e.preventDefault()}
          onDrop={onDrop}
        >
          <ReactFlow
            nodes={displayNodes}
            edges={edges}
            nodeTypes={RF_NODE_TYPES}
            onNodesChange={(changes) => {
              if (hasChange(changes, ["remove", "position"])) touched();
              onNodesChange(changes);
            }}
            onEdgesChange={(changes) => {
              if (hasChange(changes, ["remove"])) touched();
              onEdgesChange(changes);
            }}
            onConnect={onConnect}
            onNodeClick={(_e, node) => setSelectedId(node.id)}
            onPaneClick={() => setSelectedId(null)}
            forceColorMode="light"
            fitView
            fitViewOptions={{ padding: 0.12, maxZoom: 1 }}
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
        <aside className="workflow-editor__panel" aria-label="Node settings">
          {selected ? (
            <>
              <NodeForm
                node={selected}
                nodeTypes={meta.nodeTypes}
                actions={meta.actions}
                connections={meta.connections}
                references={referenceOptions(flow, selected.id, meta, connectorOfConnection)}
                onRename={(value) => patchSelected({ name: value })}
                onChange={(config) => patchSelected({ config })}
              />
              {selected.type !== "trigger" ? (
                <button type="button" className="btn btn--danger" onClick={deleteSelected}>
                  Delete node
                </button>
              ) : null}
            </>
          ) : (
            <p className="workflow-editor__hint">Select a node to edit it.</p>
          )}
        </aside>
      </div>
      {runResult ? (
        <RunPanel
          run={runResult.run}
          steps={runResult.steps}
          names={names}
          onSelectNode={setSelectedId}
        />
      ) : null}
      <RunDialog
        open={runDialogOpen}
        onRun={(triggerData) => doRun(triggerData)}
        onClose={() => setRunDialogOpen(false)}
      />
      <LatestEmailDialog
        email={latest}
        sends={sends}
        onRun={(triggerData) => doRun(triggerData, sends)}
        onClose={() => setLatest(null)}
      />
      <ConfirmDialog
        open={pendingTrigger !== null}
        title="Send for real?"
        message="This will send a real email through your connected account."
        confirmLabel="Send for real"
        danger
        onConfirm={() => doRun(pendingTrigger, true)}
        onCancel={() => setPendingTrigger(null)}
      />
    </div>
  );
}

export default function WorkflowEditor() {
  return (
    <ReactFlowProvider>
      <EditorInner />
    </ReactFlowProvider>
  );
}
