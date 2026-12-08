/**
 * B1 shell acceptance check — real-DOM assertions against the live harness.
 * Prereqs (08-PROGRESS.md handoff): backend :8766 (worktree source), vite dev
 * :5173 with VITE_EVO_API_BASE pointing at it, Playwright resolvable via
 * NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 * Exit 0 = all green, 1 = failures listed, 2 = harness unreachable.
 * Creates one fixture conversation via the public API (harness DB only).
 */
import { createRequire } from "node:module";
// NODE_PATH works for CJS resolution; ESM import does not honor it.
const { chromium } = createRequire(import.meta.url)("playwright");

const UI = process.env.EVO_UI_BASE || "http://127.0.0.1:5173";
const API = process.env.EVO_API_BASE || "http://127.0.0.1:8766/api/v1";
const REQ = { "Content-Type": "application/json", "X-Evo-Request": "1" };

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}

const projectsRes = await fetch(`${API}/projects`, { headers: REQ });
if (!projectsRes.ok) { console.error(`harness unreachable: GET /projects -> ${projectsRes.status}`); process.exit(2); }
const projects = (await projectsRes.json()).items ?? [];
if (!projects.length) { console.error("no projects in harness; seed first"); process.exit(2); }
const project = projects[0];
const fixtureTitle = `B1 shell fixture ${Date.now()}`;
const convRes = await fetch(`${API}/conversations`, {
  method: "POST", headers: REQ,
  body: JSON.stringify({ title: fixtureTitle, project_id: project.project_id }),
});
if (!convRes.ok) { console.error(`fixture conversation failed: ${convRes.status}`); process.exit(2); }

const browser = await chromium.launch();
const consoleErrors = [];
async function open(width, height) {
  const context = await browser.newContext({ viewport: { width, height } });
  const page = await context.newPage();
  page.on("console", m => { if (m.type() === "error") consoleErrors.push(`${width}px console: ${m.text()}`); });
  page.on("pageerror", e => consoleErrors.push(`${width}px pageerror: ${e.message}`));
  await page.goto(UI, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".sidebar .nav-item", { timeout: 15000, state: "attached" });
  return { context, page };
}
const crumbs = async page => (await page.locator(".breadcrumbs").innerText()).replace(/\s+/g, " ");

// A — desktop 1440: nav truthfulness, breadcrumb honesty, collapse regression.
{
  const { context, page } = await open(1440, 900);
  check("A1 no empty SYSTEM nav label", await page.locator(".nav-label", { hasText: "SYSTEM" }).count() === 0);
  const hint = (await page.locator(".sidebar-more-hint").innerText()).trim();
  const moreItems = await page.locator(".sidebar-more-items .nav-item").count();
  check("A2 more-tools badge equals item count", hint === String(moreItems), `badge=${hint} items=${moreItems}`);

  const trigger = page.locator(".project-navigation-trigger", { hasText: project.name }).first();
  await trigger.click(); // expand + scope to the project
  await page.waitForSelector(".project-navigation-item.selected");
  await page.locator('.nav-item[aria-label="Hardware"]').click();
  await page.waitForTimeout(300);
  let c = await crumbs(page);
  check("A3 hardware breadcrumb omits project scope", !c.includes(project.name), c);
  await page.locator('.nav-item[aria-label="Settings"]').click();
  await page.waitForTimeout(300);
  c = await crumbs(page);
  check("A4 settings breadcrumb omits project scope", !c.includes(project.name), c);
  await page.locator('.nav-item[aria-label="Memory"]').click();
  await page.waitForTimeout(400);
  c = await crumbs(page);
  check("A5 memory breadcrumb keeps project scope", c.includes(project.name), c);

  const row = page.locator(".history-item", { hasText: fixtureTitle }).first();
  await row.click();
  await page.waitForTimeout(500);
  c = await crumbs(page);
  check("A6 chat in project shows title + project", c.includes(fixtureTitle) && c.includes(project.name), c);

  const toggle = page.locator(".desktop-sidebar-toggle");
  await toggle.click();
  await page.waitForTimeout(250);
  let w = await page.locator(".sidebar").evaluate(el => getComputedStyle(el).width);
  check("A7 desktop collapse narrows sidebar", w === "68px", `width=${w}`);
  await toggle.click();
  await page.waitForTimeout(250);
  w = await page.locator(".sidebar").evaluate(el => getComputedStyle(el).width);
  check("A8 desktop expand restores sidebar", w === "292px", `width=${w}`);
  await context.close();
}

// B — intermediate band 820: rail wins the cascade, toggle opens overlay nav.
{
  const { context, page } = await open(820, 1180);
  const w = await page.locator(".sidebar").evaluate(el => getComputedStyle(el).width);
  check("B1 band sidebar is a 68px rail", w === "68px", `width=${w}`);
  const toggleVisible = await page.locator(".mobile-nav-toggle").isVisible();
  check("B2 band shows nav toggle", toggleVisible);
  if (toggleVisible) {
    await page.locator(".mobile-nav-toggle").click();
    await page.waitForSelector(".sidebar.mobile-open");
    const openW = await page.locator(".sidebar").evaluate(el => el.getBoundingClientRect().width);
    check("B3 band overlay opens wide", openW >= 280, `width=${openW}`);
    check("B4 band overlay restores labels", await page.locator(".nav-label", { hasText: "LOCAL AI" }).isVisible());
    check("B5 band overlay shows backdrop", await page.locator(".mobile-nav-backdrop").isVisible());
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
    check("B6 band overlay closes on Escape", await page.locator(".sidebar.mobile-open").count() === 0);
  }
  await context.close();
}

// C — drawer ≤620 regression: unchanged behaviour must keep working.
{
  const { context, page } = await open(600, 900);
  const toggleVisible = await page.locator(".mobile-nav-toggle").isVisible();
  check("C1 drawer shows nav toggle", toggleVisible);
  if (toggleVisible) {
    await page.locator(".mobile-nav-toggle").click();
    await page.waitForSelector(".sidebar.mobile-open");
    // Wait for the .18s transform transition to settle before measuring; the
    // class lands at transition start, so the box is mid-flight immediately.
    await page.waitForTimeout(300);
    const box = await page.locator(".sidebar").boundingBox();
    check("C2 drawer opens on-screen", Boolean(box && box.x >= 0 && box.width >= 280), box ? `x=${box.x} w=${box.width}` : "no box");
    check("C3 drawer shows backdrop", await page.locator(".mobile-nav-backdrop").isVisible());
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
    check("C4 drawer closes on Escape", await page.locator(".sidebar.mobile-open").count() === 0);
  }
  await context.close();
}

check("D1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 5).join(" | "));
await browser.close();
console.log(failures === 0 ? "\nALL GREEN" : `\n${failures} FAILURE(S)`);
process.exit(failures === 0 ? 0 : 1);
