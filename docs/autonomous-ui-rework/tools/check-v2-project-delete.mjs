/**
 * V2 project-delete acceptance check — real-DOM assertions against the live
 * harness. Prereqs: backend :8766 (restarted after the delete-API change),
 * vite dev :5173, Playwright via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Journeys:
 *  A (1440): project with conversations — menu gains "Delete project…",
 *    the confirmation dialog states the irreversibility and the real
 *    conversation count, submitting without the checkbox surfaces the
 *    server's 409 guidance verbatim, and checking "also delete" removes
 *    the project (and its conversations) from the app and the API.
 *  B (620 mobile): empty project — dialog shows no count/checkbox, delete
 *    succeeds through the mobile drawer.
 * Screenshots land in docs/autonomous-ui-rework/evidence/v2/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "v2");
mkdirSync(EVIDENCE, { recursive: true });

const api = async (method, url, body) => {
  const response = await fetch(API + url, {
    method, headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status} ${await response.text()}`);
  return response.json();
};
const apiStatus = async (method, url) => {
  const response = await fetch(API + url, { method, headers: { "X-Evo-Request": "1" } });
  return response.status;
};

let failures = 0;
// A6 deliberately submits without the also-delete checkbox; the API rejects
// it (409) and the dialog renders the guidance. The browser logs a generic
// "Failed to load resource … 409" console line for that request — expected
// and asserted by A6's content check, so it must not count as noise
// (same convention as the f2 check's expected-422 filter).
let sawExpected409 = false;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}

const health = await api("GET", "/health").catch(() => null);
if (!health) { console.error("harness unreachable"); process.exit(2); }

const RUN = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const NAME_A = `V2 delete target ${RUN}`;
const NAME_B = `V2 empty delete ${RUN}`;
const projectA = await api("POST", "/projects", { name: NAME_A });
await api("POST", "/conversations", { title: "Fixture one", project_id: projectA.project_id });
await api("POST", "/conversations", { title: "Fixture two", project_id: projectA.project_id });
const projectB = await api("POST", "/projects", { name: NAME_B });

const browser = await chromium.launch();
const consoleErrors = [];
const shots = [];
async function open(width, height) {
  const context = await browser.newContext({ viewport: { width, height } });
  const page = await context.newPage();
  page.on("console", m => {
    if (m.type() !== "error") return;
    if (sawExpected409 && m.text().includes("409 (Conflict)")) return;
    consoleErrors.push(`${width}px console: ${m.text()}`);
  });
  page.on("pageerror", e => consoleErrors.push(`${width}px pageerror: ${e.message}`));
  await page.goto(UI, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".sidebar .nav-item", { timeout: 15000, state: "attached" });
  return { context, page };
}
async function shot(page, name) {
  await page.screenshot({ path: path.join(EVIDENCE, name) });
  shots.push(name);
}
function projectRow(page, name) {
  return page.locator(".project-navigation-item", { has: page.locator(".project-navigation-name", { hasText: name }) });
}
function deleteDialog(page) {
  return page.locator(".conversation-dialog", { has: page.locator("#project-delete-dialog-title") });
}

// A — conversations journey at 1440.
{
  const { context, page } = await open(1440, 900);
  const row = projectRow(page, NAME_A);
  // Same settle-before-open pattern as journey B: Playwright auto-scroll
  // would race the menu's by-design scroll dismissal.
  await row.scrollIntoViewIfNeeded();
  await page.waitForTimeout(400);
  await row.locator(".project-action-menu-trigger").click();
  const menu = page.locator(".project-action-menu-floating");
  await menu.waitFor({ timeout: 15000 });
  const items = menu.locator("button[role='menuitem']");
  check("A1 menu carries the three connection actions plus delete", (await items.count()) === 4,
    `${await items.count()} items`);
  const deleteItem = items.filter({ hasText: "Delete project…" });
  check("A2 delete item is last in the menu", (await deleteItem.count()) === 1
    && (await items.nth(3).textContent()) === "Delete project…");
  await deleteItem.click();
  const dialog = deleteDialog(page);
  await dialog.waitFor({ timeout: 15000 });
  const warning = await dialog.locator("#project-delete-dialog-description").textContent();
  check("A3 dialog states honest irreversibility", warning.includes("permanently deleted")
    && warning.includes("cannot be undone") && warning.includes("Folders on disk are not touched"), warning.slice(0, 90));
  const note = await dialog.locator(".project-delete-note").textContent();
  check("A4 dialog shows the real conversation count", note.includes("2 conversations"), note);
  const checkbox = dialog.locator(".project-delete-also input[type='checkbox']");
  check("A5 also-delete checkbox present and unchecked", (await checkbox.count()) === 1
    && !(await checkbox.isChecked()));
  await shot(page, "01-delete-dialog-count-1440.png");
  // submit without the checkbox -> server 409 guidance verbatim
  // (flag set before the click — the browser logs the 409 resource line
  // before the check below can observe it)
  sawExpected409 = true;
  await dialog.locator("button[type='submit']").click();
  const error = dialog.locator(".project-wizard-error");
  await error.waitFor({ timeout: 15000 });
  const errorText = await error.textContent();
  check("A6 server 409 guidance surfaces verbatim", errorText.includes("2 conversation(s)")
    && errorText.includes("move or delete them first"), errorText.slice(0, 100));
  await shot(page, "02-delete-conflict-1440.png");
  // check "also delete" and submit -> project (and conversations) gone
  await checkbox.check();
  await dialog.locator("button[type='submit']").click();
  await dialog.waitFor({ state: "detached", timeout: 20000 });
  check("A7 dialog closes after successful delete", true);
  check("A8 project disappears from the sidebar", (await projectRow(page, NAME_A).count()) === 0);
  const goneStatus = await apiStatus("GET", `/projects/${projectA.project_id}`);
  check("A9 project is gone from the API too", goneStatus === 404, `GET -> ${goneStatus}`);
  const convStatus = await apiStatus("GET", `/conversations?project_id=${projectA.project_id}&include_archived=true`);
  check("A10 scoped conversation query is rejected (scope gone)", convStatus === 422, `GET -> ${convStatus}`);
  await shot(page, "03-after-delete-1440.png");
  await context.close();
}

// B — empty project at 620 through the mobile drawer.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  const row = projectRow(page, NAME_B);
  // The menu is dismissed on scroll (capture) by design — it is positioned
  // fixed and content moving under it must close it. Playwright's click
  // auto-scroll would race that dismiss, so settle the drawer scroll first.
  await row.scrollIntoViewIfNeeded();
  await page.waitForTimeout(400);
  await row.locator(".project-action-menu-trigger").click();
  const menu = page.locator(".project-action-menu-floating");
  await menu.waitFor({ timeout: 15000 });
  await menu.locator("button[role='menuitem']").filter({ hasText: "Delete project…" }).click();
  const dialog = deleteDialog(page);
  await dialog.waitFor({ timeout: 15000 });
  check("B1 empty project shows no count note", (await dialog.locator(".project-delete-note").count()) === 0);
  check("B2 empty project shows no also-delete checkbox",
    (await dialog.locator(".project-delete-also").count()) === 0);
  await shot(page, "04-delete-dialog-empty-620.png");
  await dialog.locator("button[type='submit']").click();
  await dialog.waitFor({ state: "detached", timeout: 20000 });
  check("B3 empty project deletes through mobile drawer",
    (await apiStatus("GET", `/projects/${projectB.project_id}`)) === 404);
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

console.log(`\n${shots.length} screenshots -> ${path.relative(repo, EVIDENCE)}/`);
if (failures > 0) { console.log(`${failures} FAILURES`); process.exit(1); }
console.log("ALL GREEN");