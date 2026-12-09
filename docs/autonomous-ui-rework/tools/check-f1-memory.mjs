/**
 * F1 three-level memory explorer acceptance check — real-DOM assertions
 * against the live harness.
 * Prereqs: backend :8766 (worktree source, restarted after the tags API
 * change), vite dev :5173 pointed at it, Playwright resolvable via
 * NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Fixture handling (idempotent, harness store only): archives any previous
 * ACTIVE "F1 explorer fixture" records before seeding this run's fixtures;
 * archived fixtures accumulate honestly in the harness store.
 * Journeys: universe collections + counts vs API -> collection tag groups
 * -> search filtering -> status views -> record inspector metadata ->
 * level navigation + focus. Screenshots land in
 * docs/autonomous-ui-rework/evidence/f1/.
 * Exit 0 = all green, 1 = failures listed, 2 = harness unreachable.
 */
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { mkdirSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

const UI = process.env.EVO_UI_BASE || "http://127.0.0.1:5173";
const API = process.env.EVO_API_BASE || "http://127.0.0.1:8766/api/v1";
const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, "..", "..", "..");
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "f1");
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
for (const status of ["active", "archived"]) {
  const rows = await api("GET", `/memories?status=${status}&limit=200`);
  for (const row of rows.filter(item => item.content.startsWith("F1 explorer fixture"))) {
    if (status === "active") await api("POST", `/memories/${encodeURIComponent(row.id)}/archive`);
  }
}
// Archived fixtures accumulate across runs by design; a per-run token keeps
// this run's assertions unambiguous while the reset below still archives any
// previous ACTIVE fixtures.
const RUN = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "") +
  Math.random().toString(36).slice(2, 6);
const REC_A = `F1 explorer fixture ${RUN}: alpha build note with tags.`;
const REC_B = `F1 explorer fixture ${RUN}: untagged engineering note.`;
const REC_C = `F1 explorer fixture ${RUN}: archived note.`;
const REC_D = `F1 explorer fixture ${RUN}: general orientation note.`;
const createdA = await api("POST", "/memories", { content: REC_A, category: "engineering", tags: ["build", "ci"], source: "user", confidence: 1 });
await api("POST", "/memories", { content: REC_B, category: "engineering", source: "user", confidence: 1 });
const createdC = await api("POST", "/memories", { content: REC_C, category: "engineering", source: "user", confidence: 1 });
await api("POST", `/memories/${encodeURIComponent(createdC.id)}/archive`);
await api("POST", "/memories", { content: REC_D, category: "general", tags: ["orientation"], source: "user", confidence: 1 });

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

