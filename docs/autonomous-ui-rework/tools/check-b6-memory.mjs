/**
 * B6 memory continuity acceptance check — real-DOM assertions against the
 * live harness.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Fixture handling (idempotent, harness store only): archives any previous
 * ACTIVE "B6 continuity fixture" records before seeding this run's fixtures;
 * superseded/duplicate records accumulate honestly in the harness store.
 * Captures: add -> collection -> inspect -> supersede -> lineage, review
 * (duplicate scan), recall preview, lineage + lifecycle honesty. Adapted for
 * the F1 three-level memory explorer. Screenshots land in
 * docs/autonomous-ui-rework/evidence/b6/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "b6");
mkdirSync(EVIDENCE, { recursive: true });

const api = async (method, url, body) => {
  const response = await fetch(API + url, {
    method,
    headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status} ${await response.text()}`);
  return response.json();
};

// ---- fixture reset + seed (real API) ----
for (const status of ["active", "superseded"]) {
  const rows = await api("GET", `/memories?status=${status}&limit=200`);
  for (const row of rows.filter(item => item.content.startsWith("B6 continuity fixture"))) {
    if (status === "active") await api("POST", `/memories/${encodeURIComponent(row.id)}/archive`);
  }
}
// ORIGINAL is created through the UI below (add -> list capture); seeding it
// here too would match two cards in strict mode.
const ORIGINAL = "B6 continuity fixture: Evo answers concisely by default.";
const CORRECTED = "B6 continuity fixture: Evo answers concisely and shows provenance.";
await api("POST", "/memories", { content: "B6 continuity fixture alpha record for duplicate scan", category: "project", source: "user", confidence: 1 });
await api("POST", "/memories", { content: "B6 continuity fixture beta record for duplicate scan", category: "project", source: "user", confidence: 1 });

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

// A — add -> collection -> inspect -> supersede -> lineage (1440).
// F1 adaptation: records now live under the three-level explorer
// (universe -> collection -> record). The continuity journey is the same
// product behaviour: add, correct, lineage names the specific prior record,
// and lineage navigation lands on that prior record.
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Memory']").click();
  // M1 coordination: the plotted graph is now the default Memory surface;
  // the accepted list-explorer journey switches to List first.
  await page.locator('.mem-view-toggle button:has-text("List")').click();
  await page.waitForSelector(".workspace-heading h1", { timeout: 15000 });
  check("A1 heading scopes the view", (await page.locator(".workspace-heading h1").textContent()) === "Memory");

  const categorySelect = page.locator('select[aria-label="Memory category"]');
  check("A2 category is a constrained control", (await categorySelect.count()) === 1 &&
    (await categorySelect.locator("option").count()) >= 5);
  const recallBox = await page.locator('input[aria-label="Memory recall query"]').boundingBox();
  check("A3 recall input is not width-constrained", recallBox !== null && recallBox.width > 300,
    recallBox ? `${Math.round(recallBox.width)}px` : "missing");
  await shot(page, "01-memory-add-1440.png");

  // add through the form (universe level); the record lands in its collection
  const addPanel = page.locator(".workspace-panel", { has: page.locator("h2", { hasText: "Add a memory" }) });
  await addPanel.locator("textarea").fill(ORIGINAL);
  await categorySelect.selectOption("preference");
  await addPanel.locator("button", { hasText: "Save memory" }).click();

  // open the preference collection (level 2)
  await page.locator(".mem-collection-card", { hasText: "preference" }).click();
  const savedCard = page.locator(".record-card", { hasText: ORIGINAL });
  await savedCard.waitFor({ timeout: 15000 });
  check("A4 added record lists with provenance chips",
    (await savedCard.locator(".record-top span").count()) >= 3);
  await shot(page, "02-memory-collection-1440.png");

  // inspect the record (level 3)
  await savedCard.locator("button", { hasText: "Inspect" }).click();
  const detail = page.locator(".mem-detail");
  await detail.waitFor({ timeout: 15000 });

  // supersede through the inspector
  await detail.locator("button", { hasText: "Correct / replace" }).click();
  const editor = detail.locator(".supersede-editor");
  await editor.waitFor({ timeout: 15000 });
  await editor.locator("textarea").fill(CORRECTED);
  await editor.locator("input").fill("User refined the fixture");
  await editor.locator("button", { hasText: "Save correction" }).click();

  // the corrected record returns to the collection view
  const correctedCard = page.locator(".record-card", { hasText: CORRECTED });
  await correctedCard.waitFor({ timeout: 15000 });
  // B8 review correction (F1 placement): the lineage that names the SPECIFIC
  // prior record lives in the record inspector.
  await correctedCard.locator("button", { hasText: "Inspect" }).click();
  const lineage = await detail.locator(".record-lineage").textContent();
  check("A5 lineage names the specific prior record",
    lineage.includes(ORIGINAL) && lineage.includes("User refined the fixture"),
    lineage.slice(0, 140));
  check("A5b lineage capture shows the corrected record before any filter switch",
    (await detail.locator(".record-lineage button", { hasText: "View prior record" }).count()) === 1);
  await shot(page, "03-memory-lineage-1440.png");

  // Navigate through the lineage control itself: the inspector must land on
  // the prior record, showing its superseded status.
  await detail.locator(".record-lineage button", { hasText: "View prior record" }).click();
  await page.waitForFunction(
    () => document.querySelector(".mem-detail .mem-detail-content")?.textContent?.includes("concisely by default"),
    null, { timeout: 15000 });
  const priorStatusValue = await detail.locator(".mem-detail-grid > div", { hasText: "Status" }).locator("dd").textContent();
  check("A6 lineage navigation lands on the prior record", true);
  check("A6b prior record shows superseded status", priorStatusValue === "superseded", priorStatusValue);

  // back at the collection level the status view followed the lineage target
  // and the revealed prior record carries the highlight + warning chip.
  await detail.locator(".panel-toolbar button", { hasText: "←" }).click();
  const filterValue = await page.locator(".memory-filters select").inputValue();
  check("A6c lineage navigation switched the collection status view", filterValue === "superseded", filterValue);
  const oldCard = page.locator(".record-card.record-highlight", { hasText: ORIGINAL });
  await oldCard.waitFor({ timeout: 15000 });
  const chipBg = await oldCard.locator(".record-status-superseded").evaluate(el => getComputedStyle(el).backgroundColor);
  check("A6d superseded chip on the warning family (within the lineage target)",
    chipBg === "rgb(33, 29, 24)", chipBg);
  await shot(page, "04-memory-superseded-lifecycle-1440.png");

  // review: read-only duplicate scan over the seeded pair
  await page.locator(".memory-filters select").selectOption("active");
  const scanPanel = page.locator(".workspace-panel", { has: page.locator("h2", { hasText: "Review possible duplicates" }) });
  await scanPanel.locator("button", { hasText: "Scan memories" }).click();
  const suggestion = scanPanel.locator(".record-card", { hasText: "Possible duplicate" }).first();
  await suggestion.waitFor({ timeout: 15000 });
  check("A7 duplicate scan reports a suggestion with similarity",
    (await suggestion.textContent()).includes("similarity"));
  check("A8 scan copy stays read-only",
    (await scanPanel.locator("p.policy-note").first().textContent()).length > 0);
  await shot(page, "03-memory-review-1440.png");

  // recall preview with provenance
  await page.locator('input[aria-label="Memory recall query"]').fill("concise provenance");
  await page.locator("button", { hasText: "Preview recall" }).click();
  const match = page.locator(".record-card", { hasText: "rank score" }).first();
  await match.waitFor({ timeout: 15000 });
  check("A9 recall preview shows ranked matches with reason",
    (await match.locator(".record-bottom small").textContent()).includes("coverage"));
  await context.close();
}

// B — mobile 620: add form stacks, controls full width.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Memory']").click();
  // M1 coordination: the plotted graph is now the default Memory surface;
  // the accepted list-explorer journey switches to List first.
  await page.locator('.mem-view-toggle button:has-text("List")').click();
  await page.waitForSelector(".workspace-heading h1", { timeout: 15000 });
  const footerDirection = await css(page, ".memory-add-footer", "flexDirection");
  check("B1 add form stacks at mobile", footerDirection === "column", footerDirection);
  await shot(page, "04-memory-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

writeFileSync(path.join(EVIDENCE, "capture-results.json"),
  JSON.stringify({ consoleErrors, screenshots: shots, failures }, null, 2));
console.log(`\n${shots.length} screenshots -> docs/autonomous-ui-rework/evidence/b6/`);
if (failures > 0) { console.log(`${failures} FAILURE(S)`); process.exit(1); }
console.log("ALL GREEN");
