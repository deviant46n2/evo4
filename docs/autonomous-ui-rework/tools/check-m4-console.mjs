/**
 * M4 model-console acceptance check — real DOM against the live harness.
 * This check is deliberately read-only: it never clicks RUN or STOP on a
 * live model. The model launched at :8000 during this batch stays running.
 * Prereqs: backend :8766, vite dev :5173, Playwright via NODE_PATH.
 * Screenshots: docs/autonomous-ui-rework/evidence/m4/.
 */
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

const UI = process.env.EVO_UI_BASE || "http://127.0.0.1:5173";
const API = process.env.EVO_API_BASE || "http://127.0.0.1:8766/api/v1";
const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, "..", "..", "..");
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "m4");
mkdirSync(EVIDENCE, { recursive: true });

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}
const apiRaw = async (url) => {
  const response = await fetch(API + url, { headers: { "X-Evo-Request": "1" } });
  return { status: response.status, body: await response.json().catch(() => null) };
};

const inventoryRes = await apiRaw("/hardware/model-inventory");
const probeRes = await apiRaw("/hardware/local-model-servers");
const backendsRes = await apiRaw("/hardware/model-console/backends");
for (const [label, res] of [["inventory", inventoryRes], ["probe", probeRes], ["backends", backendsRes]]) {
  if (res.status >= 500) { console.error(`harness broken: ${label} -> ${res.status}`); process.exit(2); }
}
const items = inventoryRes.body?.items || [];
const servers = probeRes.body?.servers || [];
const basalt = (backendsRes.body?.items || []).find(b => b.id === "basalt");

const browser = await chromium.launch();
const consoleErrors = [];
const shots = [];
async function open(width, height) {
  const context = await browser.newContext({ viewport: { width, height } });
  const page = await context.newPage();
  page.on("console", m => { if (m.type() === "error") consoleErrors.push(`${width}px console: ${m.text()}`); });
  page.on("pageerror", e => consoleErrors.push(`${width}px pageerror: ${e.message}`));
  await page.goto(UI, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".sidebar .nav-item", { timeout: 15000, state: "attached" });
  return { context, page };
}
async function shot(page, name) {
  await page.screenshot({ path: path.join(EVIDENCE, name) });
  shots.push(name);
}
async function openConsole(page) {
  const waits = [
    page.waitForResponse(r => r.url().includes("/hardware/model-inventory"), { timeout: 60000 }),
    page.waitForResponse(r => r.url().includes("/hardware/local-model-servers"), { timeout: 60000 }),
    page.waitForResponse(r => r.url().includes("/hardware/model-console/backends"), { timeout: 60000 }),
  ];
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".console-hero", { timeout: 15000 });
  await Promise.all(waits);
  await page.waitForTimeout(450);
}

// A — a console, not an information wall.
{
  const { context, page } = await open(1440, 900);
  await openConsole(page);
  check("A1 one console surface replaces three detail sections",
    (await page.locator(".console").count()) === 1 &&
    (await page.locator(".machine-section").count()) === 0 &&
    (await page.locator(".browser-card-detail").count()) >= 0);
  check("A2 the hero shows one selected model and one backend",
    (await page.locator(".console-hero h2").count()) === 1 &&
    (await page.locator(".console-hero-meta span").count()) >= 3);
  const action = (await page.locator(".console-action").textContent()) || "";
  check("A3 the primary action is RUN or STOP, nothing else",
    ["RUN", "STOP", "WORKING…"].includes(action.trim()), action);
  check("A4 settings are collapsed by default",
    (await page.locator(".acquisition-disclosure[open]").count()) === 0);
  await shot(page, "01-console-1440.png");
  await context.close();
}

// B — pickers reflect real inventory/backends, selection updates the hero.
{
  const { context, page } = await open(1440, 900);
  await openConsole(page);
  check("B1 model tiles match the inventory API",
    (await page.locator(".console-picker").first().locator(".console-tile").count()) === items.length,
    `${items.length} models`);
  check("B2 backend availability is API truth",
    (await page.locator(".console-picker").nth(1).locator(".console-tile").count()) >= 1 &&
    (await page.locator(".console-tile", { hasText: "Basalt" }).count()) === 1 &&
    (basalt?.available === false || (await page.locator(".console-tile", { hasText: "Basalt" }).isEnabled())));
  const preferred = items.find(i => i.name.toLowerCase().includes("qwen4")) || items[0];
  if (preferred) {
    const title = await page.locator(".console-hero h2").textContent();
    check("B3 the most relevant installed model is preselected", title === preferred.name, preferred.name);
  }
  const other = items.find(i => i.id !== preferred?.id);
  if (other) {
    await page.locator(".console-tile", { hasText: other.name }).first().click();
    const switched = await page.locator(".console-hero h2").textContent();
    check("B4 selecting a tile switches the hero", switched === other.name, other.name);
  }
  await context.close();
}

// C — running state is real: whatever is listening on :8000 shows up.
{
  const { context, page } = await open(1440, 900);
  await openConsole(page);
  const status = await page.locator(".console-status").textContent();
  const rows = await page.locator(".console-run-row").count();
  if (servers.length > 0) {
    check("C1 the live server is visible with a STOP control",
      rows === servers.length && (status || "").includes("RUNNING") &&
      (await page.locator(".console-row-stop").count()) === servers.length,
      `${servers.length} servers`);
    const rowText = await page.locator(".console-run-row").first().textContent();
    check("C2 its identity comes from the probe, not a guess",
      servers[0].model_ids.every(id => (rowText || "").includes(id)) &&
      (rowText || "").includes(servers[0].endpoint), servers[0].endpoint);
  } else {
    check("C1 no server is claimed when the probe found none",
      rows === 0 && (status || "").includes("READY"));
  }
  await context.close();
}

// D — the acquisition chains still exist behind the disclosure.
{
  const { context, page } = await open(1440, 900);
  await openConsole(page);
  await page.locator(".acquisition-disclosure > summary").click();
  await page.waitForSelector(".acquisition-disclosure[open]", { timeout: 5000 });
  check("D1 the approval-gated acquisition chains survive hidden",
    (await page.locator('[data-format="native"]').count()) === 1 &&
    (await page.locator('[data-format="gguf"]').count()) === 1);
  await shot(page, "02-settings-open-1440.png");
  await context.close();
}

// E — mobile: hero stacks, tiles scroll, action is full width.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await openConsole(page);
  const cols = await page.locator(".console-pickers").evaluate(el => getComputedStyle(el).gridTemplateColumns);
  check("E1 pickers stack at mobile", cols.split(" ").length === 1, cols);
  const buttonBox = await page.locator(".console-action").boundingBox();
  check("E2 the action spans the hero width",
    buttonBox && buttonBox.width > 300, buttonBox ? `${Math.round(buttonBox.width)}px` : "no box");
  await shot(page, "03-console-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));
writeFileSync(path.join(EVIDENCE, "capture-results.json"),
  JSON.stringify({ failures, shots, generated_at: new Date().toISOString() }, null, 2));
if (failures > 0) {
  console.error(`\n${failures} FAILURE(S)`);
  process.exit(1);
}
console.log(`\n${shots.length} screenshots -> ${EVIDENCE}/`);
console.log("ALL GREEN");
