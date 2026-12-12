import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { runServiceEnv } from "./service-env.mjs";

const SAMPLE = `# comment keep me
PRODUCTS=voicelink:abc123
ALLOWED_RETURN_URLS=http://localhost:3000/cb
USE_FAKE_ADAPTERS=true
PUBLIC_BASE_URL=https://example.com
OTHER_SECRET=super-secret-value
BLANK_LINE_ABOVE=

`;

describe("service-env", () => {
  it("check output contains no secret value", async () => {
    let file = SAMPLE;
    const result = await runServiceEnv(["--file", "fake.env", "check"], {
      read: async () => file,
      write: async () => {
        throw new Error("should not write");
      },
    });
    assert.equal(result.stdout.includes("super-secret-value"), false);
    assert.equal(result.stdout.includes("abc123"), false);
    assert.match(result.stdout, /PRODUCTS=set/);
    assert.match(result.stdout, /USE_FAKE_ADAPTERS=set value=true/);
    assert.match(
      result.stdout,
      /ALLOWED_RETURN_URLS=set value=http:\/\/localhost:3000\/cb/,
    );
  });

  it("append keeps voicelink and does not add a duplicate", async () => {
    let file = SAMPLE;
    await runServiceEnv(
      ["--file", "fake.env", "append", "PRODUCTS", "platform:deadbeef"],
      {
        read: async () => file,
        write: async (_p, c) => {
          file = c;
        },
      },
    );
    assert.match(file, /PRODUCTS=voicelink:abc123,platform:deadbeef/);
    assert.match(file, /OTHER_SECRET=super-secret-value/);
    assert.match(file, /# comment keep me/);

    await runServiceEnv(
      ["--file", "fake.env", "append", "PRODUCTS", "platform:deadbeef"],
      {
        read: async () => file,
        write: async (_p, c) => {
          file = c;
        },
      },
    );
    assert.equal(
      file.match(/platform:deadbeef/g)?.length,
      1,
    );
  });

  it("add leaves an existing value alone", async () => {
    let file = `${SAMPLE}WEBHOOK_URL_PLATFORM=http://already\n`;
    await runServiceEnv(
      [
        "--file",
        "fake.env",
        "add",
        "WEBHOOK_URL_PLATFORM",
        "http://127.0.0.1:5300/api/events/connector",
      ],
      {
        read: async () => file,
        write: async (_p, c) => {
          file = c;
        },
      },
    );
    assert.match(file, /WEBHOOK_URL_PLATFORM=http:\/\/already/);
    assert.equal(file.includes("127.0.0.1:5300"), false);
  });

  it("any other key is refused", async () => {
    await assert.rejects(
      () =>
        runServiceEnv(["--file", "fake.env", "append", "OTHER_SECRET", "x"], {
          read: async () => SAMPLE,
          write: async () => {},
        }),
      /not allowed/,
    );
    await assert.rejects(
      () =>
        runServiceEnv(["--file", "fake.env", "add", "PRODUCTS", "x"], {
          read: async () => SAMPLE,
          write: async () => {},
        }),
      /not allowed/,
    );
  });

  it("all other lines are byte-for-byte unchanged", async () => {
    let file = SAMPLE;
    await runServiceEnv(
      [
        "--file",
        "fake.env",
        "append",
        "ALLOWED_RETURN_URLS",
        "http://localhost:5174/connected",
      ],
      {
        read: async () => file,
        write: async (_p, c) => {
          file = c;
        },
      },
    );
    const lines = file.split(/\r?\n/);
    assert.equal(lines[0], "# comment keep me");
    assert.equal(lines[1], "PRODUCTS=voicelink:abc123");
    assert.equal(lines[3], "USE_FAKE_ADAPTERS=true");
    assert.equal(lines[5], "OTHER_SECRET=super-secret-value");
  });
});
