// Baseline capture for the Evo UI recovery audit.
// Target: worktree vite dev server on :5173, harness backend on :8766.
// Never touches the user's running instance (:8765/:4173).
const { chromium } = require("playwright");
const fs = require("fs");

const BASE = "http://127.0.0.1:5173";
const OUT = "/tmp/opencode/evo-ui-harness/shots/baseline";

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const results = { consoleErrors: [], pageErrors: [], failedRequests: [], screenshots: [] };

  async function newPage(width, height) {
    const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
    const page = await context.newPage();
    page.on("console", m => { if (m.type() === "error") results.consoleErrors.push(`[${width}x${height}] ` + m.text().slice(0, 300)); });
    page.on("pageerror", e => results.pageErrors.push(`[${width}x${height}] ` + String(e).slice(0, 300)));
    page.on("requestfailed", r => results.failedRequests.push(`[${width}x${height}] ` + r.url().slice(0, 160) + " :: " + (r.failure() && r.failure().errorText)));
    return { context, page };
  }

  async function shot(page, name) {
    const path = `${OUT}/${name}.png`;
    await page.screenshot({ path });
    results.screenshots.push(path);
    console.log("shot:", name);
  }

  const { page } = await newPage(1440, 900);
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".app-shell", { timeout: 15000 });
  await page.waitForTimeout(1200); // health poll + lists settle
  await shot(page, "01-welcome-global-1440");

  // Open a global conversation from the sidebar history.
  const histItems = page.locator(".history-item");
  if (await histItems.count() > 0) {
    await histItems.first().click();
    await page.waitForTimeout(800);
    await shot(page, "02-conversation-open-1440");
  } else {
    console.log("WARN: no conversation history items found");
  }

  // Conversation action menu (···) on the first history row.
  const menuTrigger = page.locator(".history-row .project-action-menu-trigger").first();
  if (await menuTrigger.count() > 0) {
    await menuTrigger.click();
    await page.waitForTimeout(300);
    await shot(page, "03-conversation-menu-1440");
    await page.keyboard.press("Escape");
    await page.mouse.click(700, 500); // dismiss
    await page.waitForTimeout(200);
  }

  // Expand first project in sidebar.
  const projTrigger = page.locator(".project-navigation-trigger").first();
  if (await projTrigger.count() > 0) {
    await projTrigger.click();
    await page.waitForTimeout(400);
    await shot(page, "04-project-expanded-1440");
  }

  // Project wizard dialog.
  const newProjectBtn = page.locator('.projects-navigation-heading button[aria-label="Create project"]');
  if (await newProjectBtn.count() > 0) {
    await newProjectBtn.click();
    await page.waitForTimeout(300);
    await shot(page, "05-project-wizard-1440");
    await page.locator('.project-wizard button[aria-label="Close project wizard"]').click();
    await page.waitForTimeout(200);
  }

  // Top-level nav views.
  const navViews = [
    ["Agents", "06-activity-1440"],
    ["Memory", "07-memory-1440"],
    ["Models", "08-models-1440"],
    ["Hardware", "09-hardware-1440"],
  ];
  for (const [title, name] of navViews) {
    const btn = page.locator(`.sidebar .nav-item[title="${title}"]`).first();
    if (await btn.count() > 0) {
      await btn.click();
      await page.waitForTimeout(900);
      await shot(page, name);
    } else console.log("WARN: nav item not found:", title);
  }

  // More tools group.
  const moreSummary = page.locator(".sidebar-more-tools summary");
  if (await moreSummary.count() > 0) {
    await moreSummary.click();
    await page.waitForTimeout(200);
    const moreViews = [
      ["Experiments", "10-experiments-1440"],
      ["AI Configurations", "11-configurations-1440"],
      ["Workspaces", "12-workspaces-1440"],
    ];
    for (const [title, name] of moreViews) {
      const btn = page.locator(`.sidebar .nav-item[title="${title}"]`).first();
      if (await btn.count() > 0) {
        await btn.click();
        await page.waitForTimeout(900);
        await shot(page, name);
      } else console.log("WARN: more-tools item not found:", title);
    }
  }

  // Settings.
  const settingsBtn = page.locator('.sidebar .nav-item[title="Settings"]').first();
  if (await settingsBtn.count() > 0) {
    await settingsBtn.click();
    await page.waitForTimeout(900);
    await shot(page, "13-settings-1440");
  }

  // Back to chat for smaller viewports.
  await page.locator('.conversations-navigation-heading button[aria-label="Conversations"]').first().click();
  await page.waitForTimeout(500);

  await page.context().close();

  // 1280x800 pass.
  const p1280 = await newPage(1280, 800);
  await p1280.page.goto(BASE, { waitUntil: "domcontentloaded" });
  await p1280.page.waitForSelector(".app-shell", { timeout: 15000 });
  await p1280.page.waitForTimeout(1000);
  const items1280 = p1280.page.locator(".history-item");
  if (await items1280.count() > 0) { await items1280.first().click(); await p1280.page.waitForTimeout(700); }
  await shot(p1280.page, "14-conversation-1280");
  await p1280.context.close();

  // 1024x768 pass.
  const p1024 = await newPage(1024, 768);
  await p1024.page.goto(BASE, { waitUntil: "domcontentloaded" });
  await p1024.page.waitForSelector(".app-shell", { timeout: 15000 });
  await p1024.page.waitForTimeout(1000);
  await shot(p1024.page, "15-welcome-1024");
  await p1024.context.close();

  // 820x1180 tablet pass (mobile nav expected).
  const p820 = await newPage(820, 1180);
  await p820.page.goto(BASE, { waitUntil: "domcontentloaded" });
  await p820.page.waitForSelector(".app-shell", { timeout: 15000 });
  await p820.page.waitForTimeout(1000);
  await shot(p820.page, "16-welcome-820");
  const mobileToggle = p820.page.locator(".mobile-nav-toggle");
  if (await mobileToggle.count() > 0 && await mobileToggle.isVisible().catch(() => false)) {
    await mobileToggle.click();
    await p820.page.waitForTimeout(400);
    await shot(p820.page, "17-mobile-nav-820");
  } else console.log("INFO: mobile nav toggle not visible at 820px");
  await p820.context.close();

  await browser.close();
  fs.writeFileSync(`${OUT}/capture-results.json`, JSON.stringify(results, null, 2));
  console.log("\n=== SUMMARY ===");
  console.log("screenshots:", results.screenshots.length);
  console.log("console errors:", results.consoleErrors.length);
  results.consoleErrors.slice(0, 10).forEach(e => console.log("  CE:", e));
  console.log("page errors:", results.pageErrors.length);
  results.pageErrors.slice(0, 10).forEach(e => console.log("  PE:", e));
  console.log("failed requests:", results.failedRequests.length);
  results.failedRequests.slice(0, 10).forEach(e => console.log("  FR:", e));
})().catch(e => { console.error("FATAL:", e); process.exit(1); });