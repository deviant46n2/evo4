/**
 * B8 closing acceptance check — final capture set + cross-cutting enforcement:
 *   - the 10px type floor is asserted at RUNTIME on every visible text element
 *     (not just the stylesheet), at desktop (1440), rail (800) and drawer (620);
 *   - the primary shell and one workspace are captured at each width;
 *   - zero console/page errors at all widths.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 * Read-only: no fixtures are created, so repeat runs are safe.
 * Screenshots land in docs/autonomous-ui-rework/evidence/b8/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "b8");
mkdirSync(EVIDENCE, { recursive: true });

const probe = await fetch(API + "/hardware/current", { headers: { "X-Evo-Request": "1" } });
if (!probe.ok) { console.error("harness unreachable: GET /hardware/current"); process.exit(2); }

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

/**
 * Runtime type-floor scan: every visible element owning a direct non-empty
 * text node must compute to >= 10px. Icon-only collapsed states hide their
 * labels via display:none on the wrapper (no client rects) or aria-hidden,
 * so they never reach this scan; font-size:0 icon glyphs are excluded only
 * when the element itself carries no visible text.
 */
async function typeFloorScan(page) {
  return page.evaluate(() => {
    const out = [];
    for (const el of document.querySelectorAll("body *")) {
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.opacity === "0") continue;
      if (!el.getClientRects().length) continue;
      if (el.closest("[aria-hidden='true']")) continue;
      const directText = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
      if (!directText) continue;
      const size = parseFloat(cs.fontSize);
      // font-size:0 is the established icon-only hide (rail nav-items, collapsed
      // sidebar chrome — accessible names come from aria-label/title), not a
      // type-floor violation; the floor applies to rendered text (0 < size < 10).
      if (size > 0 && size < 10) {
        const cls = (typeof el.className === "string" ? el.className : "").trim().split(/\s+/)[0] || el.tagName.toLowerCase();
        out.push(`${cls}=${size}px`);
      }
    }
    return [...new Set(out)].slice(0, 8);
  });
}

async function nav(page, title) {
  if (await page.locator(".mobile-nav-toggle").isVisible()) {
    await page.locator(".mobile-nav-toggle").click();
    await page.waitForSelector(".sidebar.mobile-open", { timeout: 5000 });
  }
  const item = page.locator(`.nav-item[title='${title}']`);
  if (!(await item.isVisible()) && !(await page.locator(".sidebar-more-tools").evaluate(el => el.open))) {
    await page.locator(".sidebar-more-tools > summary").click();
  }
  await item.click();
}

const WIDTHS = [
  [1440, "desktop"],
  [800, "rail"],
  [620, "drawer"],
];

for (const [width, mode] of WIDTHS) {
  const { context, page } = await open(width, 900);

  // 1 — chat shell at this width.
  await page.waitForTimeout(400);
  const shellFloor = await typeFloorScan(page);
  check(`S${width} chat shell honours the 10px type floor`, shellFloor.length === 0, shellFloor.join(", ") || "clean");
  await shot(page, `01-chat-shell-${width}.png`);

  // 2 — drawer open capture at mobile widths only.
  if (mode === "drawer") {
    await page.locator(".mobile-nav-toggle").click();
    await page.waitForSelector(".sidebar.mobile-open", { timeout: 5000 });
    await page.waitForTimeout(300);
    const drawerFloor = await typeFloorScan(page);
    check("S620 open drawer honours the 10px type floor", drawerFloor.length === 0, drawerFloor.join(", ") || "clean");
    await shot(page, "02-drawer-open-620.png");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
  }

  // 3 — one workspace view; at rail widths text-only sections may be hidden,
  // so the nav target must be visible (or reachable via the disclosure).
  await nav(page, "Settings");
  await page.waitForSelector(".workspace-heading h1", { timeout: 15000 });
  await page.waitForTimeout(400);
  const wsFloor = await typeFloorScan(page);
  check(`S${width} workspace view honours the 10px type floor`, wsFloor.length === 0, wsFloor.join(", ") || "clean");
  check(`S${width} workspace heading renders`,
    (await page.locator(".workspace-heading h1").textContent()) === "Settings");
  await shot(page, `03-workspace-${width}.png`);

  await context.close();
}

check("Z1 zero console/page errors at all widths", consoleErrors.length === 0, consoleErrors.slice(0, 4).join(" | ") || "clean");

writeFileSync(path.join(EVIDENCE, "capture-results.json"), JSON.stringify({
  ranAt: new Date().toISOString(),
  widths: WIDTHS.map(([w]) => w),
  screenshots: shots,
  consoleErrors,
  failures,
}, null, 2));

await browser.close();
console.log(`\n${shots.length} screenshots -> docs/autonomous-ui-rework/evidence/b8/`);
if (failures) { console.log(`${failures} FAILURE(S)`); process.exit(1); }
console.log("ALL GREEN");
