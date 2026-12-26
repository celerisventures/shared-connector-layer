import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { RefContext, RefInput } from "./RefInput.jsx";
import { describeRef, flattenSources, openRefBefore, tokenize } from "./refText.js";

const SOURCES = [
  {
    nodeId: "gmail-1",
    name: "Search emails",
    type: "action",
    output: { items: [{ subject: "Hello", sender: "a@b.c" }] },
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
              { key: "sender", path: "items.0.sender", type: "text" },
            ],
          },
        ],
      },
    ],
  },
];

describe("reference text", () => {
  it("finds references and names them in words", () => {
    const parts = tokenize("Hi {{gmail-1.items.0.sender}}!");
    expect(parts.map((p) => Boolean(p.ref))).toEqual([false, true, false]);
    const options = flattenSources(SOURCES);
    const meaning = describeRef(parts[1].ref, options, SOURCES);
    expect(meaning).toMatchObject({ status: "ok", label: "Search emails › items › first item › sender", value: "a@b.c" });
    expect(describeRef({ node: "gmail-1", path: "items.0.nope" }, options, SOURCES).status).toBe("unknown-field");
    expect(describeRef({ node: "end-1", path: "result" }, options, SOURCES).status).toBe("unknown-step");
    expect(openRefBefore("Dear {{sen", 10)).toEqual({ start: 5, query: "sen" });
    expect(openRefBefore("Dear {{a.b}} x", 14)).toBeNull();
  });
});

function Box({ initial }) {
  const [value, setValue] = useState(initial);
  return (
    <RefContext.Provider value={{ sources: SOURCES, options: flattenSources(SOURCES) }}>
      <RefInput multiline aria-label="Task" value={value} onChange={setValue} />
    </RefContext.Provider>
  );
}

describe("RefInput", () => {
  it("lists the references it uses, with their last-run values", () => {
    render(<Box initial="Reply to {{gmail-1.items.0.sender}}" />);
    const uses = within(screen.getByRole("list", { name: /fields used here/i }));
    expect(uses.getByText("Search emails › items › first item › sender")).toBeTruthy();
    expect(uses.getByText("= a@b.c")).toBeTruthy();
  });

  it("typing {{ suggests fields; Enter puts the chosen one in", () => {
    render(<Box initial="" />);
    const box = screen.getByLabelText("Task");
    box.focus();
    fireEvent.change(box, { target: { value: "Hi {{subj", selectionStart: 9, selectionEnd: 9 } });
    box.setSelectionRange(9, 9);
    fireEvent.change(box, { target: { value: "Hi {{subj" } });
    const menu = screen.getByRole("listbox", { name: /insert a field/i });
    expect(within(menu).getByText("Search emails › items › first item › subject")).toBeTruthy();
    fireEvent.keyDown(box, { key: "Enter" });
    expect(box.value).toBe("Hi {{gmail-1.items.0.subject}}");
  });

  it("Backspace after a reference removes all of it; a click selects all of it", () => {
    render(<Box initial="A {{gmail-1.items.0.sender}}" />);
    const box = screen.getByLabelText("Task");
    box.setSelectionRange(10, 10);
    fireEvent.click(box);
    expect([box.selectionStart, box.selectionEnd]).toEqual([2, 28]);
    box.setSelectionRange(28, 28);
    fireEvent.keyDown(box, { key: "Backspace" });
    expect(box.value).toBe("A ");
  });
});
