import assert from "node:assert/strict";
import fs from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "frontend", "package.json"));
const { chromium } = require("playwright");
const site = new URL(process.env.WEBSECAI_TEST_FRONTEND || "http://127.0.0.1:3000");
assert.equal(site.hostname, "127.0.0.1", "Run against a loopback preview.");
const out = process.env.WEBSECAI_TEST_OUTPUT || path.join(root, "test-results", "optional-sources");
await fs.mkdir(out, { recursive: true });

const fixtures = [
  ["phishtank", "PhishTank", "Requer um limite diário e uma chave ou a ativação do modo sem chave pelo responsável."],
  ["exposure", "Exposição de dados", "Requer subscrição HIBP elegível, chave, domínio verificado e um limite diário. Devolve contagens de contas desse domínio."],
  ["hibp_catalog", "HIBP — metadados públicos", "Catálogo público por website, sem emails nem passwords. O responsável define o limite diário. Não requer chave."],
  ["urlscan", "urlscan — pesquisa passiva", "Requer uma chave e um limite diário. Pesquisa scans públicos já existentes."],
];
let catalogReady = false;
const posts = [];
const cors = { "access-control-allow-origin": site.origin, "access-control-allow-headers": "authorization, content-type", "access-control-allow-methods": "GET, POST, OPTIONS" };
const browser = await chromium.launch({
  headless: true,
  channel: process.env.WEBSECAI_TEST_CHROMIUM_CHANNEL || "chrome",
  args: ["--disable-background-networking", "--disable-component-update"],
});
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, serviceWorkers: "block" });

try {
  await context.addInitScript(() => localStorage.setItem("websec_token", "fixture-optional-sources"));
  await context.route("**/*", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname.startsWith("/api/v1/") && request.method() === "OPTIONS") {
      return route.fulfill({ status: 204, headers: cors });
    }
    if (url.pathname === "/api/v1/investigations/providers") {
      const providers = fixtures.map(([id, name, setup_note]) => {
        const ready = id === "hibp_catalog" && catalogReady;
        return { id, name, group: "optional", implemented: true, configured: ready, ready,
          availability_state: ready ? "ready" : "disabled", setup_note, blocked_reasons: [] };
      });
      return route.fulfill({ json: { providers, demo_enabled: true }, headers: cors });
    }
    if (url.pathname === "/api/v1/investigations" && request.method() === "POST") {
      posts.push(request.postDataJSON());
      return route.fulfill({ status: 202, json: { id: "fixture-optional-sources", status: "queued" }, headers: cors });
    }
    if (url.pathname === "/api/v1/investigations" || url.pathname === "/api/v1/investigations/") {
      return route.fulfill({ json: [], headers: cors });
    }
    if (url.origin === site.origin && !url.pathname.startsWith("/api/v1/")) return route.continue();
    return route.abort("blockedbyclient");
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const form = page.getByRole("group", { name: "Fontes opcionais", exact: true });
  await page.goto(new URL("/investigations", site).href);
  const catalog = form.getByRole("checkbox", { name: "HIBP — metadados públicos", exact: true });
  await catalog.waitFor();
  assert.equal(await form.locator("input:disabled").count(), 4);
  assert.match(await form.innerText(), /Inativa nesta instalação/);
  assert.match(await form.innerText(), /Não requer chave/);
  await form.screenshot({ path: path.join(out, "fontes-desktop.png") });
  await form.getByRole("link", { name: "Ver a configuração das fontes" }).click();
  assert.equal(await page.locator("details#sources-heading").getAttribute("open"), "");
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await form.scrollIntoViewIfNeeded();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  catalogReady = true;
  await page.goto(new URL("/investigations", site).href);
  await catalog.waitFor({ state: "visible" });
  assert.equal(await catalog.isEnabled(), true);
  assert.equal(await catalog.isChecked(), false);
  await catalog.focus();
  await page.keyboard.press("Space");
  assert.equal(await catalog.isChecked(), true);
  assert.equal(await form.locator("input:disabled").count(), 3);
  await form.screenshot({ path: path.join(out, "fontes-mobile-catalogo-disponivel.png") });

  await page.getByRole("button", { name: "Investigação pública" }).click();
  await page.getByLabel("Domínio ou URL público").fill("exemplo.example");
  const creation = page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/api/v1/investigations"));
  await page.getByRole("button", { name: "Iniciar investigação" }).click();
  await creation;
  assert.deepEqual(posts[0].optional_sources, ["hibp_catalog"]);

  await page.goto(new URL("/investigations", site).href);
  await catalog.check();
  const demo = page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/api/v1/investigations"));
  await page.getByRole("button", { name: "Explorar demonstração" }).click();
  await demo;
  assert.equal(posts[1].demo, true);
  assert.deepEqual(posts[1].optional_sources, []);
  assert.deepEqual(errors, []);
  console.log("OK: fontes inativas, ativação simulada do catálogo, teclado, larguras de 320/390 px e pedidos simulados.");
} finally {
  await context.close();
  await browser.close();
}
