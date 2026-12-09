/**
 * F4 settings-coherence acceptance check — real-DOM assertions against the
 * live harness.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Scope (frontend-only slice over the real settings registry; no backend
 * change, no UI-only controls):
 *  - basic/advanced views split the real settings; every setting stays reachable.
 *  - search filters by label/description/category/key; honest empty state.
 *  - per-row origin honesty: a Default vs Changed chip and a restart note,
 *    both derived from the real revision / requires_restart fields.
 *  - a real override journey: change Response temperature through the UI and
 *    watch the chip flip Default -> Changed and the revision bump, then restore.
 *
 * The accepted b4 dirty/save/revision/history journey is untouched by this
 * slice and re-run separately. Screenshots land in
 * docs/autonomous-ui-rework/evidence/f4/. Exit 0 = all green, 1 = failures,
 * 2 = harness unreachable.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "f4");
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
const registry = await api("GET", "/settings");
const byKey = Object.fromEntries(registry.items.map(i => [i.key, i]));
const TEMP = byKey["assistant.temperature"];
if (!TEMP) { console.error("fixture setting assistant.temperature missing"); process.exit(2); }

const BASIC_LABELS = ["Response temperature", "Maximum response length", "Assistant instructions"];
const ADVANCED_LABELS = ["Context budget", "Conversation history", "Memories per reply", "History character budget"];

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
async function toSettings(page) {
  await page.locator(".nav-item[title='Settings']").click();
  await page.waitForSelector(".settings-toolbar", { timeout: 15000 });
  await page.waitForSelector(".settings-row, .empty-state", { timeout: 15000 });
}
function rowFor(page, label) {
  return page.locator(".settings-row", { has: page.locator("label", { hasText: label }) });
}

// A — basic/advanced views + search + origin honesty at 1440.
{
  const { context, page } = await open(1440, 900);
  await toSettings(page);

  // default view is Basic
  const basicActive = await page.locator(".settings-view-toggle button", { hasText: "Basic" }).getAttribute("aria-pressed");
  check("A1 basic view is the default", basicActive === "true", String(basicActive));
  for (const label of BASIC_LABELS) {
    check(`A2 basic view shows "${label}"`, (await rowFor(page, label).count()) === 1);
  }
  check("A3 basic view hides advanced context/memory settings",
    (await rowFor(page, "Context budget").count()) === 0);

  // switch to Advanced
  await page.locator(".settings-view-toggle button", { hasText: "Advanced" }).click();
  await page.waitForTimeout(150);
  for (const label of ADVANCED_LABELS) {
    check(`A4 advanced view shows "${label}"`, (await rowFor(page, label).count()) === 1);
  }
  check("A5 advanced view hides basic settings",
    (await rowFor(page, "Response temperature").count()) === 0);
  await shot(page, "01-settings-advanced-1440.png");

  // back to Basic, then search
  await page.locator(".settings-view-toggle button", { hasText: "Basic" }).click();
  await page.waitForTimeout(150);
  const search = page.locator("input[aria-label='Search settings']");
  await search.fill("temperature");
  await page.waitForTimeout(150);
  const matched = await page.locator(".settings-row").count();
  check("A6 search filters to the matching setting", matched === 1, `${matched} rows`);
  check("A7 the filtered row is Response temperature",
    (await rowFor(page, "Response temperature").count()) === 1);

  // honest empty state
  await search.fill("zzz-no-such-setting");
  await page.waitForTimeout(150);
  check("A8 search empty state is honest",
    (await page.locator(".empty-state", { hasText: "No settings match" }).count()) === 1);
  await search.fill("");
  await page.waitForTimeout(150);

  // origin + restart honesty across every basic row
  const origins = await page.locator(".settings-origin").allTextContents();
  check("A9 every row carries an origin chip", origins.length === 3 && origins.every(o => o === "Default" || o === "Changed"),
    origins.join(","));
  const smalls = await page.locator(".settings-copy small").allTextContents();
  check("A10 every row states revision + restart honesty",
    smalls.length === 3 && smalls.every(s => /Revision \d+/.test(s) && s.includes("no restart")),
    smalls[0]);
  // temperature is rev 0 in the fixture -> its chip must read Default
  const tempChip = (await rowFor(page, "Response temperature").locator(".settings-origin").textContent()) || "";
  check("A11 an unmodified setting reads Default", TEMP.revision === 0 ? tempChip === "Default" : tempChip === "Changed",
    `rev ${TEMP.revision} -> ${tempChip}`);
  await shot(page, "02-settings-basic-search-1440.png");
  await context.close();
}

// B — real override journey: change temperature through the UI, watch the
// origin chip flip and the revision bump, then restore.
{
  const { context, page } = await open(1440, 900);
  await toSettings(page);
  const row = rowFor(page, "Response temperature");
  const input = row.locator(".settings-control input[type='number']");
  const original = String(TEMP.value);
  const next = String(Math.min(2, Number(TEMP.value) + 0.05));
  await input.fill(next);
  const save = row.locator("button.quiet-button", { hasText: "Save" });
  check("B1 save enables once the draft is dirty", !(await save.isDisabled()));
  await save.click();
  await page.waitForSelector(".configuration-notice", { timeout: 15000 });
  const smallRow = row.locator(".settings-copy small");
  await smallRow.filter({ hasText: `Revision ${TEMP.revision + 1}` }).waitFor({ timeout: 15000 });
  const chipAfter = (await row.locator(".settings-origin").textContent()) || "";
  const smallAfter = (await smallRow.textContent()) || "";
  check("B2 override flips the origin chip to Changed", chipAfter === "Changed", chipAfter);
  check("B3 override bumps the displayed revision", smallAfter.includes(`Revision ${TEMP.revision + 1}`), smallAfter);
  check("B4 changed row still states no-restart honesty", smallAfter.includes("no restart"));
  await shot(page, "03-settings-overridden-1440.png");
  // restore the original value so the harness registry is left as found
  await input.fill(original);
  await row.locator("button.quiet-button", { hasText: "Save" }).click();
  await smallRow.filter({ hasText: `Revision ${TEMP.revision + 2}` }).waitFor({ timeout: 15000 });
  check("B5 restore creates a new revision (history preserved)",
    ((await smallRow.textContent()) || "").includes(`Revision ${TEMP.revision + 2}`));
  await context.close();
}

// C — mobile 620: toolbar wraps, rows stack.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await toSettings(page);
  const toolbarCols = await page.locator(".settings-toolbar").evaluate(el => getComputedStyle(el).flexWrap);
  check("C1 toolbar wraps at mobile width", toolbarCols === "wrap", toolbarCols);
  await shot(page, "04-settings-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

console.log(`\n${shots.length} screenshots -> ${path.relative(repo, EVIDENCE)}/`);
if (failures > 0) { console.log(`${failures} FAILURES`); process.exit(1); }
console.log("ALL GREEN");