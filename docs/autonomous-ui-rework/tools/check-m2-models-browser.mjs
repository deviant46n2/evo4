/**
 * M2 models-page browser acceptance check — real-DOM assertions against the
 * live harness. Prereqs: backend :8766 (worktree source), vite dev :5173
 * pointed at it, Playwright resolvable via
 * NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * User directive 2026-12-08: the models page is a visual model + backend
 * browser with icons and per-model information; the Qwen-branded standalone
 * area is gone and its approval chain lives inside entity cards. This host's
 * Basalt eligibility is branched on API truth (VRAM pressure is real here),
 * never hardcoded, so the check stays honest if the host state changes.
 * Screenshots land in docs/autonomous-ui-rework/evidence/m2/.
 * Exit 0 = all green, 1 = failures listed, 2 = harness unreachable.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "m2");
mkdirSync(EVIDENCE, { recursive: true });

const apiRaw = async (method, url, body) => {
  const response = await fetch(API + url, {
    method,
    headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  return { status: response.status, text: await response.text() };
};

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}

// Host eligibility is API truth, branched — not hardcoded.
const preflight = await apiRaw("GET", "/hardware/basalt/preflight");
if (preflight.status !== 200) { console.error("harness unreachable: GET preflight"); process.exit(2); }
const eligible = JSON.parse(preflight.text).host.eligible === true;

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

// A — models tab: browser surface, icons, honest info, closed gates.
{
  const { context, page } = await open(1440, 900);
  // Discovery fires on Models mount (B7 race lesson: wait registered first).
  const discoveryPromise = page.waitForResponse(r => r.url().includes("/hardware/model-discovery"), { timeout: 60000 });
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  check("A1 tabbar replaces the workflow stages",
    (await page.locator(".models-tab").count()) === 3 &&
    (await page.locator(".model-workflow-nav").count()) === 0);
  check("A2 Models tab is active",
    (await page.locator(".models-tab.active", { hasText: "Models" }).count()) === 1);
  await discoveryPromise;
  // M3: the acquisition cards live inside the collapsed disclosure; open it
  // before visibility-dependent assertions. The M3 machine sections are
  // covered by check-m3-machine-models.mjs.
  await page.locator(".acquisition-disclosure > summary").click();
  await page.waitForSelector(".acquisition-disclosure[open]", { timeout: 5000 });
  await page.waitForSelector(".model-browser-grid .browser-card", { timeout: 15000 });
  const grid = page.locator(".model-browser-grid");
  check("A3 browser plots the real model formats",
    (await page.locator('[data-format="native"]').count()) === 1 &&
    (await page.locator('[data-format="gguf"]').count()) === 1);
  check("A4 model icons are hand-rolled SVG marks",
    (await grid.locator(".browser-mark svg").count()) >= 2);
  const native = page.locator('[data-format="native"]');
  check("A5 native card carries several honest info chips",
    (await native.locator(".browser-chip").count()) >= 2 &&
    (await native.locator(".browser-card-title h3").textContent()) === "Qwen4-35B-A3B");
  check("A6 native acquisition status is honest",
    (await native.locator(".browser-status", { hasText: "Not downloaded" }).count()) === 1);
  const gguf = page.locator('[data-format="gguf"]');
  const quantChips = await gguf.locator(".quant-chip").count();
  check("A7 quantization strip plots discovered sets (residue-tolerant)",
    quantChips >= 2 && (await gguf.locator(".quant-chip strong").first().textContent()).match(/^Q\d/),
    `${quantChips} sets`);
  check("A8 auxiliary artifacts are disclosed",
    (await gguf.locator(".browser-aux-note").count()) === 1);
  check("A9 discovery context strip is real",
    (await page.locator(".browser-context .browser-chip").count()) >= 2);
  check("A10 discovery scope note is honest",
    (await page.locator(".model-browser .browser-heading p", { hasText: "pins the Qwen4" }).count()) === 1);
  check("A11 no approve gate exists before any preview",
    (await page.locator(".model-browser button", { hasText: /^Approve/ }).count()) === 0);
  await shot(page, "01-models-1440.png");

  // Native card detail: chain steps + gate honesty (branched on API truth).
  await native.locator("button", { hasText: "Deploy & run" }).click();
  await page.waitForSelector('[data-format="native"] .browser-card-detail', { timeout: 5000 });
  check("A12 native chain shows its two stages",
    (await native.locator(".chain-step").count()) === 2);
  const prepare = native.locator("button", { hasText: "Prepare Qwen4 model download" });
  check("A12b prepare is disabled exactly when the host gate is closed",
    (await prepare.isDisabled()) === !eligible, `eligible=${eligible}`);
  await shot(page, "02-native-detail-1440.png");
  await context.close();
}
// B — backends tab: engine cards, catalog discovery, local candidates.
{
  const { context, page } = await open(1440, 900);
  // All three waits registered BEFORE the clicks that trigger them (B7 race
  // lesson): discovery fires on Models mount, catalog + inventory when the
  // llama.cpp card mounts on the Backends tab.
  const discoveryPromise = page.waitForResponse(r => r.url().includes("/hardware/model-discovery"), { timeout: 60000 });
  const releasesPromise = page.waitForResponse(r => r.url().includes("/hardware/backend-releases"), { timeout: 60000 });
  const inventoryPromise = page.waitForResponse(r => r.url().includes("/hardware/backend-installations"), { timeout: 60000 });
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  await page.locator(".models-tab", { hasText: "Backends" }).click();
  await page.waitForSelector(".backend-browser", { timeout: 15000 });
  check("B1 both engine cards plot",
    (await page.locator('[data-backend="basalt"]').count()) === 1 &&
    (await page.locator('[data-backend="llamacpp"]').count()) === 1);
  check("B2 backend icons render", (await page.locator(".backend-browser .browser-mark svg").count()) >= 2);
  const basalt = page.locator('[data-backend="basalt"]');
  check("B3 basalt install state is honest (fresh harness DB)",
    (await basalt.locator(".browser-status", { hasText: /Not installed|Installed|Installing/ }).count()) >= 1);
  const [releasesRes, inventoryRes] = await Promise.all([releasesPromise, inventoryPromise]);
  check("B4 discovery requests completed",
    releasesRes.status() < 500 && inventoryRes.status() < 500,
    `releases:${releasesRes.status()} installations:${inventoryRes.status()}`);
  await discoveryPromise;
  await page.waitForTimeout(400); // React state flush after the responses land
  const llamacpp = page.locator('[data-backend="llamacpp"]');
  const catalogError = llamacpp.locator(".workspace-error").first();
  if (!releasesRes.ok() || (await catalogError.count()) > 0) {
    check("B5 catalog failure is explicit in the UI", (await catalogError.count()) > 0);
  } else {
    check("B5 catalog settles on a real result",
      (await llamacpp.locator(".browser-chip", { hasText: /releases/ }).count()) === 1,
      (await llamacpp.locator(".browser-card-chips").textContent()).slice(0, 90));
  }
  check("B6 local candidates are listed and labelled",
    (await page.locator(".local-backend-row").count()) >= 1 &&
    (await page.locator(".local-backend-note", { hasText: "not Evo-managed" }).count()) >= 1);
  if (!eligible) {
    // Gate honesty: the backend card must show the real ineligibility reasons.
    await basalt.locator("button", { hasText: "Compatibility & install" }).click();
    await page.waitForSelector('[data-backend="basalt"] .browser-card-detail', { timeout: 5000 });
    const reasons = await basalt.locator(".browser-card-detail .workspace-error").first().textContent();
    check("B6b ineligibility reasons are shown, not hidden",
      (reasons || "").includes("VRAM") && (reasons || "").includes("RAM"), (reasons || "").slice(0, 70));
  }
  // llama.cpp detail: release select settles with real options or an error.
  await llamacpp.locator("button", { hasText: "Browse & install" }).click();
  await page.waitForSelector('[data-backend="llamacpp"] .browser-card-detail', { timeout: 5000 });
  const releaseOptions = await page.locator('select[aria-label="Backend release"] option').count();
  const installedState = await page.locator(".empty-state", { hasText: /No completed Evo-managed/ }).count();
  check("B7 install flow renders installed section + release options",
    releaseOptions > 0 && installedState === 1,
    `${releaseOptions} releases`);
  await shot(page, "03-backends-1440.png");
  await context.close();
}

// C — runtime tab keeps its functional panels behind the new chrome.
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  await page.locator(".models-tab", { hasText: "Runtime" }).click();
  await page.waitForSelector(".runtime-workflow-nav", { timeout: 15000 });
  check("C1 runtime nav survives the redesign",
    (await page.locator(".runtime-workflow-nav button").count()) >= 2);
  check("C2 fit & launch panel renders",
    (await page.locator(".workspace-panel h2", { hasText: "Qwen4 deployment assessment" }).count()) === 1);
  check("C3 advanced tools stay one disclosure away",
    (await page.locator("details.runtime-advanced-tools").count()) === 1);
  await shot(page, "04-runtime-1440.png");
  await context.close();
}

// D — mobile 620: cards stack, tabbar spans.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  // M3: the acquisition cards live inside the collapsed disclosure.
  await page.locator(".acquisition-disclosure > summary").click();
  await page.waitForSelector(".model-browser-grid", { timeout: 15000 });
  const cols = await page.locator(".model-browser-grid").first()
    .evaluate(el => getComputedStyle(el).gridTemplateColumns);
  check("D1 browser cards stack at mobile", cols.split(" ").length === 1, cols);
  await shot(page, "05-models-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

writeFileSync(path.join(EVIDENCE, "capture-results.json"),
  JSON.stringify({ consoleErrors, screenshots: shots, failures }, null, 2));
console.log(`\n${shots.length} screenshots -> docs/autonomous-ui-rework/evidence/m2/`);
if (failures > 0) { console.log(`${failures} FAILURE(S)`); process.exit(1); }
console.log("ALL GREEN");