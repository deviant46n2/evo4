/**
 * B5 model workflow + approval-chain acceptance check — real-DOM assertions
 * against the live harness.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * This host FAILS the Basalt eligibility gate for real (VRAM/RAM floors), so
 * the check proves the gate is enforced and honest instead of exercising an
 * approve flow it cannot legitimately reach: prepare buttons disabled, approve
 * buttons absent until a preview exists, server rejecting preview at the API
 * boundary. A full approve→evidence capture needs an eligible host; see
 * docs/autonomous-ui-rework/08-PROGRESS.md B5 limitations.
 * Screenshots land in docs/autonomous-ui-rework/evidence/b5/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "b5");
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

// Gate facts at the API boundary (real server, real host).
const preflight = await apiRaw("GET", "/hardware/basalt/preflight");
if (preflight.status !== 200) { console.error("harness unreachable: GET preflight"); process.exit(2); }
const preflightBody = JSON.parse(preflight.text);
check("G0 host eligibility gate is the server's truth", preflightBody.host.eligible === false,
  (preflightBody.host.reasons || []).join(" · ").slice(0, 80));
const previewProbe = await apiRaw("POST", "/hardware/backend-installations/basalt/preview", {});
check("G1 server rejects preview on an ineligible host (no gate bypass)",
  previewProbe.status === 409 && previewProbe.text.includes("Basalt host requirements are not met"),
  `status ${previewProbe.status}`);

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
const css = async (page, selector, prop) =>
  page.locator(selector).first().evaluate((el, p) => getComputedStyle(el)[p], prop);

// A — models view: tabbar browser, honest gate, affordance split (1440).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  check("A1 tabbar replaces the workflow stages",
    (await page.locator(".models-tab").count()) === 3 &&
    (await page.locator(".model-workflow-nav").count()) === 0);
  check("A2 browser plots two model formats",
    (await page.locator(".model-browser-grid .browser-card").count()) === 2);
  // Wait for the preflight to resolve before counting evidence chips.
  const gateError = page.locator('[data-backend="basalt"] .workspace-error, .browser-card .workspace-error').first();
  // The gate lives inside the backend card detail; open it first.
  await page.locator(".models-tab", { hasText: "Backends" }).click();
  await page.locator('[data-backend="basalt"] button', { hasText: "Compatibility & install" }).click();
  await gateError.waitFor({ timeout: 15000 });
  check("A3 host evidence chips render", (await page.locator(".browser-evidence .browser-chip").count()) >= 4);
  const gateText = await gateError.textContent();
  check("A4 ineligibility reasons are shown, not hidden",
    gateText.includes("VRAM") && gateText.includes("RAM"), gateText.slice(0, 70));
  const prepare = page.locator("button", { hasText: "Prepare Basalt 0.7.0 install" });
  check("A5 prepare stays disabled while the gate is closed", await prepare.isDisabled());
  check("A6 no approve button exists before a preview",
    (await page.locator("button", { hasText: /^Approve/ }).count()) === 0);
  await page.waitForTimeout(300); // let the tab transition settle before sampling
  const activeBg = await css(page, ".models-tab.active", "backgroundColor");
  check("A7 active tab on the unified surface", activeBg === "rgb(40, 31, 67)", activeBg);
  const noteColor = await css(page, ".model-management-page .policy-note", "color");
  check("A8 policy notes on the muted token", noteColor === "rgb(148, 143, 165)", noteColor);
  const cardBg = await css(page, ".browser-card", "backgroundColor");
  check("A9 browser cards structured on the raised surface", cardBg === "rgb(25, 38, 48)", cardBg);
  await page.locator(".models-tab", { hasText: "Models" }).click();
  await shot(page, "01-models-browser-1440.png");
  await context.close();
}

// C — the tabbar keeps progression quiet; only gates are primary.
// Fresh context: the A section's unmounted llama.cpp card can leave an
// in-flight catalog request whose response would satisfy these waits
// with stale data (the B7 race lesson, remount edition).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  // B8 review correction: response waits are registered BEFORE the clicks
  // that trigger them; then assert success (catalog UI) or an explicit
  // error — never capture the loading state as if it were completion.
  const releasesPromise = page.waitForResponse(r => r.url().includes("/hardware/backend-releases"), { timeout: 60000 });
  const inventoryPromise = page.waitForResponse(r => r.url().includes("/hardware/backend-installations"), { timeout: 60000 });
  await page.locator(".models-tab", { hasText: "Backends" }).click();
  await page.waitForSelector(".backend-browser", { timeout: 15000 });
  check("C1 backends stage renders its engine cards",
    (await page.locator('[data-backend="basalt"], [data-backend="llamacpp"]').count()) === 2);
  check("C2 stage navigation carries no primary button",
    (await page.locator(".models-tabbar .primary-button").count()) === 0 &&
    (await page.locator(".models-tabbar .quiet-button").count()) === 0);
  const [releasesRes, inventoryRes] = await Promise.all([releasesPromise, inventoryPromise]);
  await page.waitForTimeout(300); // React state flush after the responses land
  check("C2b discovery requests completed",
    releasesRes.status() < 500 && inventoryRes.status() < 500,
    `releases:${releasesRes.status()} installations:${inventoryRes.status()}`);
  // The llama.cpp card's own error box is the discovery signal.
  const llamacpp = page.locator('[data-backend="llamacpp"]');
  const discoveryError = llamacpp.locator(".workspace-error").first();
  const errored = !releasesRes.ok() || (await discoveryError.count()) > 0;
  if (errored) {
    check("C2c discovery failure is explicit in the UI",
      (await discoveryError.count()) > 0 && (await discoveryError.textContent()).trim().length > 0,
      (await discoveryError.count()) > 0 ? (await discoveryError.textContent()).slice(0, 80) : `HTTP ${releasesRes.status()}`);
  } else {
    // Open the install flow: the release select must settle with real options.
    await llamacpp.locator("button", { hasText: "Browse & install" }).click();
    await page.waitForSelector('[data-backend="llamacpp"] .browser-card-detail', { timeout: 5000 });
    const releaseOptions = await page.locator('select[aria-label="Backend release"] option').count();
    const installedState = await page.locator(".empty-state", { hasText: /No completed Evo-managed/ }).count();
    check("C2c discovery settled on a real catalog result",
      releaseOptions > 0 && installedState === 1,
      `${releaseOptions} releases · installed section:${installedState === 1 ? "rendered" : "missing"}`);
  }
  check("C2d capture is not the loading state",
    (await page.locator("button", { hasText: "Working…" }).count()) === 0);
  // Full-page capture so the settled discovery result (release catalog,
  // installed section) is visible in the evidence, not just the stage header.
  await page.screenshot({ path: path.join(EVIDENCE, "02-backends-1440.png"), fullPage: true });
  shots.push("02-backends-1440.png");

  await page.locator(".models-tab", { hasText: "Runtime" }).click();
  await page.waitForSelector(".runtime-workflow-nav", { timeout: 15000 });
  const navActive = await css(page, ".runtime-workflow-nav button.active", "backgroundColor");
  check("C3 runtime nav active on the unified family", navActive === "rgb(38, 29, 67)", navActive);
  await shot(page, "03-runtime-1440.png");
  await context.close();
}

// D — mobile 620: single-column browser, cards stack.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  // M3: the acquisition cards live inside the collapsed disclosure; open it
  // before any visibility-dependent assertion.
  await page.locator(".acquisition-disclosure > summary").click();
  await page.waitForSelector(".model-browser-grid", { timeout: 15000 });
  const navCols = await css(page, ".model-browser-grid", "gridTemplateColumns");
  check("D1 browser cards stack at mobile", navCols.split(" ").length === 1, navCols);
  await shot(page, "04-models-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

writeFileSync(path.join(EVIDENCE, "capture-results.json"),
  JSON.stringify({ consoleErrors, screenshots: shots, failures }, null, 2));
console.log(`\n${shots.length} screenshots -> docs/autonomous-ui-rework/evidence/b5/`);
if (failures > 0) { console.log(`${failures} FAILURE(S)`); process.exit(1); }
console.log("ALL GREEN");
