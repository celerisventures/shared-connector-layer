import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  MiniMap,
  Panel,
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
import { FlowNode } from "../workflows/FlowNode.jsx";
import {
  agentPresets,
  blockNotice,
  blockOf,
  lookOf,
  paletteBlocks,
  pickerModels,
  pickerProviders,
  providerOf,
} from "../workflows/blocks.js";
import { NodeDialog } from "../workflows/NodeDialog.jsx";
import { NodeForm } from "../workflows/NodeForm.jsx";
import { StepPicker } from "../workflows/StepPicker.jsx";
import { RunDialog } from "../workflows/RunDialog.jsx";
import { RunPanel } from "../workflows/RunPanel.jsx";
import { LatestEmailDialog } from "../workflows/LatestEmailDialog.jsx";
import { latestReceived } from "../workflows/latestEmail.js";
import {
  BackIcon,
  CheckIcon,
  CloseIcon,
  PlayIcon,
  WarnIcon,
} from "../workflows/icons.jsx";
import {
  autoLayout,
  flowProblems,
  fromRf,
  highlightRun,
  looksCramped,
  newActionNode,
  newAgentNode,
  newNode,
  newTriggerNode,
  nodeSummary,
  inputSources,
  toRf,
  visitedEdges,
} from "../workflows/graph.js";

const RF_NODE_TYPES = { flowNode: FlowNode };
/** Where a step added from a "+" lands, relative to the step before it. */
const NEXT_OFFSET = {
  out: { x: 300, y: 0 },
  true: { x: 300, y: -70 },
  false: { x: 300, y: 90 },
};

/** React Flow 13 hands over a change-set object; older versions an array. */
function hasChange(changes, types) {
  if (Array.isArray(changes))
    return changes.some((c) => types.includes(c.type));
  const seen = changes?.changeTypes ?? {};
  return types.some((t) => seen[t]);
}

/** A ConfirmDialog (or any dialog) shown over the editor. */
function Overlay({ open, children }) {
  if (!open) return null;
  return <div className="modal-backdrop">{children}</div>;
}

function SaveStatus({ state, dirty }) {
  if (state === "saving") return <span className="wf-status">Saving…</span>;
  if (dirty) return <span className="wf-status wf-status--dirty">Edited</span>;
  if (state === "saved") {
    return (
      <span className="wf-status wf-status--saved" role="status">
        <CheckIcon size={14} /> Saved
      </span>
    );
  }
  return <span className="wf-status">No changes</span>;
}

/** The exits of a step that lead nowhere yet: where a "+" goes. */
function openExits(node, edges) {
  const type = node.data.flowType;
  if (type === "end") return [];
  const used = new Set(
    edges
      .filter((e) => e.source === node.id)
      .map((e) => e.sourceHandle ?? null),
  );
  if (type === "condition")
    return ["true", "false"].filter((b) => !used.has(b));
  return used.has(null) ? [] : [null];
}

