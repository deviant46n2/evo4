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

// A — models view: stages, honest gate, affordance split (1440).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".model-workflow-nav", { timeout: 15000 });
  check("A1 workflow shows three stages", (await page.locator(".model-workflow-step").count()) === 3);
  check("A2 acquisition panel shows four stages",
    (await page.locator(".model-library-selection").count()) === 4);
  // Wait for the preflight to resolve before counting evidence chips.
  const gateError = page.locator(".basalt-qwen4-panel .workspace-error").first();
  await gateError.waitFor({ timeout: 15000 });
  check("A3 host evidence chips render", (await page.locator(".model-library-meta span").count()) >= 4);
  const gateText = await gateError.textContent();
  check("A4 ineligibility reasons are shown, not hidden",
    gateText.includes("VRAM") && gateText.includes("RAM"), gateText.slice(0, 70));
  const prepare = page.locator("button", { hasText: "Prepare Basalt 0.7.0 install" });
  check("A5 prepare stays disabled while the gate is closed", await prepare.isDisabled());
  check("A6 no approve button exists before a preview",
    (await page.locator("button", { hasText: /^Approve/ }).count()) === 0);
  const activeBg = await css(page, ".model-workflow-step.active", "backgroundColor");
  check("A7 active stage on the unified surface", activeBg === "rgb(29, 48, 35)", activeBg);
  const noteColor = await css(page, ".model-management-page .policy-note", "color");
  check("A8 policy notes on the muted token", noteColor === "rgb(145, 163, 152)", noteColor);
  const stageBg = await css(page, ".model-library-selection", "backgroundColor");
  check("A9 acquisition stages structured on deep surface", stageBg === "rgb(17, 25, 35)", stageBg);
  await shot(page, "01-models-stages-1440.png");

  // C — stage navigation keeps progression quiet; only gates are primary.
  // B8 review correction: discovery must reach a stable, meaningful result
  // before the capture. Response waits are registered BEFORE the stage click
  // (the B7 race lesson); then assert success (catalog UI) or an explicit
  // error — never capture the loading state as if it were completion.
  const releasesPromise = page.waitForResponse(r => r.url().includes("/hardware/backend-releases"), { timeout: 60000 });
  const inventoryPromise = page.waitForResponse(r => r.url().includes("/hardware/backend-installations"), { timeout: 60000 });
  await page.locator(".model-workflow-step", { hasText: "Backends" }).click();
  await page.waitForSelector(".configuration-page, .workspace-page", { timeout: 15000 });
  await page.locator(".basalt-qwen4-panel, .workspace-panel").first().waitFor({ timeout: 15000 });
  check("C1 backends stage renders its status card",
    (await page.locator(".workspace-panel h2", { hasText: "Basalt inference backend" }).count()) === 1);
  check("C2 stage navigation carries no primary button",
    (await page.locator(".model-workflow-actions .primary-button").count()) === 0 &&
    (await page.locator(".model-workflow-actions .quiet-button", { hasText: "Open" }).count()) === 1);
  const [releasesRes, inventoryRes] = await Promise.all([releasesPromise, inventoryPromise]);
  await page.waitForTimeout(300); // React state flush after the responses land
  check("C2b discovery requests completed",
    releasesRes.status() < 500 && inventoryRes.status() < 500,
    `releases:${releasesRes.status()} installations:${inventoryRes.status()}`);
  // The BackendInstallPanel is the last workspace panel in the backends tab;
  // its own error box is the discovery signal.
  const backendPanel = page.locator(".workspace-panel").last();
  const discoveryError = backendPanel.locator(".workspace-error").first();
  const errored = !releasesRes.ok() || (await discoveryError.count()) > 0;
  if (errored) {
    check("C2c discovery failure is explicit in the UI",
      (await discoveryError.count()) > 0 && (await discoveryError.textContent()).trim().length > 0,
      (await discoveryError.count()) > 0 ? (await discoveryError.textContent()).slice(0, 80) : `HTTP ${releasesRes.status()}`);
  } else {
    const releaseOptions = await page.locator('select[aria-label="Backend release"] option').count();
    const installedState = await page.locator(".workflow-details, .empty-state", { hasText: /installation|No completed/ }).count();
    check("C2c discovery settled on a real catalog result",
      releaseOptions > 0 && installedState > 0,
      `${releaseOptions} releases · installed section:${installedState > 0 ? "rendered" : "missing"}`);
  }
  check("C2d capture is not the loading state",
    (await page.locator("button", { hasText: "Working…" }).count()) === 0);
  // Full-page capture so the settled discovery result (release catalog,
  // installed section) is visible in the evidence, not just the stage header.
  await page.screenshot({ path: path.join(EVIDENCE, "02-backends-1440.png"), fullPage: true });
  shots.push("02-backends-1440.png");

  await page.locator(".model-workflow-step", { hasText: "Runtime" }).click();
  await page.waitForSelector(".runtime-workflow-nav", { timeout: 15000 });
  const navActive = await css(page, ".runtime-workflow-nav button.active", "backgroundColor");
  check("C3 runtime nav active on the unified family", navActive === "rgb(36, 60, 42)", navActive);
  await shot(page, "03-runtime-1440.png");
  await context.close();
}

// D — mobile 620: single-column workflow, stages stack.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".model-workflow-nav", { timeout: 15000 });
  const navCols = await css(page, ".model-workflow-nav", "gridTemplateColumns");
  check("D1 workflow stacks at mobile", navCols.split(" ").length === 1, navCols);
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
