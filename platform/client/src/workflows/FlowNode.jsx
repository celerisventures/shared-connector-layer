import { Handle, Position } from "@xyflow/react";
import ToolIcon from "../tools/ToolIcon.jsx";
import { NODE_ICONS, WarnIcon } from "./icons.jsx";

export const TYPE_LABELS = {
  trigger: "Trigger",
  condition: "Condition",
  action: "Action",
  end: "End",
};

/** One box on the canvas. `data` comes from the editor's display layer. */
export function FlowNode({ data, selected }) {
  const type = data.flowType;
  // `look` comes from the node's block in the database; the type is the fallback.
  const look = data.look;
  const Icon = look?.Icon ?? NODE_ICONS[type];
  const style = look?.color
    ? {
        "--block-main": look.color.main,
        "--block-ink": look.color.ink,
        "--block-soft": look.color.soft,
      }
    : undefined;
  // The block's name says what kind of step this is, unless the step is
  // still called by that same name: then the type says more.
  const kind =
    look?.label && look.label !== data.name ? look.label : (TYPE_LABELS[type] ?? type);
  const classes = [
    "flow-node",
    `flow-node--${type}`,
    selected ? "is-selected" : "",
    data.visited ? "is-visited" : "",
    data.failed ? "is-failed" : "",
    data.problem ? "has-problem" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes} style={style} data-visited={data.visited ? "true" : undefined}>
      {type !== "trigger" ? (
        <Handle type="target" position={Position.Left} className="flow-handle" />
      ) : null}
      <div className="flow-node__head">
        <span className={`flow-node__icon${look?.logo ? " flow-node__icon--logo" : ""}`}>
          {look?.logo ? (
            <ToolIcon id={look.logo} className="tool-icon nc-logo nc-logo--sm" />
          ) : Icon ? (
            <Icon size={16} />
          ) : null}
        </span>
        <span className="flow-node__type">{kind}</span>
        {data.problem ? (
          <span className="flow-node__warn" title={data.problem}>
            <WarnIcon size={14} />
          </span>
        ) : null}
      </div>
      <div className="flow-node__name">{data.name}</div>
      {data.summary ? <div className="flow-node__summary">{data.summary}</div> : null}

      {type === "condition" ? (
        <>
          <Handle
            type="source"
            position={Position.Right}
            id="true"
            className="flow-handle flow-handle--true"
            style={{ top: "35%" }}
          />
          <span className="flow-node__branch flow-node__branch--true">yes</span>
          <Handle
            type="source"
            position={Position.Right}
            id="false"
            className="flow-handle flow-handle--false"
            style={{ top: "72%" }}
          />
          <span className="flow-node__branch flow-node__branch--false">no</span>
        </>
      ) : type !== "end" ? (
        <Handle type="source" position={Position.Right} className="flow-handle" />
      ) : null}

      {/* "+" on an open exit: adds the next step there, already connected. */}
      {(data.openExits ?? []).map((branch) => (
        <button
          key={branch ?? "out"}
          type="button"
          className={`flow-add nodrag nopan flow-add--${branch ?? "out"}`}
          aria-label={
            branch ? `Add a step on the ${branch === "true" ? "yes" : "no"} path` : `Add a step after ${data.name}`
          }
          title="Add a step"
          onClick={(e) => {
            e.stopPropagation();
            data.onAddAfter?.(branch);
          }}
        >
          +
        </button>
      ))}
    </div>
  );
}
