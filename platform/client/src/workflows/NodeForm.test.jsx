import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { ALLOWED_ACTIONS } from "../api/sample.js";
import { NodeForm } from "./NodeForm.jsx";

const nodeTypes = [
  { type: "trigger", label: "Trigger", configSchema: { fields: [] } },
  {
    type: "condition",
    label: "Condition",
    configSchema: {
      fields: [
        { name: "field", type: "text", required: true },
        { name: "operator", type: "select", options: ["contains", "not contains", "equals"], required: true },
        { name: "value", type: "text", required: true },
      ],
    },
  },
  { type: "action", label: "Action", configSchema: { fields: [] } },
  { type: "end", label: "End", configSchema: { fields: [{ name: "result", type: "longtext" }] } },
];
const connections = [{ id: "conn_1", connector: "gmail", accountLabel: "Gmail (fake)" }];
const references = ["{{trigger.subject}}", "{{trigger.from}}"];

function Harness({ initial, onChange = () => {} }) {
  const [node, setNode] = useState(initial);
  return (
    <NodeForm
      node={node}
      nodeTypes={nodeTypes}
      actions={ALLOWED_ACTIONS}
      connections={connections}
      references={references}
      onRename={(name) => setNode((n) => ({ ...n, name }))}
      onChange={(config) => {
        onChange(config);
        setNode((n) => ({ ...n, config }));
      }}
    />
  );
}

describe("NodeForm", () => {
  it("a condition shows field, operator and value and reports changes", async () => {
    const onChange = vi.fn();
    render(
      <Harness
        initial={{
          id: "cond-1",
          type: "condition",
          name: "Price?",
          config: { field: "{{trigger.subject}}", operator: "contains", value: "" },
        }}
        onChange={onChange}
      />,
    );
    expect(screen.getByLabelText(/^field/i)).toBeTruthy();
    expect(screen.getByLabelText(/^operator/i)).toBeTruthy();
    await userEvent.type(screen.getByLabelText(/^value/i), "x");
    expect(onChange).toHaveBeenLastCalledWith({
      field: "{{trigger.subject}}",
      operator: "contains",
      value: "x",
    });
  });

  it("an action lists the connection's skills and its required fields", async () => {
    render(
      <Harness
        initial={{
          id: "action-1",
          type: "action",
          name: "Reply",
          config: { connectionId: "", skill: "", fields: {} },
        }}
      />,
    );
    await userEvent.selectOptions(screen.getByLabelText(/^connection/i), "conn_1");
    const skill = screen.getByLabelText(/^skill/i);
    expect(within(skill).getByRole("option", { name: "email.reply" })).toBeTruthy();
    await userEvent.selectOptions(skill, "email.reply");
    expect(screen.getByLabelText(/^messageId/i).required).toBe(true);
    expect(screen.getByLabelText(/^text/i).required).toBe(true);
    expect(screen.getByLabelText(/^replyAll/i).required).toBe(false);
  });

  it("choosing a connection keeps a skill and fields it supports", async () => {
    const onChange = vi.fn();
    render(
      <Harness
        initial={{
          id: "action-1",
          type: "action",
          name: "Reply",
          config: {
            connectionId: "",
            skill: "email.reply",
            fields: { messageId: "{{trigger.messageId}}", text: "Prepared reply" },
          },
        }}
        onChange={onChange}
      />,
    );
    await userEvent.selectOptions(screen.getByLabelText(/^connection/i), "conn_1");
    expect(onChange).toHaveBeenLastCalledWith({
      connectionId: "conn_1",
      skill: "email.reply",
      fields: { messageId: "{{trigger.messageId}}", text: "Prepared reply" },
    });
    expect(screen.getByLabelText(/^text/i).value).toBe("Prepared reply");
  });

  it("choosing a connection drops a skill it does not support", async () => {
    const onChange = vi.fn();
    render(
      <Harness
        initial={{
          id: "action-1",
          type: "action",
          name: "Send",
          config: { connectionId: "", skill: "message.send", fields: { text: "x" } },
        }}
        onChange={onChange}
      />,
    );
    await userEvent.selectOptions(screen.getByLabelText(/^connection/i), "conn_1");
    expect(onChange).toHaveBeenLastCalledWith({
      connectionId: "conn_1",
      skill: "",
      fields: {},
    });
  });

  it("choosing a reference appends it to the text field", async () => {
    render(
      <Harness
        initial={{
          id: "action-1",
          type: "action",
          name: "Reply",
          config: { connectionId: "conn_1", skill: "email.reply", fields: { text: "Hi " } },
        }}
      />,
    );
    await userEvent.selectOptions(
      screen.getByLabelText(/insert reference into text/i),
      "{{trigger.from}}",
    );
    expect(screen.getByLabelText(/^text/i).value).toBe("Hi {{trigger.from}}");
  });

  it("renaming reports the new name", async () => {
    const { container } = render(
      <Harness
        initial={{ id: "end-1", type: "end", name: "Done", config: { result: "" } }}
      />,
    );
    const name = screen.getByLabelText(/^name/i);
    await userEvent.clear(name);
    await userEvent.type(name, "Finished");
    expect(name.value).toBe("Finished");
    expect(container).toBeTruthy();
  });
});
