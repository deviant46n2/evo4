/**
 * B3 projects acceptance check — real-DOM assertions against the live harness.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Fixture handling (idempotent, harness store + harness tmp dirs only):
 *  - archives any previous "B3 flow" projects and unregisters their checkouts;
 *  - resets the checkout fixture directories under
 *    /tmp/opencode/evo-ui-harness/b3-checkouts.
 * Screenshots land in docs/autonomous-ui-rework/evidence/b3/.
 * Exit 0 = all green, 1 = failures listed, 2 = harness unreachable.
 */
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");

const UI = process.env.EVO_UI_BASE || "http://127.0.0.1:5173";
const API = process.env.EVO_API_BASE || "http://127.0.0.1:8766/api/v1";
const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, "..", "..", "..");
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "b3");
const FIXTURE_ROOT = "/tmp/opencode/evo-ui-harness/b3-checkouts";
const AVAILABLE_DIR = path.join(FIXTURE_ROOT, "available");
const VANISHING_DIR = path.join(FIXTURE_ROOT, "vanishing");
const PROJECT_NAME = "B3 flow fixture";

const api = async (method, url, body) => {
  const response = await fetch(API + url, {
    method,
    headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status} ${await response.text()}`);
  return response.json();
};

// ---- fixture reset (real API + real filesystem) ----
const active = await api("GET", "/projects?status=active");
if (!active?.items) { console.error("harness unreachable: GET /projects"); process.exit(2); }
for (const project of active.items.filter(item => item.name.startsWith("B3 flow"))) {
  const checkouts = await api("GET", `/projects/${encodeURIComponent(project.project_id)}/checkouts`);
  for (const checkout of checkouts.items || []) {
    await api("POST", `/checkouts/${encodeURIComponent(checkout.checkout_id)}/unregister`, { expected_version: checkout.version });
  }
  await api("POST", `/projects/${encodeURIComponent(project.project_id)}/archive`, { expected_version: project.version });
}
rmSync(FIXTURE_ROOT, { recursive: true, force: true });
mkdirSync(AVAILABLE_DIR, { recursive: true });
mkdirSync(VANISHING_DIR, { recursive: true });
writeFileSync(path.join(AVAILABLE_DIR, "note.txt"), "B3 available checkout fixture\n");
writeFileSync(path.join(VANISHING_DIR, "note.txt"), "B3 vanishing checkout fixture\n");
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

// A — wizard validation states (1440).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".projects-navigation-heading button").click();
  await page.waitForSelector(".project-wizard[role='dialog']", { timeout: 15000, state: "visible" });
  check("A1 wizard opens with create title",
    (await page.locator("#project-wizard-title").textContent()) === "Create a project");
  const submit = page.locator(".project-wizard-submit");
  check("A2 submit disabled with empty name", await submit.isDisabled());

  const nameInput = page.locator(".project-wizard-field").first().locator("input");
  const urlInput = page.locator(".project-wizard-field").nth(1).locator("input");
  await nameInput.fill(PROJECT_NAME);
  await urlInput.fill("   "); // whitespace passes native required; the app must validate
  await submit.click();
  await page.waitForSelector(".project-wizard-error[role='alert']", { timeout: 15000 });
  check("A3 whitespace URL surfaces validation error",
    (await page.locator(".project-wizard-error").textContent()) === "Enter a Git repository URL.");
  const errorColor = await css(page, ".project-wizard-error", "color");
  const errorBg = await css(page, ".project-wizard-error", "backgroundColor");
  check("A4 wizard error on danger tokens",
    errorColor === "rgb(240, 192, 187)" && errorBg === "rgb(52, 35, 33)",
    `${errorColor} on ${errorBg}`);
  await shot(page, "01-wizard-error-1440.png");

  await page.locator(".project-wizard-sources button", { hasText: "Connect local folder" }).click();
  check("A5 folder source selectable",
    (await page.locator(".project-wizard-sources button").nth(1).getAttribute("aria-pressed")) === "true");
  const folderInput = page.locator(".project-wizard-field").nth(1).locator("input");
  await folderInput.fill("   ");
  await submit.click();
  await page.waitForTimeout(200);
  check("A6 whitespace folder path surfaces validation error",
    (await page.locator(".project-wizard-error").textContent()) === "Enter the full path to an existing local folder.");
  // Move the pointer off the button first: after submit.click() the cursor
  // rests on it and :hover would distort the base-color reading.
  await page.mouse.move(10, 10);
  const submitBg = await css(page, ".project-wizard-submit", "backgroundColor");
  const submitColor = await css(page, ".project-wizard-submit", "color");
  check("A7 submit on accent token with dark ink",
    submitBg === "rgb(150, 129, 215)" && submitColor === "rgb(13, 19, 26)",
    `${submitBg} / ${submitColor}`);
  await page.locator(".project-wizard-submit").hover();
  const submitHover = await css(page, ".project-wizard-submit", "backgroundColor");
  check("A7b submit hover on accent-strong", submitHover === "rgb(181, 165, 229)", submitHover);
  await page.mouse.move(10, 10);
  await nameInput.focus();
  const inputFocus = await nameInput.evaluate(el => getComputedStyle(el).borderTopColor);
  check("A8 wizard input focus on shipped violet", inputFocus === "rgb(119, 103, 166)", inputFocus);
  const eyebrowSize = await css(page, ".project-wizard-eyebrow", "fontSize");
  const sourceSmall = await css(page, ".project-wizard-sources small", "fontSize");
  check("A9 wizard type floors", eyebrowSize === "10px" && parseFloat(sourceSmall) >= 10,
    `eyebrow ${eyebrowSize}, source small ${sourceSmall}`);
  await shot(page, "02-wizard-folder-1440.png");

  // B — create -> expand -> chat-in-project (same page, 1440).
  await folderInput.fill(AVAILABLE_DIR);
  await submit.click();
  await page.waitForSelector(".project-wizard", { state: "detached", timeout: 15000 });
  const row = page.locator(".project-navigation-item", { hasText: PROJECT_NAME });
  await row.waitFor({ timeout: 15000 });
  check("B1 project created, listed, expanded",
    (await row.locator(".project-navigation-details").count()) === 1);
  check("B2 selected row carries the accent dot",
    (await row.locator(".project-selected-dot").count()) === 1);
  check("B3 breadcrumb scopes to the project",
    (await page.locator(".breadcrumb-project").first().textContent()) === PROJECT_NAME);
  const headLabel = await page.locator(".history-head span").first().textContent();
  check("B4 conversations header announces project scope", headLabel === "PROJECT CONVERSATIONS", headLabel);
  const triggerSize = await css(page, ".project-navigation-trigger", "fontSize");
  check("B5 project row on nav type scale", triggerSize === "12px", triggerSize);
  await shot(page, "03-sidebar-scoped-1440.png");

  await row.locator(".project-navigation-actions button", { hasText: "New chat" }).click();
  await page.waitForSelector(".history-row.active", { timeout: 15000 });
  check("B6 chat-in-project opens scoped",
    (await page.locator(".breadcrumb-project").first().textContent()) === PROJECT_NAME);
  await shot(page, "04-chat-in-project-1440.png");

  // C — project action menu (1440).
  await row.locator(".project-action-menu-trigger").click();
  await page.waitForSelector(".project-action-menu-floating[role='menu']", { timeout: 15000 });
  const menuItems = page.locator(".project-action-menu-floating button[role='menuitem']");
  // V2 (user directive): the menu gained a delete action; the three
  // connection actions are unchanged.
  check("C1 menu offers the three connection actions and delete", (await menuItems.count()) === 4);
  const menuBg = await css(page, ".project-action-menu-floating", "backgroundColor");
  check("C2 menu popover on raised token surface", menuBg === "rgb(25, 38, 48)", menuBg);
  await menuItems.first().hover();
  const itemHover = await css(page, ".project-action-menu-floating button", "backgroundColor");
  check("C3 menu item hover on quiet language", itemHover === "rgb(36, 28, 59)", itemHover);
  await shot(page, "05-project-menu-1440.png");
  await row.locator(".project-action-menu-trigger").click(); // toggle closed
  await context.close();
}

// D — checkout availability disclosure (1440), after real-FS state change.
{
  const list = await api("GET", "/projects?status=active");
  const project = list.items.find(item => item.name === PROJECT_NAME);
  if (!project) { console.error("fixture project missing after wizard flow"); process.exit(1); }
  const registered = await api("POST", `/projects/${encodeURIComponent(project.project_id)}/checkouts`, { path: VANISHING_DIR });
  rmSync(VANISHING_DIR, { recursive: true, force: true }); // directory vanishes behind the registry
  const refreshed = await api("POST", `/checkouts/${encodeURIComponent(registered.checkout_id)}/refresh-availability`);
  check("D0 backend reports the vanished checkout as missing", refreshed.availability_status === "missing",
    refreshed.availability_status);

  const { context, page } = await open(1440, 900);
  // The Workspaces nav item lives inside the "More tools" disclosure; open it.
  await page.locator(".sidebar-more-tools>summary").click();
  await page.locator(".nav-item[title='Workspaces']").click();
  await page.waitForSelector(".workspace-heading h1", { timeout: 15000 });
  await page.locator(".workspace-heading .quiet-button", { hasText: "New workspace" }).click();
  await page.waitForSelector(".configuration-editor", { timeout: 15000 });
  const selects = page.locator(".configuration-editor select");
  await selects.nth(0).selectOption({ label: PROJECT_NAME }); // project
  await page.waitForTimeout(400); // checkout list reloads per project
  const checkoutSelect = selects.nth(1);
  const options = await checkoutSelect.locator("option").allTextContents();
  check("D1 only the available checkout is offered",
    options.length === 2 && options[0] === "No checkout" && options[1].includes("available"),
    options.join(" | "));
  const note = await page.locator(".configuration-editor .policy-copy").first().textContent();
  check("D2 withheld checkouts are disclosed",
    note.includes("1 registered checkout is not offered because it is not currently available."),
    note.trim().slice(0, 90));
  await shot(page, "06-checkout-disclosure-1440.png");
  await context.close();
}

// E — mobile 620: drawer project rows and wizard usability.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  const row = page.locator(".project-navigation-item", { hasText: PROJECT_NAME });
  await row.waitFor({ timeout: 15000 });
  const nameBox = await row.locator(".project-navigation-name").boundingBox();
  check("E1 drawer restores project row labels", nameBox !== null && nameBox.width > 20,
    nameBox ? `${Math.round(nameBox.width)}px` : "hidden");
  await shot(page, "07-drawer-projects-620.png");
  await page.locator(".projects-navigation-heading button").click();
  await page.waitForSelector(".project-wizard[role='dialog']", { timeout: 15000, state: "visible" });
  const wizardBox = await page.locator(".project-wizard").boundingBox();
  check("E2 wizard fits the mobile viewport", wizardBox !== null && wizardBox.width <= 600,
    wizardBox ? `${Math.round(wizardBox.width)}px` : "missing");
  await shot(page, "08-wizard-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

const results = { consoleErrors, screenshots: shots, failures };
writeFileSync(path.join(EVIDENCE, "capture-results.json"), JSON.stringify(results, null, 2));
console.log(`\n${shots.length} screenshots -> docs/autonomous-ui-rework/evidence/b3/`);
if (failures > 0) { console.log(`${failures} FAILURE(S)`); process.exit(1); }
console.log("ALL GREEN");
