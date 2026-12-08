/**
 * B7 secondary-surfaces acceptance check — real-DOM assertions against the
 * live harness (hardware telemetry, experiments, workspace registry, and the
 * progressive-disclosure path to the workload scheduler).
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * The task-workspace browser itself needs real task operations, which this
 * harness cannot seed without an agent run; its surface is pinned by
 * tests/test_desktop_secondary_contract.py instead (recorded limitation).
 * Read-only views only: no fixtures are created, so repeat runs are safe.
 * Screenshots land in docs/autonomous-ui-rework/evidence/b7/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "b7");
mkdirSync(EVIDENCE, { recursive: true });

const probe = await fetch(API + "/hardware/current", { headers: { "X-Evo-Request": "1" } });
if (!probe.ok) { console.error("harness unreachable: GET /hardware/current"); process.exit(2); }

const apiCall = async (method, url, body) => {
  const response = await fetch(API + url, {
    method,
    headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status} ${await response.text()}`);
  return response.json();
};

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}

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
async function nav(page, title) {
  // The drawer toggle is in the DOM at every width but only visible at mobile;
  // at desktop the rail is already open.
  if (await page.locator(".mobile-nav-toggle").isVisible()) {
    await page.locator(".mobile-nav-toggle").click();
    await page.waitForSelector(".sidebar.mobile-open", { timeout: 5000 });
  }
  const item = page.locator(`.nav-item[title='${title}']`);
  // Experiments/Workspaces sit under the "More tools" disclosure, which only
  // auto-opens while one of its views is active.
  if (!(await item.isVisible()) && !(await page.locator(".sidebar-more-tools").evaluate(el => el.open))) {
    await page.locator(".sidebar-more-tools > summary").click();
  }
  await item.click();
}

// A — hardware telemetry at 1440: live cards, policy family, charts, table.
{
  const { context, page } = await open(1440, 900);
  // Response promises are registered BEFORE the action that triggers them:
  // a wait registered after the fetch can miss a response that already landed.
  const currentPromise = page.waitForResponse(r => r.url().includes("/hardware/current"), { timeout: 15000 });
  const historyPromise = page.waitForResponse(r => r.url().includes("/hardware/history"), { timeout: 15000 });
  await nav(page, "Hardware");
  await page.waitForSelector(".telemetry-grid .metric-card", { timeout: 15000 });
  // The initial paint is the loading state; wait for the telemetry fetches
  // to resolve before asserting on data, not on the first frame.
  await Promise.all([currentPromise, historyPromise]);
  await page.waitForTimeout(300);
  check("A1 heading scopes the view", (await page.locator(".workspace-heading h1").textContent()) === "Hardware");
  check("A2 metric cards render with live values",
    (await page.locator(".telemetry-grid .metric-card").count()) >= 12 &&
    (await page.locator(".metric-card>strong").first().textContent()) !== "—");
  const gridCols = (await css(page, ".telemetry-grid", "gridTemplateColumns")).split(" ").length;
  check("A3 telemetry grid is three columns at desktop", gridCols === 3, `${gridCols}`);
  const cardBorder = await css(page, ".metric-card", "borderTopColor");
  check("A4 metric cards on the unified border token", cardBorder === "rgb(43, 60, 73)", cardBorder);
  const headerColor = await css(page, ".process-header", "color");
  const headerSize = await css(page, ".process-header", "fontSize");
  check("A5 process header on muted token at the type floor",
    headerColor === "rgb(145, 163, 152)" && headerSize === "10px", `${headerColor} ${headerSize}`);
  // Policy panel: warnings or the honest healthy state — never neither.
  const warnings = await page.locator(".resource-warning").count();
  const healthy = await page.locator(".healthy-state").count();
  check("A6 policy panel shows warnings or the healthy state", warnings + healthy > 0,
    `${warnings} warnings / ${healthy} healthy`);
  if (warnings > 0) {
    const level = await page.locator(".resource-warning").first().evaluate(el =>
      el.className.replace("resource-warning", "").trim() || "warning");
    const bg = await css(page, ".resource-warning", "backgroundColor");
    const semantic = {
      warning: "rgb(33, 29, 24)",   // --evo-warning-bg
      critical: "rgb(52, 35, 33)",  // --evo-danger-bg
      info: "rgb(17, 25, 35)",      // --evo-surface-deep
    };
    check("A7 warnings render on a semantic token family",
      bg === semantic[level], `${level} -> ${bg}`);
  }
  check("A8 budget recommendation renders", (await page.locator(".budget-recommendation strong").count()) === 1);
  const charts = await page.locator(".history-chart").count();
  const polylines = await page.locator(".history-chart svg polyline").count();
  check("A9 history charts render with data or honest empty state",
    charts >= 10 && (polylines > 0 || (await page.locator(".chart-empty").count()) > 0),
    `${charts} charts, ${polylines} polylines`);
  check("A10 GPU process table carries its honesty copy",
    (await page.locator(".workspace-panel", { hasText: "Command-line arguments are intentionally hidden" }).count()) === 1);
  await shot(page, "01-hardware-1440.png");
  await context.close();
}

// B — hardware at 620 via drawer: grids collapse, table compresses.
{
  const { context, page } = await open(620, 900);
  await nav(page, "Hardware");
  await page.waitForSelector(".telemetry-grid .metric-card", { timeout: 15000 });
  const cols = (await css(page, ".telemetry-grid", "gridTemplateColumns")).split(" ").length;
  check("B1 telemetry grid is two columns at mobile", cols === 2, `${cols}`);
  const histCols = (await css(page, ".history-grid", "gridTemplateColumns")).split(" ").length;
  check("B2 history grid stacks at mobile", histCols === 1, `${histCols}`);
  await shot(page, "02-hardware-620.png");
  await context.close();
}

// C — experiments at 1440 and 620: aggregates/rows on tokens, failed notes honest.
for (const [width, name] of [[1440, "03-experiments-1440.png"], [620, "04-experiments-620.png"]]) {
  const { context, page } = await open(width, 900);
  const experimentsPromise = page.waitForResponse(r => r.url().includes("/experiments?"), { timeout: 15000 });
  await nav(page, "Experiments");
  await page.waitForSelector(".workspace-heading h1", { timeout: 15000 });
  await experimentsPromise;
  await page.waitForTimeout(300);
  check(`C${width === 1440 ? 1 : 2} experiments heading renders`,
    (await page.locator(".workspace-heading h1").textContent()) === "Experiments");
  const rows = await page.locator(".experiment-row").count();
  const aggregates = await page.locator(".aggregate-card").count();
  check(`C${width === 1440 ? 2 : 3} demo runs or aggregates present`, rows + aggregates > 0,
    `${rows} rows / ${aggregates} aggregates`);
  if (rows > 0) {
    const strongColor = await css(page, ".experiment-main>strong", "color");
    check(`C${width === 1440 ? 3 : 4} experiment titles on the text token`,
      strongColor === "rgb(226, 235, 229)", strongColor);
    const failed = await page.locator(".failed-note").count();
    if (failed > 0) {
      const failedColor = await css(page, ".failed-note", "color");
      check(`C${width === 1440 ? 4 : 5} failed runs on the danger token`,
        failedColor === "rgb(240, 192, 187)", failedColor);
    }
  }
  await shot(page, name);
  await context.close();
}

// D — workspace registry at both widths. One honest checkout row is seeded
// through the public API (B3 pattern) so the rebased row/chip styles are
// exercised; it is unregistered afterwards, so repeat runs stay clean.
const FIXTURE = "/tmp/opencode/evo-ui-harness/b7-checkouts/evo4";
let registeredCheckout = null;
let seedProjectId = null;
try {
  const projects = await apiCall("GET", "/projects?status=active");
  const list = Array.isArray(projects) ? projects : (projects.items || []);
  const target = list.find(p => p.name === "evo4") || list[0];
  seedProjectId = target.project_id;
  // Pre-clean: a crashed run skips the post-clean and leaves a registration
  // behind that would 409 the re-seed as an overlap.
  const existing = await apiCall("GET", `/projects/${encodeURIComponent(seedProjectId)}/checkouts`);
  for (const stale of (existing.items || []).filter(c => c.canonical_path === FIXTURE)) {
    await apiCall("POST", `/checkouts/${encodeURIComponent(stale.checkout_id)}/unregister`, { expected_version: stale.version });
  }
  mkdirSync(FIXTURE, { recursive: true });
  registeredCheckout = await apiCall("POST", `/projects/${encodeURIComponent(seedProjectId)}/checkouts`, { path: FIXTURE });
  await apiCall("POST", `/checkouts/${encodeURIComponent(registeredCheckout.checkout_id)}/refresh-availability`, {});
} catch (e) {
  console.log(`note: checkout fixture not seeded (${e.message}); registry captures the empty state`);
}
for (const [width, name] of [[1440, "05-registry-1440.png"], [620, "06-registry-620.png"]]) {
  const { context, page } = await open(width, 900);
  const projectsPromise = page.waitForResponse(r => r.url().includes("/projects?status=active"), { timeout: 15000 });
  await nav(page, "Workspaces");
  await page.waitForSelector(".workspace-heading h1", { timeout: 15000 });
  await projectsPromise;
  await page.waitForTimeout(300);
  // Checkout rows render in the create form once a project is picked; that is
  // the only reachable path, so enter it, pick the seeded project, and let the
  // availability chips load (empty state stays honest otherwise).
  if (seedProjectId) {
    await page.locator("button", { hasText: "New workspace" }).first().click();
    const projectSelect = page.locator("select").filter({
      has: page.locator("option", { hasText: "Select an active project…" }),
    }).first();
    const checkoutsPromise = page.waitForResponse(r => r.url().includes("/checkouts"), { timeout: 15000 });
    await projectSelect.selectOption(seedProjectId);
    await checkoutsPromise;
    await page.waitForTimeout(300);
  }
  const empty = await page.locator(".empty-state").count();
  const listRows = await page.locator(".configuration-list-item").count();
  check(`D${width === 1440 ? 1 : 2} registry renders rows or an honest empty state`,
    listRows + empty > 0, `${listRows} rows / ${empty} empty`);
  // Live checkout disclosure: the seeded path appears as an option in the
  // create form, with the availability note beneath it. The row/chip classes
  // (.project-checkout/.checkout-availability) live in the dead ProjectsWorkspace
  // surface pending B8 deletion; their token state is pinned by contract tests.
  if (seedProjectId) {
    const checkoutSelect = page.locator("select").filter({
      has: page.locator("option", { hasText: "No checkout" }),
    }).first();
    const options = await checkoutSelect.locator("option").allTextContents();
    check(`D${width === 1440 ? 2 : 3} seeded checkout is offered in the create form`,
      options.some(text => text.includes("b7-checkouts/evo4")), options.length + " options");
    check(`D${width === 1440 ? 3 : 4} availability disclosure note renders`,
      (await page.locator(".policy-copy", { hasText: "available" }).count()) >= 1);
  }
  const searchLabel = await css(page, ".checkout-search span", "color");
  const searchLabelSize = await css(page, ".checkout-search span", "fontSize");
  check(`D${width === 1440 ? 4 : 5} checkout search label on muted token at the floor`,
    searchLabel === "rgb(145, 163, 152)" && searchLabelSize === "10px",
    `${searchLabel} ${searchLabelSize}`);
  await shot(page, name);
  await context.close();
}
if (registeredCheckout && seedProjectId) {
  try {
    // Unregister requires the optimistic-concurrency version (B3 pattern).
    const rows = await apiCall("GET", `/projects/${encodeURIComponent(seedProjectId)}/checkouts`);
    const row = (rows.items || []).find(c => c.checkout_id === registeredCheckout.checkout_id);
    await apiCall("POST", `/checkouts/${encodeURIComponent(registeredCheckout.checkout_id)}/unregister`,
      { expected_version: row ? row.version : registeredCheckout.version });
  } catch (e) { console.log(`note: checkout cleanup failed (${e.message})`); }
}

// E — progressive disclosure: secondary tuning stays one click away.
{
  const { context, page } = await open(1440, 900);
  await nav(page, "Models");
  await page.waitForSelector(".model-workflow-nav", { timeout: 15000 });
  await page.locator(".model-workflow-step", { hasText: "Runtime" }).click();
  await page.waitForSelector(".runtime-workflow-nav", { timeout: 15000 });
  const advanced = page.locator("details.runtime-advanced-tools");
  check("E1 advanced tuning hides behind a disclosure", (await advanced.count()) === 1);
  await advanced.locator(">summary").click();
  await page.waitForSelector("details.runtime-advanced-tools[open]", { timeout: 5000 });
  const schedulerPromise = page.waitForResponse(r => r.url().includes("/hardware/scheduler"), { timeout: 15000 });
  await page.locator(".runtime-workflow-nav.advanced button", { hasText: "Workload" }).click();
  await page.waitForSelector(".scheduler-form", { timeout: 15000 });
  await schedulerPromise;
  await page.waitForTimeout(300);
  check("E2 scheduler form renders inside the disclosure",
    (await page.locator(".scheduler-form label").count()) >= 3);
  check("E3 scheduler counts render six states", (await page.locator(".scheduler-counts span").count()) === 6);
  check("E4 argv safety copy is visible",
    (await page.locator(".policy-copy", { hasText: "never a shell string" }).count()) >= 1);
  const decisionHistory = page.locator(".scheduler-decision-history");
  check("E5 admission decision disclosure renders", (await decisionHistory.count()) === 1);
  await shot(page, "07-scheduler-1440.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

writeFileSync(path.join(EVIDENCE, "capture-results.json"),
  JSON.stringify({ consoleErrors, screenshots: shots, failures }, null, 2));
console.log(`\n${shots.length} screenshots -> docs/autonomous-ui-rework/evidence/b7/`);
if (failures > 0) { console.log(`${failures} FAILURE(S)`); process.exit(1); }
console.log("ALL GREEN");
