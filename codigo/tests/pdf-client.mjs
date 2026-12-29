// The three client export paths run against simulated HTTP responses and a fake DOM.
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import vm from "node:vm";
import { createRequire } from "node:module";

const frontend = path.resolve(process.env.TEST_FRONTEND_DIR || "frontend");
const ts = createRequire(path.join(frontend, "package.json"))("typescript");
const source = {};
for (const name of ["api", "investigations", "lab"]) {
  const file = await fs.readFile(path.join(frontend, "lib", name + ".ts"), "utf8");
  source[name] = ts.transpileModule(file, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
}

function simulate({ status = 200, mime = "application/pdf", body = "%PDF-1.4\n%%EOF", switchAccount = false } = {}) {
  const state = { session: "test-owner", requests: [], actions: [] };
  const globals = {
    process: { env: { NEXT_PUBLIC_API_BASE_URL: "https://fixture.invalid" } },
    Headers, Event,
    localStorage: {
      getItem: key => key === "websec_token" ? state.session : null,
      removeItem: key => { assert.equal(key, "websec_token"); state.session = null; },
    },
    fetch: async (url, options) => {
      state.requests.push(url);
      assert.equal(options.cache, "no-store");
      assert.equal(options.headers.get("Authorization"), "Bearer test-owner");
      if (switchAccount) state.session = "next-owner";
      return new Response(body, { status, headers: { "Content-Type": mime } });
    },
    document: {
      createElement(tag) {
        assert.equal(tag, "a");
        return {
          click() { assert.equal(this.href, "blob:test"); state.actions.push(this.download); },
          remove() { state.actions.push("removed"); },
        };
      },
      body: { appendChild() { state.actions.push("attached"); } },
    },
    URL: {
      createObjectURL(blob) { assert.ok(blob.size); state.actions.push("created"); return "blob:test"; },
      revokeObjectURL(url) { assert.equal(url, "blob:test"); state.actions.push("revoked"); },
    },
    window: {
      setTimeout(fn, delay) { assert.ok(delay > 0); state.release = fn; },
      dispatchEvent(event) { state.event = event.type; },
    },
  };
  const client = {};
  for (const [name, code] of Object.entries(source)) {
    const mod = { exports: {} };
    vm.runInNewContext(code, { ...globals, exports: mod.exports, module: mod,
      require: ref => { assert.equal(ref, "./api"); return client.api; } });
    client[name] = mod.exports;
  }
  return { client, state };
}

for (const [moduleName, method, segment, filename] of [
  ["api", "downloadReport", "scans", "websecai-analise-1.pdf"],
  ["investigations", "downloadInvestigation", "investigations", "websecai-1.pdf"],
  ["lab", "downloadLab", "lab", "websecai-code-1.pdf"],
]) {
  const { client, state } = simulate({ mime: "application/pdf; charset=binary" });
  await client[moduleName][method]("1");
  assert.deepEqual(state.requests, ["https://fixture.invalid/api/v1/" + segment + "/1/report"]);
  assert.deepEqual(state.actions, ["created", "attached", filename, "removed"]);
  state.release();
  assert.equal(state.actions.at(-1), "revoked");
}

const rejected = [
  { status: 401 }, { status: 403 }, { status: 404 },
  { mime: "text/html", body: "<html></html>" }, { body: "" },
  { body: "<html></html>" }, { switchAccount: true }, { switchAccount: true, status: 401 },
];
for (const options of rejected) {
  const { client, state } = simulate(options);
  await assert.rejects(client.api.downloadReport("1"), /PDF|sessão/i, JSON.stringify(options));
  assert.deepEqual(state.actions, []);
  assert.equal(state.session, options.switchAccount ? "next-owner" : options.status === 401 ? null : "test-owner");
  assert.equal(state.event, !options.switchAccount && options.status === 401 ? "websec-auth-changed" : undefined);
}
console.log(JSON.stringify({ client_exports: 3, rejected_cases: rejected.length, external_requests: 0 }));