// A — universe level (1440).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Memory']").click();
  // M1 coordination: the plotted graph is now the default Memory surface;
  // the accepted list-explorer journey switches to List first.
  await page.locator('.mem-view-toggle button:has-text("List")').click();
  await page.waitForSelector(".workspace-heading h1", { timeout: 15000 });
  check("A1 heading scopes the view", (await page.locator(".workspace-heading h1").textContent()) === "Memory");
  check("A2 universe is the current level",
    (await page.locator(".mem-level-nav button", { hasText: "Universe" }).getAttribute("aria-current")) === "page");
  check("A3 scope context is stated", (await page.locator(".mem-scope-note").count()) === 1);

  // collection counts must agree with the API (global scope; guard the 200 cap)
  const activeRows = await api("GET", "/memories?status=active&limit=200");
  const engineeringActive = activeRows.filter(row => row.category === "engineering").length;
  const capSafe = activeRows.length < 200;
  const card = page.locator(".mem-collection-card", { hasText: "engineering" });
  await card.waitFor({ timeout: 15000 });
  const cardCount = parseInt((await card.locator(".mem-collection-count").textContent()), 10);
  check("A4 engineering collection count matches the API",
    !capSafe || cardCount === engineeringActive, `ui=${cardCount} api=${engineeringActive} capSafe=${capSafe}`);
  check("A5 collection cards carry high-level signals",
    (await card.locator(".mem-collection-meta").count()) >= 1);
  await shot(page, "01-universe-1440.png");

  // B — collection level: tag groups, search, status views.
  await card.click();
  await page.waitForFunction(() => document.activeElement?.tagName === "H2", null, { timeout: 15000 });
  check("B1 focus moves to the collection heading", true);
  const collectionList = page.locator('section[aria-label="Collection engineering"] .record-list');
  const buildGroup = page.locator(".mem-tag-group", { has: page.locator(".mem-tag-header", { hasText: "build" }) });
  await buildGroup.waitFor({ timeout: 15000 });
  check("B2 tagged record groups under its tag", (await buildGroup.textContent()).includes(REC_A));
  const ciGroup = page.locator(".mem-tag-group", { has: page.locator(".mem-tag-header", { hasText: "ci" }) });
  check("B3 multi-tag record also groups under its second tag", (await ciGroup.textContent()).includes(REC_A));
  const noTagGroup = page.locator(".mem-tag-group", { has: page.locator(".mem-tag-header", { hasText: "(no tags)" }) });
  check("B4 untagged record groups honestly", (await noTagGroup.textContent()).includes(REC_B));
  check("B5 other collections are not mixed in", !(await collectionList.textContent()).includes(REC_D));
  check("B6 archived records are out of the active view", !(await collectionList.textContent()).includes(REC_C));
  await shot(page, "02-collection-tags-1440.png");

  // search filters the displayed results (server-side q)
  const search = page.locator('input[aria-label="Search memories"]');
  await search.fill("untagged engineering");
  await page.waitForFunction(
    (needle) => !document.querySelector('section[aria-label="Collection engineering"] .record-list')?.textContent?.includes(needle),
    REC_A, { timeout: 15000 });
  check("B7 search narrows the collection", (await collectionList.textContent()).includes(REC_B));
  await search.fill("");
  await page.waitForFunction(
    (needle) => document.querySelector('section[aria-label="Collection engineering"] .record-list')?.textContent?.includes(needle),
    REC_A, { timeout: 15000 });
  check("B8 clearing the search restores the collection", true);

  // status view switch
  await page.locator(".memory-filters select").selectOption("archived");
  const archivedCard = page.locator(".record-card", { hasText: REC_C });
  await archivedCard.waitFor({ timeout: 15000 });
  check("B9 archived status view shows the archived fixture", true);
  await page.locator(".memory-filters select").selectOption("active");
  await page.waitForFunction(
    (needle) => !document.querySelector('section[aria-label="Collection engineering"] .record-list')?.textContent?.includes(needle),
    REC_C, { timeout: 15000 });
  check("B10 returning to active hides it again", true);

  // C — record inspector (level 3).
  await buildGroup.locator("button", { hasText: "Inspect" }).first().click();
  const detail = page.locator(".mem-detail");
  await detail.waitFor({ timeout: 15000 });
  check("C1 inspector shows the full content", (await detail.locator(".mem-detail-content").textContent()).includes(REC_A));
  const gridValue = async (label) =>
    (await detail.locator(".mem-detail-grid > div", { hasText: label }).locator("dd").first().textContent())?.trim();
  check("C2 category is shown", (await gridValue("Category")) === "engineering");
  check("C3 tags are shown", (await gridValue("Tags")) === "build, ci");
  check("C4 source is shown", (await gridValue("Source")) === "user");
  check("C5 status is shown", (await gridValue("Status")) === "active");
  check("C6 confidence is shown", (await gridValue("Confidence")) === "100%");
  check("C7 the no-in-place-edit limitation is stated",
    (await detail.textContent()).includes("In-place editing is not supported"));
  await shot(page, "03-record-detail-1440.png");

  // back path + breadcrumb navigation
  await detail.locator(".panel-toolbar button", { hasText: "←" }).click();
  await page.waitForSelector(".mem-tag-group", { timeout: 15000 });
  check("C8 back returns to the collection", (await page.locator(".mem-level-nav button", { hasText: "engineering" }).getAttribute("aria-current")) === "page");
  await page.locator(".mem-level-nav button", { hasText: "Universe" }).click();
  await page.waitForSelector(".mem-collections", { timeout: 15000 });
  // M1 coordination: exact-name match — archived fixtures from other checks
  // accumulate honestly in the harness store, and a substring "general" would
  // also match their category names (e.g. "M1 general <run>").
  const generalCard = page.locator(".mem-collection-card")
    .filter({ has: page.locator(".mem-collection-name", { hasText: /^general$/ }) });
  check("C9 universe lists the other collection too", (await generalCard.count()) === 1);
  await context.close();
}

// D — mobile 620: collections stack, level nav wraps.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Memory']").click();
  // M1 coordination: the plotted graph is now the default Memory surface;
  // the accepted list-explorer journey switches to List first.
  await page.locator('.mem-view-toggle button:has-text("List")').click();
  await page.waitForSelector(".mem-collections", { timeout: 15000 });
  const columns = await page.locator(".mem-collections").evaluate(el => getComputedStyle(el).gridTemplateColumns);
  check("D1 collections stack at mobile", columns.split(" ").length === 1, columns);
  await shot(page, "04-universe-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

console.log(`\n${shots.length} screenshots -> ${path.relative(repo, EVIDENCE)}/`);
if (failures > 0) { console.log(`${failures} FAILURES`); process.exit(1); }
console.log("ALL GREEN");
