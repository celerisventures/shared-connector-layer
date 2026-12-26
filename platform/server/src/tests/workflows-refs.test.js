import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  FlowError,
  findRefs,
  resolveDeep,
  resolveTemplate,
} from "../workflows/refs.js";

describe("workflow references", () => {
  it("resolves a plain reference", () => {
    assert.equal(
      resolveTemplate("Hi {{trigger.sender}}", { trigger: { sender: "a@b.c" } }),
      "Hi a@b.c",
    );
  });

  it("resolves nested paths and hyphenated node ids", () => {
    assert.equal(
      resolveTemplate("{{reply-1.data.id}}", { "reply-1": { data: { id: "X" } } }),
      "X",
    );
  });

  it("turns object values into JSON", () => {
    assert.equal(
      resolveTemplate("{{a.b}}", { a: { b: { n: 1 } } }),
      '{"n":1}',
    );
  });

  it("unknown node throws UNRESOLVED_REFERENCE", () => {
    assert.throws(
      () => resolveTemplate("{{ghost.x}}", {}),
      (e) => e instanceof FlowError && e.code === "UNRESOLVED_REFERENCE",
    );
  });

  it("unknown field throws UNRESOLVED_REFERENCE", () => {
    assert.throws(
      () => resolveTemplate("{{trigger.nope}}", { trigger: { from: "x" } }),
      (e) => e instanceof FlowError && e.code === "UNRESOLVED_REFERENCE",
    );
  });

  it("substituted text is not expanded again", () => {
    const state = { trigger: { subject: "{{trigger.text}}", text: "SECRET" } };
    assert.equal(resolveTemplate("{{trigger.subject}}", state), "{{trigger.text}}");
  });

  it("findRefs lists every reference", () => {
    assert.deepEqual(findRefs("{{trigger.subject}} and {{reply-1.id}}"), [
      { node: "trigger", path: "subject" },
      { node: "reply-1", path: "id" },
    ]);
  });

  it("resolveDeep walks objects and arrays and leaves numbers alone", () => {
    const out = resolveDeep(
      { a: "{{trigger.sender}}", b: ["x {{trigger.sender}}", 5], c: { d: 7 } },
      { trigger: { sender: "z" } },
    );
    assert.deepEqual(out, { a: "z", b: ["x z", 5], c: { d: 7 } });
  });
});
