/**
 * M1 memory-graph acceptance check — real-DOM assertions against the live
 * harness. Prereqs: backend :8766, vite dev :5173, Playwright via
 * NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Seeds five honest fixtures through the public API (one supersession
 * lineage pair, one untagged memory, two categories), then walks the graph:
 *   G1 graph is the default Memory surface (list nav hidden)
 *   G2 far zoom: two category bubbles, no subject nodes yet
 *   G3 zoom in once: subject/tag bubbles appear (incl. Unsorted)
 *   G4 zoom in again: record bubbles + lineage ghost + edge appear
 *   G5 click a record bubble -> side panel shows real content/provenance
 *   G6 click a category bubble -> panel shows the aggregate count
 *   G7 wheel zoom changes the camera (data-zoom)
 *   G8 Graph/List toggle: list explorer intact, graph returns
 *   Z1 zero console/page errors
 * Fixtures are archived in a finally block (b6 precedent): the app the user
 * sees stays clean; the superseded prior record remains as history.
 * Screenshots land in docs/autonomous-ui-rework/evidence/m1/.
 * Exit 0 = all green, 1 = failures, 2 = harness unreachable.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "m1");
mkdirSync(EVIDENCE, { recursive: true });

const api = async (method, url, body) => {
  const response = await fetch(API + url, {
    method, headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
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

const health = await api("GET", "/health").catch(() => null);
if (!health) { console.error("harness unreachable"); process.exit(2); }

const RUN = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
// Fixture-unique categories keep the aggregate assertions exact even when
// residue from other check runs shares the database (superset semantics
// elsewhere: the check must be honest about any DB state).
const CAT_HW = `M1 hardware ${RUN}`;
const CAT_GEN = `M1 general ${RUN}`;
const CONTENT = {
  A: `M1 fixture gpu driver note alpha ${RUN}`,
  B: `M1 fixture gpu driver note beta corrected ${RUN}`,
  C: `M1 fixture display calibration note ${RUN}`,
  D: `M1 fixture untagged general note ${RUN}`,
  E: `M1 fixture ui preference note ${RUN}`,
};
const seeded = [];
const consoleErrors = [];
const shots = [];
const browser = await chromium.launch();

try {
  // ---- seed ----
  const a = await api("POST", "/memories", { content: CONTENT.A, category: CAT_HW, tags: ["gpu"], source: "user" });
  seeded.push(a.id);
  await api("POST", `/memories/${encodeURIComponent(a.id)}/supersede`, { content: CONTENT.B, reason: "M1 lineage fixture" });
  const c = await api("POST", "/memories", { content: CONTENT.C, category: CAT_HW, tags: ["display"], source: "user" });
  seeded.push(c.id);
  const d = await api("POST", "/memories", { content: CONTENT.D, category: CAT_GEN, source: "user" });
  seeded.push(d.id);
  const e = await api("POST", "/memories", { content: CONTENT.E, category: CAT_GEN, tags: ["ui"], source: "user" });
  seeded.push(e.id);
  const activeRows = await api("GET", "/memories?status=active&limit=200");
  const byContent = Object.fromEntries(activeRows.map(m => [m.content, m]));
  const b = Object.values(byContent).find(m => m.supersedes_memory_id === a.id);
  if (b) seeded.push(b.id); // the supersede replacement is seeded too — clean it up
  if (!b) throw new Error("supersession lineage fixture did not materialize");

  // ---- G1: graph is the default surface ----
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  page.on("console", m => { if (m.type() === "error") consoleErrors.push(`console: ${m.text()}`); });
  page.on("pageerror", e => consoleErrors.push(`pageerror: ${e.message}`));
  await page.goto(UI, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".sidebar .nav-item", { timeout: 15000, state: "attached" });
  await page.locator('[aria-label="Memory"]').click();
  const canvas = page.locator("svg.memory-graph-canvas");
  await canvas.waitFor({ timeout: 15000, state: "attached" });
  check("G1 graph is the default Memory surface", (await page.locator(".mem-level-nav").count()) === 0);
  const shot = async name => { await page.screenshot({ path: path.join(EVIDENCE, name) }); shots.push(name); };

  // ---- G2: far zoom shows the seeded categories ----
  await page.waitForSelector(`.memory-graph-node[data-category="${CAT_HW}"]`, { timeout: 15000, state: "attached" });
  check("G2 far zoom plots one bubble per seeded category",
    (await page.locator(`.memory-graph-node[data-category="${CAT_HW}"]`).count()) === 1
    && (await page.locator(`.memory-graph-node[data-category="${CAT_GEN}"]`).count()) === 1);
  const hardwareLabel = await page.locator(`.memory-graph-node[data-category="${CAT_HW}"] text`).textContent();
  check("G2 category bubbles carry real labels", /M1 hardware/.test(hardwareLabel || ""), hardwareLabel);
  check("G2 no subject nodes before the zoom threshold", (await page.locator(".memory-graph-node[data-tag]").count()) === 0);
  await shot("01-far-categories-1440.png");

  // ---- G3: one zoom step reveals subjects ----
  await page.locator('button[aria-label="Zoom in"]').click();
  await page.waitForSelector(".memory-graph-node[data-tag]", { timeout: 15000, state: "attached" });
  const tagNodes = await page.locator(".memory-graph-node[data-tag]").evaluateAll(els => els.map(el => el.getAttribute("data-tag")));
  check("G3 subjects appear at the first zoom level",
    ["gpu", "display", "ui", "Unsorted"].every(t => tagNodes.includes(t)), tagNodes.join(","));
  check("G3 records still hidden below their threshold", (await page.locator(".memory-graph-node[data-memory]").count()) === 0);
  // Let the subject fade-in settle so the evidence shows plotted bubbles.
  await page.waitForTimeout(400);
  await shot("02-subjects-1440.png");

  // ---- G4: second step reveals records + lineage ----
  await page.locator('button[aria-label="Zoom in"]').click();
  await page.waitForSelector(".memory-graph-node[data-memory]", { timeout: 15000, state: "attached" });
  const memoryNodes = await page.locator(".memory-graph-node[data-memory]").evaluateAll(els => els.map(el => el.getAttribute("data-memory")));
  const seededActive = [b.id, c.id, d.id, e.id];
  check("G4 record bubbles plot the seeded active set", seededActive.every(id => memoryNodes.includes(id)),
    `${memoryNodes.length} nodes plotted (superset — residue tolerated)`);
  check("G4 lineage prior outside the set renders a ghost", (await page.locator(".memory-graph-ghost").count()) >= 1);
  check("G4 supersedes lineage draws a real edge", (await page.locator(".memory-graph-edge").count()) >= 1);
  // Let the node fade-in animation settle so the evidence screenshot shows
  // the plotted records, not a mid-fade frame.
  await page.waitForTimeout(400);
  await shot("03-records-lineage-1440.png");

  // ---- G5: drill in with double-clicks, then click a record bubble ----
  await page.locator('button[aria-label="Reset view"]').click();
  await page.waitForTimeout(250);
  await page.locator(`.memory-graph-node[data-category="${CAT_HW}"]`).dblclick();
  await page.waitForSelector('.memory-graph-node[data-tag="display"]', { timeout: 15000, state: "attached" });
  await page.locator('.memory-graph-node[data-tag="display"]').dblclick();
  await page.waitForTimeout(350);
  await page.locator(`.memory-graph-node[data-memory="${c.id}"]`).click();
  const panel = page.locator(".memory-graph-panel");
  await panel.waitFor({ timeout: 15000, state: "attached" });
  const panelText = await panel.textContent();
  check("G5 panel reveals the real record content", panelText.includes(CONTENT.C), panelText.slice(0, 80));
  check("G5 panel carries provenance", /hardware/.test(panelText) && /display/.test(panelText));
  await shot("04-panel-record-1440.png");

  // ---- G6: click a category bubble -> aggregate (exact: unique category) ----
  await page.locator('button[aria-label="Reset view"]').click();
  await page.waitForTimeout(250);
  await page.locator(`.memory-graph-node[data-category="${CAT_HW}"] text`).click();
  await page.waitForTimeout(250);
  const catPanel = await page.locator(".memory-graph-panel").textContent();
  check("G6 category panel shows the honest aggregate", /2 active records/.test(catPanel || ""), (catPanel || "").slice(0, 90));
  await shot("05-panel-category-1440.png");

  // ---- G7: wheel zoom moves the camera ----
  const zoomBefore = await canvas.getAttribute("data-zoom");
  await page.mouse.move(720, 450);
  await page.mouse.wheel(0, -240);
  await page.waitForTimeout(200);
  const zoomAfter = await canvas.getAttribute("data-zoom");
  check("G7 wheel zoom changes the camera", zoomBefore !== zoomAfter, `${zoomBefore} -> ${zoomAfter}`);

  // ---- G8: list toggle keeps the accepted explorer intact ----
  await page.locator('.mem-view-toggle button:has-text("List")').click();
  await page.waitForSelector(".mem-level-nav", { timeout: 15000, state: "attached" });
  const hwCards = await page.locator(".mem-collection-card", { hasText: CAT_HW }).count();
  const genCards = await page.locator(".mem-collection-card", { hasText: CAT_GEN }).count();
  check("G8 list view intact with real collections", hwCards === 1 && genCards === 1,
    `${hwCards}+${genCards} seeded cards (superset — residue tolerated)`);
  await shot("06-list-toggle-1440.png");
  await page.locator('.mem-view-toggle button:has-text("Graph")').click();
  await canvas.waitFor({ timeout: 15000, state: "attached" });
  check("G8 graph returns from the toggle", true);
  await context.close();
} finally {
  for (const id of seeded) {
    await api("POST", `/memories/${encodeURIComponent(id)}/archive`).catch(() => {});
  }
  await browser.close();
}

check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));
console.log(`\n${shots.length} screenshots -> ${path.relative(repo, EVIDENCE)}/`);
if (failures > 0) { console.log(`${failures} FAILURES`); process.exit(1); }
console.log("ALL GREEN");