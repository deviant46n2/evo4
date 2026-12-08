/**
 * B4 settings + AI configurations acceptance check — real-DOM assertions
 * against the live harness.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Fixture handling (idempotent, harness store only):
 *  - archives any previous active "B4 fixture config" configurations via the
 *    public PATCH contract (archived rows accumulate honestly in the store);
 *  - settings flow is value-relative: reads the current revision, changes by
 *    a fixed delta, saves, then restores — history grows, nothing resets.
 * Screenshots land in docs/autonomous-ui-rework/evidence/b4/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "b4");
const SETTING_KEY = "assistant.max_tokens";
const CONFIG_NAME = "B4 fixture config";

const api = async (method, url, body) => {
  const response = await fetch(API + url, {
    method,
    headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status} ${await response.text()}`);
  return response.json();
};

// ---- fixture reset (real API) ----
const settingsBefore = await api("GET", "/settings");
if (!settingsBefore?.items) { console.error("harness unreachable: GET /settings"); process.exit(2); }
const settingBefore = settingsBefore.items.find(item => item.key === SETTING_KEY);
if (!settingBefore) { console.error(`fixture setting ${SETTING_KEY} missing`); process.exit(1); }
const revisionBefore = settingBefore.revision;
const valueBefore = Number(settingBefore.value);

const activeConfigs = await api("GET", "/configurations?status=active");
for (const config of activeConfigs.items.filter(item => item.name === CONFIG_NAME)) {
  await api("PATCH", `/configurations/${encodeURIComponent(config.configuration_id)}`, {
    status: "archived", expected_version: config.version,
  });
}

mkdirSync(EVIDENCE, { recursive: true });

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

// A — settings dirty/save states + revision honesty (1440).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Settings']").click();
  const row = page.locator(".settings-row", {
    has: page.locator(`label[for="setting-${SETTING_KEY}"]`),
  });
  await row.locator(".settings-copy small").waitFor({ timeout: 15000 });
  check("A1 row shows the stored revision before any change",
    (await row.locator(".settings-copy small").textContent()).includes(`Revision ${revisionBefore}`));
  const save = row.locator("button.quiet-button");
  check("A2 Save disabled while clean", await save.isDisabled());
  const cleanOpacity = await save.evaluate(el => getComputedStyle(el).opacity);
  check("A3 disabled Save looks disabled", cleanOpacity === "0.5", cleanOpacity);

  const input = row.locator(`input#setting-${SETTING_KEY.replace(/\./g, "\\.")}`);
  await input.fill(String(valueBefore + 256));
  const chip = row.locator(".settings-dirty");
  await chip.waitFor({ timeout: 15000 });
  check("A4 Unsaved chip appears when dirty", (await chip.textContent()) === "Unsaved");
  check("A5 Save enables when dirty", !(await save.isDisabled()));
  const chipBg = await css(page, ".settings-dirty", "backgroundColor");
  const chipColor = await css(page, ".settings-dirty", "color");
  check("A6 chip on accent token family",
    chipBg === "rgb(27, 43, 34)" && chipColor === "rgb(145, 199, 160)",
    `${chipBg} / ${chipColor}`);
  const groupBg = await css(page, ".settings-group", "backgroundColor");
  check("A7 settings group on surface token", groupBg === "rgb(21, 31, 40)", groupBg);
  await shot(page, "01-settings-dirty-1440.png");

  await save.click();
  await page.waitForSelector(".configuration-notice", { timeout: 15000 });
  check("A8 save notice is honest about scope",
    (await page.locator(".configuration-notice").textContent()).includes("applies to subsequent messages"));
  await page.waitForFunction(
    text => document.querySelector(".settings-row .settings-copy small")?.textContent?.includes(text),
    `Revision ${revisionBefore + 1}`, { timeout: 15000 },
  );
  check("A9 revision bumped after PATCH",
    (await row.locator(".settings-copy small").textContent()).includes(`Revision ${revisionBefore + 1}`));
  check("A10 chip gone and Save disabled after save",
    (await row.locator(".settings-dirty").count()) === 0 && (await save.isDisabled()));
  await shot(page, "02-settings-saved-1440.png");

  // B — history disclosure + restore (same page).
  await page.locator(".settings-history>summary").click();
  // History is change_id DESC; the newest row is the save we just made.
  const historyRow = page.locator(".settings-history-row", { hasText: "Changed in Settings" }).first();
  await historyRow.waitFor({ timeout: 15000 });
  const historyText = await historyRow.textContent();
  check("B1 history row shows the change with source and summary",
    historyText.includes("→") && historyText.includes("Changed in Settings"),
    historyText.slice(0, 80));
  await historyRow.locator("button.quiet-button", { hasText: "Restore" }).click();
  await page.waitForFunction(
    text => document.querySelector(".configuration-notice")?.textContent?.includes(text),
    "history was preserved", { timeout: 15000 },
  );
  check("B2 restore notice promises preserved history",
    (await page.locator(".configuration-notice").textContent()).includes("history was preserved"));
  await page.waitForFunction(
    text => document.querySelector(".settings-row .settings-copy small")?.textContent?.includes(text),
    `Revision ${revisionBefore + 2}`, { timeout: 15000 },
  );
  check("B3 restore created a new revision",
    (await row.locator(".settings-copy small").textContent()).includes(`Revision ${revisionBefore + 2}`));
  await shot(page, "03-settings-history-1440.png");
  await context.close();
}

// C — configurations create -> revision -> restore (1440).
{
  const { context, page } = await open(1440, 900);
  page.on("dialog", async dialog => { await dialog.accept("Restored by B4 check"); });
  await page.locator(".sidebar-more-tools>summary").click();
  await page.locator(".nav-item[title='AI Configurations']").click();
  await page.waitForSelector(".configuration-layout", { timeout: 15000 });
  check("C1 registry empty state before fixture",
    (await page.locator(".configuration-empty h2").textContent()) === "Select a configuration");
  const panelBg = await css(page, ".configuration-list-panel", "backgroundColor");
  check("C2 list panel on surface token", panelBg === "rgb(21, 31, 40)", panelBg);

  await page.locator(".workspace-heading .quiet-button", { hasText: "New configuration" }).click();
  await page.waitForSelector(".configuration-editor", { timeout: 15000 });
  await page.locator(".configuration-editor input").first().fill(CONFIG_NAME);
  await page.locator(".configuration-editor textarea").first().fill("B4 runtime fixture");
  await page.locator(".configuration-editor input[placeholder='What does this configuration change?']").fill("Initial B4 fixture");
  // Minimal valid schema-1 definition (mirrors tests/test_ai_configurations.py).
  await page.locator(".configuration-json-editor").fill(JSON.stringify({ schema_version: 1, components: {} }, null, 2));
  await page.locator(".configuration-editor button[type='submit']").click();
  await page.waitForSelector(".configuration-revision", { timeout: 15000 });
  check("C3 create produced revision 1 with CURRENT badge",
    (await page.locator(".configuration-revision").count()) === 1 &&
    (await page.locator(".revision-current").textContent()) === "CURRENT");
  const chipSelected = await css(page, ".configuration-filters button.selected", "backgroundColor");
  check("C4 selected filter chip on accent family", chipSelected === "rgb(27, 43, 34)", chipSelected);
  await shot(page, "04-configurations-revision-1-1440.png");

  await page.locator(".inline-actions .quiet-button", { hasText: "New revision" }).click();
  await page.waitForSelector(".configuration-json-editor", { timeout: 15000 });
  await page.locator(".configuration-json-editor").fill(JSON.stringify({ schema_version: 1, components: { note: {} } }, null, 2));
  await page.locator(".configuration-editor input[placeholder='What does this configuration change?']").fill("Bumped temperature");
  await page.locator(".configuration-editor button[type='submit']").click();
  await page.waitForFunction(
    () => document.querySelectorAll(".configuration-revision").length === 2, { timeout: 15000 },
  );
  const currentRow = page.locator(".configuration-revision", {
    has: page.locator(".revision-current"),
  });
  check("C5 CURRENT moved to the new revision",
    (await currentRow.locator("strong").textContent()) === "Revision 2");
  await shot(page, "05-configurations-two-revisions-1440.png");

  const firstRow = page.locator(".configuration-revision", {
    has: page.locator("strong", { hasText: /^Revision 1$/ }),
  });
  await firstRow.locator("button.quiet-button", { hasText: "Restore as new revision" }).click();
  await page.waitForFunction(
    text => document.querySelector(".configuration-notice")?.textContent?.includes(text),
    "Restored as new revision 3", { timeout: 15000 },
  );
  check("C6 restore keeps prior revisions intact",
    (await page.locator(".configuration-revision").count()) === 3 &&
    (await page.locator(".configuration-revision", {
      has: page.locator("strong", { hasText: /^Revision 1$/ }),
    }).count()) === 1);
  const restoredCurrent = page.locator(".configuration-revision", {
    has: page.locator(".revision-current"),
  });
  check("C7 CURRENT sits on the restored revision",
    (await restoredCurrent.locator("strong").textContent()) === "Revision 3");
  await shot(page, "06-configurations-restored-1440.png");
  await context.close();
}

// D — mobile 620: stacked settings rows, single-column configurations.
// Navigation goes through the drawer: at 620 the rail hides unselected items.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Settings']").click();
  await page.locator(".settings-row").first().waitFor({ timeout: 15000 });
  const rowCols = await css(page, ".settings-row", "gridTemplateColumns");
  check("D1 settings row stacks at mobile", rowCols.split(" ").length === 1, rowCols);
  await shot(page, "07-settings-620.png");

  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".sidebar-more-tools>summary").click();
  await page.locator(".nav-item[title='AI Configurations']").click();
  await page.waitForSelector(".configuration-layout", { timeout: 15000 });
  const layoutCols = await css(page, ".configuration-layout", "gridTemplateColumns");
  check("D2 configurations layout single-column at mobile", layoutCols.split(" ").length === 1, layoutCols);
  await shot(page, "08-configurations-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

const results = { consoleErrors, screenshots: shots, failures };
writeFileSync(path.join(EVIDENCE, "capture-results.json"), JSON.stringify(results, null, 2));
console.log(`\n${shots.length} screenshots -> docs/autonomous-ui-rework/evidence/b4/`);
if (failures > 0) { console.log(`${failures} FAILURE(S)`); process.exit(1); }
console.log("ALL GREEN");
