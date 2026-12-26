import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { NodeDialog } from "./NodeDialog.jsx";

function Harness() {
  const [prompt, setPrompt] = useState("Summarise: ");
  const node = { id: "agent-1", type: "agent", name: "Agent", config: {} };
  const inputs = [
    {
      nodeId: "gmail-1",
      name: "Search emails",
      type: "action",
      provider: null,
      output: { items: [{ subject: "Hello" }] },
      fields: [
        {
          key: "items",
          path: "items",
          type: "list",
          children: [
            {
              key: "first item",
              path: "items.0",
              type: "object",
              children: [
                { key: "subject", path: "items.0.subject", type: "text" },
              ],
            },
          ],
        },
      ],
    },
  ];
  return (
    <NodeDialog
      node={node}
      look={null}
      provider={null}
      inputs={inputs}
      onClose={() => {}}
    >
      <textarea
        aria-label="Task"
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
      />
    </NodeDialog>
  );
}

describe("input panel", () => {
  it("shows earlier steps' fields with last-run values; a click inserts at the cursor", () => {
    render(<Harness />);
    expect(screen.getByLabelText(/input from earlier steps/i)).toBeTruthy();
    expect(screen.getByText('"Hello"'.replace(/"/g, ""))).toBeTruthy();
    const task = screen.getByLabelText("Task");
    fireEvent.focus(task);
    task.setSelectionRange(task.value.length, task.value.length);
    fireEvent.click(
      screen.getByRole("button", {
        name: "Insert {{gmail-1.items.0.subject}}",
      }),
    );
    expect(task.value).toBe("Summarise: {{gmail-1.items.0.subject}}");
    fireEvent.click(
      screen.getByRole("button", { name: "Insert {{gmail-1.items}}" }),
    );
    expect(task.value).toBe(
      "Summarise: {{gmail-1.items.0.subject}}{{gmail-1.items}}",
    );
  });

  it("a field drags as its reference", () => {
    render(<Harness />);
    const data = {
      value: null,
      setData(_t, v) {
        this.value = v;
      },
    };
    fireEvent.dragStart(
      screen.getByRole("button", {
        name: "Insert {{gmail-1.items.0.subject}}",
      }),
      { dataTransfer: data },
    );
    expect(data.value).toBe("{{gmail-1.items.0.subject}}");
  });
});
