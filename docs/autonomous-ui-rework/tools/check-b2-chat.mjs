/**
 * B2 chat acceptance check — real-DOM assertions against the live harness.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 * Seeds a 120-message fixture transcript into the HARNESS store first (the
 * seed script writes only the gitignored harness DB). Exit 0 = all green,
 * 1 = failures listed, 2 = harness unreachable.
 */
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";
const { chromium } = createRequire(import.meta.url)("playwright");

const UI = process.env.EVO_UI_BASE || "http://127.0.0.1:5173";
const API = process.env.EVO_API_BASE || "http://127.0.0.1:8766/api/v1";
const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, "..", "..", "..");

execFileSync("python3", [path.join(here, "seed-b2-transcript.py"), path.join(repo, "results", "experiments.sqlite3"), "120"], { stdio: "inherit" });

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}

const probe = await fetch(`${API}/projects`, { headers: { "X-Evo-Request": "1" } });
if (!probe.ok) { console.error(`harness unreachable: GET /projects -> ${probe.status}`); process.exit(2); }

const browser = await chromium.launch();
const consoleErrors = [];
async function open(width, height, permissions = []) {
  const context = await browser.newContext({ viewport: { width, height } });
  if (permissions.length) await context.grantPermissions(permissions);
  const page = await context.newPage();
  page.on("console", m => { if (m.type() === "error") consoleErrors.push(`${width}px console: ${m.text()}`); });
  page.on("pageerror", e => consoleErrors.push(`${width}px pageerror: ${e.message}`));
  await page.goto(UI, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".sidebar .nav-item", { timeout: 15000, state: "attached" });
  return { context, page };
}
const openFixture = async page => {
  await page.locator(".history-item", { hasText: "B2 transcript fixture" }).first().click();
  await page.waitForSelector(".message", { timeout: 15000 });
};
const px = async (page, selector, prop) =>
  page.locator(selector).first().evaluate((el, p) => parseFloat(getComputedStyle(el)[p]), prop);
const css = async (page, selector, prop) =>
  page.locator(selector).first().evaluate((el, p) => getComputedStyle(el)[p], prop);

// A — desktop 1440: transcript, pagination, copy, composer hierarchy, send error.
{
  const { context, page } = await open(1440, 900, ["clipboard-read", "clipboard-write"]);
  await openFixture(page);
  const bodySize = await px(page, ".message-content", "fontSize");
  check("A1 message body clears type floor", bodySize >= 13.5, `${bodySize}px`);
  const initial = await page.locator(".message").count();
  const older = page.locator(".transcript-load-older");
  check("A2a pagination control offered", await older.isVisible(), `messages=${initial}`);
  await older.click();
  await page.waitForFunction(() => document.querySelectorAll(".message").length > 100, null, { timeout: 15000 });
  const loaded = await page.locator(".message").count();
  check("A2b older page loads", loaded === 120, `messages=${loaded}`);
  check("A2c control retires when exhausted", !(await older.isVisible()));
  await page.locator(".message", { hasText: "Fixture assistant message 2" }).first().hover();
  await page.locator(".message", { hasText: "Fixture assistant message 2" }).first().locator(".copy-button").click();
  const clip = await page.evaluate(() => navigator.clipboard.readText());
  check("A3 copy button copies message", clip.startsWith("Fixture assistant message 2"), clip.slice(0, 40));
  const unfocused = await css(page, ".composer", "borderTopColor");
  await page.locator(".composer textarea").focus();
  const focused = await css(page, ".composer", "borderTopColor");
  check("A4 composer focus ring visible", unfocused !== focused, `${unfocused} -> ${focused}`);
  const footer = await px(page, ".composer-footer", "fontSize");
  check("A5 composer footer type floor", footer >= 10, `${footer}px`);
  const sendBg = await css(page, ".send-button", "backgroundColor");
  check("A6 send affordance on accent token", sendBg === "rgb(145, 199, 160)", sendBg);
  const sendBtn = page.locator(".send-button");
  check("A6a send disabled with empty draft", await sendBtn.isDisabled());
  // The sr-only task-status region renders only when the conversation has
  // runs/activity (pinned at source level in test_desktop_chat_contract);
  // the turn-status live region is always present in the chat view.
  check("A7 turn-status live region present",
    (await page.locator(".composer-turn-status[aria-live='polite']").count()) === 1);
  await page.locator(".composer textarea").fill("B2 send probe");
  check("A6b send enabled with draft", !(await sendBtn.isDisabled()));
  await page.locator(".composer textarea").press("Enter");
  await page.waitForSelector(".error-banner[role='alert']", { timeout: 30000, state: "visible" });
  const errText = (await page.locator(".error-banner").innerText()).trim();
  check("A8 send failure surfaces honest error", errText.length > 0, errText.slice(0, 60));
  await page.locator(".error-banner button").click();
  check("A9 error dismissible", (await page.locator(".error-banner").count()) === 0);
  const [download] = await Promise.all([
    page.waitForEvent("download", { timeout: 15000 }),
    page.locator(".topbar-right .quiet-button", { hasText: "Export chat" }).click(),
  ]);
  const exportPath = await download.path();
  const exportBody = exportPath ? await readFile(exportPath, "utf8") : "";
  check("A10 export writes markdown transcript",
    download.suggestedFilename().endsWith(".md") && exportBody.includes("Fixture"),
    download.suggestedFilename());
  await context.close();
}

// B — drawer width 620: floor and composer stay usable, live regions reachable.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await openFixture(page);
  await page.waitForTimeout(350); // drawer close transition settle
  const bodySize = await px(page, ".message-content", "fontSize");
  check("B1 mobile body floor", bodySize >= 13, `${bodySize}px`);
  const footer = await px(page, ".composer-footer", "fontSize");
  check("B2 mobile footer floor", footer >= 10, `${footer}px`);
  // The empty turn-status span is legitimately :empty-hidden; the shipped CSS
  // contract (test_desktop_chat_contract) pins that the width rules no longer
  // hide it, and the sr-only task region is conditional by design. Here: the
  // turn-status live region exists in the mobile DOM.
  check("B3 turn-status live region present at mobile width",
    (await page.locator(".composer-turn-status[aria-live='polite']").count()) === 1);
  check("B4 composer textarea usable", (await px(page, ".composer textarea", "fontSize")) >= 13);
  await context.close();
}

check("D1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 5).join(" | "));
await browser.close();
console.log(failures === 0 ? "\nALL GREEN" : `\n${failures} FAILURE(S)`);
process.exit(failures === 0 ? 0 : 1);