function EditorInner() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { screenToFlowPosition, fitView } = useReactFlow();
  const [state, setState] = useState({ status: "loading" });
  const [name, setName] = useState("");
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  // The step whose dialog is open, and the step highlighted on the canvas.
  const [dialogId, setDialogId] = useState(null);
  const [highlightId, setHighlightId] = useState(null);
  // "Add a step": open, and where the new step connects from (if a "+").
  const [picker, setPicker] = useState(null); // null | { from?: { id, branch } }
  const [checklistOpen, setChecklistOpen] = useState(false);
  const [runOpen, setRunOpen] = useState(false);
  const [meta, setMeta] = useState({
    nodeTypes: [],
    actions: {},
    connections: [],
    tools: [],
    types: {},
    triggers: [],
    blocks: [],
    providers: [],
  });
  const connectorOfConnection = useCallback(
    (connectionId) =>
      meta.connections.find((c) => c.id === connectionId)?.connector ?? null,
    [meta.connections],
  );

  const [saveState, setSaveState] = useState("idle"); // idle | saving | saved
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState(null);
  const [runDialogOpen, setRunDialogOpen] = useState(false);
  const [pendingTrigger, setPendingTrigger] = useState(null);
  const [runResult, setRunResult] = useState(null);
  const [running, setRunning] = useState(false);
  const [latest, setLatest] = useState(null);
  const [leaving, setLeaving] = useState(false);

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
        // Older flows were laid out for smaller boxes: spread them out on
        // open. Nothing is marked as edited; the next save keeps the new spots.
        if (looksCramped(rf.nodes)) {
          const spots = autoLayout(flowData.flow);
          rf.nodes = rf.nodes.map((n) => ({
            ...n,
            position: spots[n.id] ?? n.position,
          }));
        }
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
          blocks: types.blocks || [],
          providers: types.providers || [],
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

  const touched = useCallback(() => {
    setSaveState("idle");
    setDirty(true);
  }, []);

  // Closing the tab with edits in hand asks first.
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const flow = useMemo(() => fromRf({ nodes, edges }, {}), [nodes, edges]);
  const dialogNode = flow.nodes.find((n) => n.id === dialogId) ?? null;

  function patchNode(nodeId, patch) {
    touched();
    setNodes((ns) =>
      ns.map((n) =>
        n.id === nodeId ? { ...n, data: { ...n.data, ...patch } } : n,
      ),
    );
  }

  const onConnect = useCallback(
    (params) => {
      touched();
      setEdges((es) => [
        ...es.filter(
          (e) =>
            !(
              e.source === params.source &&
              (e.sourceHandle ?? null) === (params.sourceHandle ?? null)
            ),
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

  function openStep(nodeId) {
    setDialogId(nodeId);
    setHighlightId(nodeId);
    setChecklistOpen(false);
  }

  // A new step from the picker: next to the "+" it came from (and connected
  // to it), else in the middle of what is on screen.
  function spotFor(from) {
    if (from) {
      const source = nodes.find((n) => n.id === from.id);
      if (source) {
        const off = NEXT_OFFSET[from.branch ?? "out"];
        return { x: source.position.x + off.x, y: source.position.y + off.y };
      }
    }
    const canvas = document
      .querySelector(".wf-canvas")
      ?.getBoundingClientRect();
    if (!canvas || !canvas.width) {
      const rightmost = nodes.reduce(
        (max, n) => Math.max(max, n.position.x),
        0,
      );
      return { x: rightmost + 300, y: 80 };
    }
    const centre = screenToFlowPosition({
      x: canvas.left + canvas.width / 2,
      y: canvas.top + canvas.height / 2,
    });
    const nudge = (nodes.length % 5) * 24;
    return {
      x: Math.round(centre.x - 112 + nudge),
      y: Math.round(centre.y - 40 + nudge),
    };
  }

  function placeNode(created) {
    touched();
    const from = picker?.from;
    const rf = toRf({ nodes: [created], edges: [] }).nodes[0];
    setNodes((ns) => [...ns, rf]);
    if (from) {
      setEdges((es) => [
        ...es,
        {
          id: `${from.id}-${from.branch ?? "out"}-${created.id}`,
          source: from.id,
          target: created.id,
          sourceHandle: from.branch ?? null,
        },
      ]);
    }
    setPicker(null);
    setHighlightId(created.id);
  }

  const existingIds = () => nodes.map((n) => n.id);

  function addBlock(block) {
    placeNode(
      newNode(block.executor, existingIds(), spotFor(picker?.from), block),
    );
  }

  function addApp(provider, operation = null) {
    placeNode(
      newActionNode(
        provider,
        operation,
        existingIds(),
        spotFor(picker?.from),
        meta.connections,
      ),
    );
  }

  const modelConnectors = () => pickerModels(meta.providers).map((p) => p.id);

  // An AI agent step: from a model provider, or from an admin's preset.
  function addAgent(provider, block = null) {
    const base = block ?? meta.blocks.find((b) => b.key === "agent") ?? null;
    const trigger = flow.nodes.find((n) => n.type === "trigger");
    placeNode(
      newAgentNode(
        provider,
        base,
        existingIds(),
        spotFor(picker?.from),
        meta.connections,
        modelConnectors(),
        {
          emailTrigger: !trigger || trigger.config?.source !== "manual",
        },
      ),
    );
  }

  // Each account's models, asked for once per editor visit.
  const modelCache = useRef(new Map());
  const loadModels = useCallback(async (connectionId) => {
    if (!modelCache.current.has(connectionId)) {
      const pending = api.runAction(connectionId, "model.list", {}).then(
        (data) => (Array.isArray(data.result) ? data.result : []),
        (err) => {
          modelCache.current.delete(connectionId);
          throw err;
        },
      );
      modelCache.current.set(connectionId, pending);
    }
    return modelCache.current.get(connectionId);
  }, []);

  // A key pasted in the AI step's dialog: connect it, then use it there.
  async function connectKey(providerId, apiKey) {
    const data = await api.connect(providerId, { apiKey });
    const conns = await api.connections();
    setMeta((m) => ({ ...m, connections: conns.connections || [] }));
    const created = data.connection?.id;
    if (created && dialogNode && !dialogNode.config?.connectionId) {
      patchNode(dialogNode.id, {
        config: { ...dialogNode.config, connectionId: created },
      });
    }
  }

  function addTrigger(item) {
    const provider = item.provider ? { id: item.provider } : null;
    placeNode(newTriggerNode(item.source, provider, spotFor(null)));
  }

  function deleteNode(nodeId) {
    const node = flow.nodes.find((n) => n.id === nodeId);
    if (!node) return;
    touched();
    setNodes((ns) => ns.filter((n) => n.id !== nodeId));
    setEdges((es) =>
      es.filter((e) => e.source !== nodeId && e.target !== nodeId),
    );
    setDialogId(null);
    setHighlightId(null);
  }

  function tidyUp() {
    const spots = autoLayout(flow);
    touched();
    setNodes((ns) =>
      ns.map((n) => ({ ...n, position: spots[n.id] ?? n.position })),
    );
    requestAnimationFrame(() =>
      fitView({ padding: 0.2, maxZoom: 1, duration: 300 }),
    );
  }

  async function onSave() {
    setSaveState("saving");
    setError(null);
    try {
      await api.updateFlow(id, { name, nodes: flow.nodes, edges: flow.edges });
      setSaveState("saved");
      setDirty(false);
      return true;
    } catch (err) {
      setError(err);
      setSaveState("idle");
      return false;
    }
  }

  // ⌘S / Ctrl+S saves instead of opening the browser's save dialog.
  useEffect(() => {
    function onKey(event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        if (saveState !== "saving" && state.status === "ready") onSave();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // The accounts the email steps use that are real, not practice ones.
  function emailAccounts() {
    const ids = new Set(
      flow.nodes
        .filter(
          (n) => n.type === "action" && n.config.skill?.startsWith("email."),
        )
        .map((n) => n.config.connectionId),
    );
    const used = meta.connections.filter((c) => ids.has(c.id));
    const real = used.some((c) => {
      const auth = meta.tools.find((t) => t.id === c.connector)?.auth;
      return auth && auth !== "fake";
    });
    return { used, real };
  }

  // Does this flow change anything? An action, or a tool an AI agent may use.
  const sends = flow.nodes.some((n) => {
    const uses =
      n.type === "action"
        ? [n.config]
        : n.type === "agent"
          ? (n.config.tools ?? [])
          : [];
    return uses.some((u) => {
      const connector = meta.connections.find(
        (c) => c.id === u.connectionId,
      )?.connector;
      return Boolean(meta.actions[connector]?.[u.skill]?.writes);
    });
  });

  async function showLatestEmail(accounts) {
    if (accounts.length > 1) {
      setError(new Error("Choose the same email account in every reply step."));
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
    const trigger = flow.nodes.find((n) => n.type === "trigger");
    if (!trigger) {
      setError(
        new Error("Add a trigger first: it decides what starts the workflow."),
      );
      return;
    }
    if (!(await onSave())) return;
    // A manual trigger has no email to ask for: just run.
    if (trigger.config?.source === "manual") {
      await doRun({});
      return;
    }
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
      setRunOpen(true);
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
  const walked = useMemo(() => visitedEdges(runResult?.steps), [runResult]);
  const problems = useMemo(
    () =>
      flowProblems(flow, {
        connections: meta.connections,
        actions: meta.actions,
      }),
    [flow, meta.connections, meta.actions],
  );
  const problemByNode = useMemo(() => {
    const out = new Map();
    for (const p of problems)
      if (!out.has(p.nodeId)) out.set(p.nodeId, p.message);
    return out;
  }, [problems]);

  const lookContext = useMemo(
    () => ({ providers: meta.providers, connections: meta.connections }),
    [meta.providers, meta.connections],
  );

  const displayNodes = useMemo(
    () =>
      nodes.map((n) => ({
        ...n,
        selected: n.id === highlightId,
        data: {
          ...n.data,
          look: lookOf(n, meta.blocks, lookContext),
          summary: nodeSummary(
            { type: n.data.flowType, config: n.data.config },
            meta.connections,
          ),
          problem: problemByNode.get(n.id) ?? null,
          visited: visitedIds.has(n.id),
          failed: failedId === n.id,
          openExits: openExits(n, edges),
          onAddAfter: (branch) => setPicker({ from: { id: n.id, branch } }),
        },
      })),
    [
      nodes,
      edges,
      highlightId,
      visitedIds,
      failedId,
      meta.connections,
      problemByNode,
      meta.blocks,
      lookContext,
    ],
  );

  const displayEdges = useMemo(
    () =>
      edges.map((e) => {
        const onPath = walked.has(`${e.source}->${e.target}`);
        const branch = e.sourceHandle;
        const color = onPath
          ? "#10b981"
          : branch === "false"
            ? "#f59e0b"
            : branch === "true"
              ? "#8b5cf6"
              : "#94a3b8";
        return {
          ...e,
          type: "smoothstep",
          animated: onPath,
          label:
            branch === "true" ? "Yes" : branch === "false" ? "No" : undefined,
          labelBgPadding: [6, 3],
          labelBgBorderRadius: 6,
          labelStyle: { fontSize: 11, fontWeight: 600, fill: color },
          labelBgStyle: { fill: "#ffffff" },
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color,
            width: 16,
            height: 16,
          },
          style: { stroke: color, strokeWidth: onPath ? 2.5 : 1.75 },
        };
      }),
    [edges, walked],
  );

  const names = useMemo(
    () => Object.fromEntries(flow.nodes.map((n) => [n.id, n.name])),
    [flow],
  );
  const logicBlocks = useMemo(() => paletteBlocks(meta.blocks), [meta.blocks]);
  // The triggers on offer: an email trigger once per app it can come from,
  // plus the manual one.
  const triggerItems = useMemo(
    () =>
      meta.triggers.flatMap((t) =>
        (t.connectors ?? []).length
          ? t.connectors.map((id) => {
              const provider = meta.providers.find((p) => p.id === id);
              return {
                key: `${t.source}-${id}`,
                source: t.source,
                provider: id,
                label: t.label,
                appLabel: provider?.label ?? id,
                description: `Starts when a new email arrives in ${provider?.label ?? id}`,
              };
            })
          : [
              {
                key: t.source,
                source: t.source,
                provider: null,
                label: t.label,
                appLabel: null,
                description: "Starts when you click Run",
              },
            ],
      ),
    [meta.triggers, meta.providers],
  );
  const apps = useMemo(() => pickerProviders(meta.providers), [meta.providers]);
  const models = useMemo(() => pickerModels(meta.providers), [meta.providers]);
  const presets = useMemo(() => agentPresets(meta.blocks), [meta.blocks]);

  function onBack(event) {
    if (!dirty) return;
    event.preventDefault();
    setLeaving(true);
  }

  if (state.status === "loading") {
    return <div className="wf-loading">Loading workflow…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="wf-loading">
        <ErrorNotice error={state.error} />
        <Link to="/workflows" className="btn">
          Back to workflows
        </Link>
      </div>
    );
  }

  const hasTrigger = flow.nodes.some((n) => n.type === "trigger");
  const empty = flow.nodes.length === 0;
  const onlyTrigger =
    flow.nodes.length === 1 && hasTrigger && flow.edges.length === 0;
  const dialogLook = dialogNode
    ? lookOf(dialogNode, meta.blocks, lookContext)
    : null;
  const dialogProvider =
    dialogNode?.type === "action"
      ? providerOf(dialogNode, meta.providers, meta.connections)
      : null;

  return (
    <div className="wf-editor">
      <header className="wf-topbar">
        <div className="wf-topbar__left">
          <Link
            to="/workflows"
            className="wf-icon-btn"
            aria-label="Back to workflows"
            title="Back to workflows"
            onClick={onBack}
          >
            <BackIcon />
          </Link>
          <div className="wf-topbar__title">
            <span className="wf-topbar__crumb">Workflows</span>
            <input
              className="wf-topbar__name"
              aria-label="Workflow name"
              size={Math.min(48, Math.max(12, name.length + 1))}
              value={name}
              maxLength={100}
              onChange={(e) => {
                touched();
                setName(e.target.value);
              }}
            />
          </div>
          <SaveStatus state={saveState} dirty={dirty} />
        </div>
        <div className="wf-topbar__right">
          <div className="wf-checklist">
            {problems.length ? (
              <button
                type="button"
                className="wf-pill wf-pill--warn"
                aria-expanded={checklistOpen}
                onClick={() => setChecklistOpen((o) => !o)}
              >
                <WarnIcon size={14} /> {problems.length} to fix
              </button>
            ) : (
              <span className="wf-pill wf-pill--ok">
                <CheckIcon size={14} /> Ready
              </span>
            )}
            {checklistOpen && problems.length ? (
              <div
                className="wf-checklist__pop"
                role="dialog"
                aria-label="Checklist"
              >
                <ul className="wf-issues">
                  {problems.map((p, i) => (
                    <li key={`${p.nodeId}-${i}`}>
                      <button
                        type="button"
                        className="wf-issue"
                        onClick={() => {
                          if (p.nodeId) openStep(p.nodeId);
                          else {
                            setChecklistOpen(false);
                            setPicker({});
                          }
                        }}
                      >
                        <WarnIcon size={14} />
                        <span>
                          <strong>
                            {p.nodeId
                              ? (names[p.nodeId] ?? p.nodeId)
                              : "Workflow"}
                          </strong>
                          <span>{p.message}</span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
          {runResult ? (
            <button
              type="button"
              className="btn wf-btn"
              onClick={() => setRunOpen((o) => !o)}
            >
              <span
                className={`wf-tab__dot wf-tab__dot--${runResult.run.status}`}
              />
              Last run
            </button>
          ) : null}
          <button
            type="button"
            className="btn wf-btn"
            disabled={saveState === "saving" || running}
            onClick={onRunClick}
          >
            <PlayIcon size={14} />
            {running ? "Running…" : "Run"}
          </button>
          <button
            type="button"
            className="btn btn--primary wf-btn"
            disabled={saveState === "saving"}
            title="Save (⌘S)"
            onClick={onSave}
          >
            Save
          </button>
        </div>
      </header>

      {error ? (
        <div className="wf-error">
          <ErrorNotice error={error} />
          <button
            type="button"
            className="wf-icon-btn"
            aria-label="Dismiss"
            onClick={() => setError(null)}
          >
            <CloseIcon size={16} />
          </button>
        </div>
      ) : null}

      <div className="wf-body">
        <div className="wf-canvas">
          {empty ? (
            <div className="wf-empty-canvas">
              <button
                type="button"
                className="wf-first-step"
                aria-label="Add first step"
                onClick={() => setPicker({})}
              >
                <span className="wf-first-step__plus" aria-hidden="true">
                  +
                </span>
                <span className="wf-first-step__label">Add first step</span>
              </button>
              <p>
                Choose what starts this workflow: a new email, or a manual run.
              </p>
            </div>
          ) : null}
          <ReactFlow
            nodes={displayNodes}
            edges={displayEdges}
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
            onNodeClick={(_e, node) => openStep(node.id)}
            onPaneClick={() => {
              setHighlightId(null);
              setChecklistOpen(false);
            }}
            forceColorMode="light"
            fitView
            fitViewOptions={{ padding: 0.3, maxZoom: 1 }}
            minZoom={0.25}
            proOptions={{ hideAttribution: true }}
          >
            <Panel position="top-right" className="wf-canvas-tools">
              <button
                type="button"
                className="btn wf-canvas-btn"
                onClick={tidyUp}
              >
                Tidy up
              </button>
              <button
                type="button"
                className="btn btn--primary wf-canvas-btn wf-add-btn"
                aria-label="Add a step"
                title="Add a step"
                onClick={() => setPicker({})}
              >
                +
              </button>
            </Panel>
            {onlyTrigger ? (
              <Panel position="top-center" className="wf-hint">
                Click <strong>+</strong> next to the trigger to add your first
                step.
              </Panel>
            ) : null}
            <Background
              variant={BackgroundVariant.Dots}
              gap={18}
              size={1.2}
              color="#cbd5e1"
            />
            <Controls showInteractive={false} position="bottom-left" />
            <MiniMap
              position="bottom-right"
              pannable
              zoomable
              nodeBorderRadius={6}
              nodeColor={(n) => n.data?.look?.color?.main ?? "#cbd5e1"}
              maskColor="rgba(241, 245, 249, 0.7)"
            />
          </ReactFlow>
        </div>

        {runOpen && runResult ? (
          <aside className="wf-drawer" aria-label="Run result">
            <header className="wf-drawer__head">
              <h2>Last run</h2>
              <button
                type="button"
                className="wf-icon-btn"
                aria-label="Close run result"
                onClick={() => setRunOpen(false)}
              >
                <CloseIcon size={16} />
              </button>
            </header>
            <div className="wf-drawer__body">
              <RunPanel
                run={runResult.run}
                steps={runResult.steps}
                names={names}
                selectedId={highlightId}
                onSelectNode={setHighlightId}
              />
            </div>
          </aside>
        ) : null}
      </div>

      <StepPicker
        open={picker !== null}
        triggers={hasTrigger ? [] : triggerItems}
        onlyTriggers={empty}
        onAddTrigger={addTrigger}
        blocks={logicBlocks}
        providers={apps}
        models={models}
        presets={presets}
        connections={meta.connections}
        onAddModel={(p) => addAgent(p)}
        onAddPreset={(b) => addAgent(null, b)}
        onAddBlock={addBlock}
        onAddApp={(p) => addApp(p)}
        onAddOperation={(p, op) => addApp(p, op)}
        onClose={() => setPicker(null)}
      />

      <NodeDialog
        node={dialogNode}
        look={dialogLook}
        provider={dialogProvider}
        problems={problems.filter((p) => p.nodeId === dialogNode?.id)}
        notice={dialogNode ? blockNotice(dialogNode, meta.blocks) : null}
        onChooseOperation={(op) => {
          const fields = {};
          for (const f of op.fields ?? []) {
            if (f.default !== null && f.default !== undefined)
              fields[f.name] = f.default;
          }
          const sameName = dialogNode.name === dialogProvider?.label;
          patchNode(dialogNode.id, {
            ...(sameName ? { name: op.label } : {}),
            config: { ...dialogNode.config, skill: op.skill, fields },
          });
        }}
        onDelete={dialogNode ? () => deleteNode(dialogNode.id) : null}
        onClose={() => setDialogId(null)}
        inputs={
          dialogNode
            ? inputSources(flow, dialogNode.id, meta, connectorOfConnection, runResult?.steps)
            : null
        }
      >
        {dialogNode ? (
          <NodeForm
            node={dialogNode}
            block={blockOf(dialogNode, meta.blocks)}
            provider={dialogProvider}
            nodeTypes={meta.nodeTypes}
            actions={meta.actions}
            connections={meta.connections}
            // The dialog's input column offers earlier steps' fields instead.
            references={[]}
            onRename={(value) => patchNode(dialogNode.id, { name: value })}
            onChange={(config) => patchNode(dialogNode.id, { config })}
            providers={meta.providers}
            onConnectKey={connectKey}
            loadModels={loadModels}
          />
        ) : null}
      </NodeDialog>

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
      <Overlay open={pendingTrigger !== null}>
        <ConfirmDialog
          open
          title="Send for real?"
          message="This will send a real email through your connected account."
          confirmLabel="Send for real"
          danger
          onConfirm={() => doRun(pendingTrigger, true)}
          onCancel={() => setPendingTrigger(null)}
        />
      </Overlay>
      <Overlay open={leaving}>
        <ConfirmDialog
          open
          title="Leave without saving?"
          message="Your changes to this workflow have not been saved."
          confirmLabel="Leave"
          danger
          onConfirm={() => {
            setDirty(false);
            navigate("/workflows");
          }}
          onCancel={() => setLeaving(false)}
        />
      </Overlay>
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
