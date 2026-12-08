/**
 * F3 Models + Hardware coherence acceptance check — real-DOM assertions
 * against the live harness.
 * Prereqs: backend :8766 (worktree source), vite dev :5173 pointed at it,
 * Playwright resolvable via NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Scope (frontend-only slice; no backend change, read-only boundary untouched):
 *  - Hardware point-of-use honesty: sample-freshness chip (LIVE/RECENT/STALE),
 *    sampled timestamp, per-metric source tags, derived-rate framing, and
 *    headroom-without-guarantees copy; plus removal of the stray "\n" text node
 *    that e1fa5efe left before the history grid.
 *  - Models page renders coherently with the acquisition panel intact.
 *
 * Limitation (stated, not fabricated): the acquisition stage-honesty track only
 * renders once a preview job exists. Creating one needs an upstream model
 * download whose quantization set fits the destination after a 20 GiB disk
 * reserve; this sandbox's filesystem cannot satisfy that (Q4_K_M ~32.9 GiB +
 * 20 GiB reserve > 36 GiB free), so the preview endpoint returns 409 here.
 * The stage map is a pure function of the six job-API states and is type-checked
 * and built; end-to-end browser evidence is deferred to a host with disk
 * headroom (repro command printed at the end).
 *
 * Screenshots land in docs/autonomous-ui-rework/evidence/f3/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "f3");
mkdirSync(EVIDENCE, { recursive: true });

const api = async (method, url) => {
  const response = await fetch(API + url, { method, headers: { "X-Evo-Request": "1" } });
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status}`);
  return response.json();
};

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}

const health = await api("GET", "/health").catch(() => null);
if (!health) { console.error("harness unreachable"); process.exit(2); }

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

// A — hardware point-of-use honesty at 1440.
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Hardware']").click();
  await page.waitForSelector(".telemetry-grid .metric-card", { timeout: 15000 });
  // let the first probe(s) land so the freshness chip reflects a real sample
  await page.waitForFunction(
    () => !!document.querySelector(".live-indicator") &&
          !/NO SAMPLE/.test(document.querySelector(".live-indicator").textContent || ""),
    { timeout: 15000 });

  const indicator = page.locator(".live-indicator").first();
  const indText = (await indicator.textContent()) || "";
  const indClass = (await indicator.getAttribute("class")) || "";
  check("A1 freshness chip reports a real sample age",
    /LIVE ·|RECENT ·|STALE ·/.test(indText), indText);
  check("A2 freshness chip carries its state class",
    /freshness-(live|recent|stale)/.test(indClass), indClass);
  check("A3 sampled timestamp is shown at point of use",
    /sampled /.test((await page.locator(".telemetry-sampled").textContent()) || ""));

  const sourceCount = await page.locator(".metric-source").count();
  check("A4 every metric card carries a source tag", sourceCount >= 12, `${sourceCount} source tags`);
  const firstSource = (await page.locator(".metric-source").first().textContent()) || "";
  check("A5 GPU metrics attribute to nvidia-smi", firstSource.includes("nvidia-smi"), firstSource);
  const sources = await page.locator(".metric-source").allTextContents();
  check("A6 memory metrics attribute to /proc sources",
    sources.some(s => s.includes("/proc/meminfo")) && sources.some(s => s.includes("PSI")),
    sources.filter(s => s.includes("/proc") || s.includes("PSI")).join(" | "));
  check("A7 derived swap rate is labelled estimated",
    sources.some(s => s.includes("derived")) &&
    (await page.locator(".metric-card", { hasText: "Swap activity" }).textContent()).includes("Estimated rate"));

  const budgetSmall = (await page.locator(".budget-recommendation small").textContent()) || "";
  check("A8 headroom is framed without guarantees",
    budgetSmall.includes("not a reservation or guarantee"), budgetSmall.slice(-60));

  // the stray "\n" text node e1fa5efe left must be gone
  const stray = await page.locator(".telemetry-page").evaluate(el =>
    Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent === "\\n"));
  check("A9 no stray literal \\n text node before the history grid", !stray);

  // b7 invariants we must not have broken
  check("A10 budget recommendation still has exactly one strong",
    (await page.locator(".budget-recommendation strong").count()) === 1);
  check("A11 history charts still render", (await page.locator(".history-chart").count()) >= 10);
  await shot(page, "01-hardware-freshness-1440.png");
  await context.close();
}

// B — models page coherence (acquisition panel intact; stage track needs a job).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".model-workflow-nav", { timeout: 15000 });
  check("B1 models workflow shows three stages",
    (await page.locator(".model-workflow-step").count()) === 3);
  check("B2 acquisition panel is present",
    (await page.locator(".workspace-panel", { hasText: "Qwen4 model acquisition" }).count()) >= 1);
  // the stage track only mounts with a job; confirm it is absent (honest) with
  // no preview, and that no fake stage chips are rendered.
  check("B3 no acquisition stage track without a preview job",
    (await page.locator(".acq-stage-track").count()) === 0);
  await shot(page, "02-models-1440.png");
  await context.close();
}

// C — hardware at mobile 620: freshness chip survives, sampled note yields room.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Hardware']").click();
  await page.waitForSelector(".telemetry-grid .metric-card", { timeout: 15000 });
  await page.waitForFunction(
    () => !!document.querySelector(".live-indicator"), { timeout: 15000 });
  check("C1 freshness chip renders at mobile width",
    (await page.locator(".live-indicator").count()) >= 1);
  const sampledVisible = await page.locator(".telemetry-sampled").isVisible().catch(() => false);
  check("C2 sampled note yields room at mobile", !sampledVisible);
  await shot(page, "03-hardware-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

console.log(`\n${shots.length} screenshots -> ${path.relative(repo, EVIDENCE)}/`);
console.log("Stage-track end-to-end repro (needs disk headroom for the model + 20 GiB reserve):");
console.log("  curl -X POST <backend>/api/v1/hardware/model-acquisitions/preview \\");
console.log("    -H 'Content-Type: application/json' -H 'X-Evo-Request: 1' \\");
console.log("    -d '{\"destination\":\"/path/with/>53GiB-free\",\"quantization\":\"Q4_K_M\"}'");
console.log("  then open Models > prepare a preview; the stage track renders from the job status.");
if (failures > 0) { console.log(`${failures} FAILURES`); process.exit(1); }
console.log("ALL GREEN");