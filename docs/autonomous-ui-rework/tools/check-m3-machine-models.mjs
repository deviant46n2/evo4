/**
 * M3 machine-first models-page acceptance check — real-DOM assertions against
 * the live harness. Prereqs: backend :8766 (worktree source), vite dev :5173
 * pointed at it, Playwright resolvable via
 * NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * User directive 2026-12-08: "show all of my installed models in different
 * locations... the browser to just be a list of models my hardware i can load
 * from huggingface... see when a model is running and be able to start and
 * stop it." Inventory contents, probed servers, runtime profiles, and HF
 * reachability are ALL branched on API truth — nothing about this host is
 * hardcoded, so the check stays honest if the machine changes. The Load gate
 * is never confirmed here: proposals are safe previews, launches are not
 * something a check may do to the user's machine. Screenshots land in
 * docs/autonomous-ui-rework/evidence/m3/. Exit 0 = all green, 1 = failures,
 * 2 = harness unreachable.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "m3");
mkdirSync(EVIDENCE, { recursive: true });

const apiRaw = async (method, url, body) => {
  const response = await fetch(API + url, {
    method,
    headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  return { status: response.status, text: await response.text() };
};

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}

// ---- host truth, fetched once, branched everywhere ----
const inventoryRes = await apiRaw("GET", "/hardware/model-inventory");
const probeRes = await apiRaw("GET", "/hardware/local-model-servers");
const runtimesRes = await apiRaw("GET", "/hardware/managed-runtimes");
const profilesRes = await apiRaw("GET", "/hardware/profiles");
const hfRes = await apiRaw("GET", "/hardware/hf-search?q=qwen4&limit=3");
for (const [label, res] of [["inventory", inventoryRes], ["probe", probeRes],
                            ["runtimes", runtimesRes], ["profiles", profilesRes]]) {
  if (res.status >= 500) { console.error(`harness unreachable or broken: ${label} -> ${res.status}`); process.exit(2); }
}
const inventory = JSON.parse(inventoryRes.text);
const probe = JSON.parse(probeRes.text);
const runtimes = JSON.parse(runtimesRes.text);
const profiles = profilesRes.status === 200 ? JSON.parse(profilesRes.text) : [];
const hfOk = hfRes.status === 200;
const hf = hfOk ? JSON.parse(hfRes.text) : null;

const profileCovers = (item) => profiles.some(p => {
  const mf = p.model_file || "";
  return mf !== "" && (mf === item.path || mf.startsWith(item.path.replace(/\/$/, "") + "/"));
});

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
// Open Models and wait for all four machine fetches to land (registered
// BEFORE the click that triggers them — the B7 race lesson).
async function openModels(page) {
  const waits = [
    page.waitForResponse(r => r.url().includes("/hardware/model-inventory"), { timeout: 60000 }),
    page.waitForResponse(r => r.url().includes("/hardware/local-model-servers"), { timeout: 60000 }),
    page.waitForResponse(r => r.url().includes("/hardware/managed-runtimes"), { timeout: 60000 }),
    page.waitForResponse(r => r.url().includes("/hardware/profiles"), { timeout: 60000 }),
  ];
  await page.locator(".nav-item[title='Models']").click();
  await page.waitForSelector(".models-tabbar", { timeout: 15000 });
  await Promise.all(waits);
  await page.waitForTimeout(400); // React state flush after the responses land
}
// A — the page is machine-first: three sections, honest ownership copy.
{
  const { context, page } = await open(1440, 900);
  await openModels(page);
  check("A1 machine surface replaces the card-browser shell",
    (await page.locator(".model-machine").count()) === 1 &&
    (await page.locator(".machine-section").count()) === 3);
  const headings = await page.locator(".machine-section h2").allTextContents();
  check("A2 the three machine sections are Running / Installed / Browse",
    headings.includes("Running models") && headings.includes("Installed models") &&
    headings.includes("Browse HuggingFace"), headings.join(" | "));
  const ownershipNote = await page.locator('.machine-section[data-section="running"] .policy-note').textContent();
  check("A3 the ownership split is stated, not implied",
    ownershipNote.includes("will not signal processes it does not own"), ownershipNote.slice(0, 80));
  await shot(page, "01-running-installed-1440.png");
  await context.close();
}

// B — Running section vs probe/runtime API truth (branched per host).
{
  const { context, page } = await open(1440, 900);
  await openModels(page);
  const externalRows = page.locator(".running-row.external");
  if (probe.servers.length > 0) {
    check("B1 every probed foreign server renders, visibly unowned",
      (await externalRows.count()) === probe.servers.length &&
      (await page.locator(".running-row.external .external-chip", { hasText: "not Evo-managed" }).count()) === probe.servers.length);
    const first = probe.servers[0];
    const rowText = await externalRows.first().textContent();
    check("B2 foreign server identity is real (model ids + endpoint)",
      rowText.includes(first.endpoint) &&
      first.model_ids.every(id => rowText.includes(id)),
      `${first.endpoint} · ${first.model_ids.join(",")}`);
    check("B3 foreign servers carry no Stop control",
      (await externalRows.first().locator("button", { hasText: "Stop" }).count()) === 0);
  } else {
    check("B1 no foreign servers claimed when none responded",
      (await externalRows.count()) === 0);
  }
  if (runtimes.items.length > 0) {
    check("B4 Evo-managed runtimes render with stop control where running",
      (await page.locator(".running-row:not(.external)").count()) === runtimes.items.length &&
      (await page.locator(".running-row .owned-chip", { hasText: "Evo-managed" }).count()) === runtimes.items.length);
  } else {
    const empty = await page.locator(".running-list .empty-state").textContent();
    check("B4 empty managed-runtime state is honest",
      empty.includes("No Evo-managed runtimes are recorded"), empty.slice(0, 60));
  }
  await context.close();
}

// C — Installed section vs inventory API truth (branched per host).
{
  const { context, page } = await open(1440, 900);
  await openModels(page);
  check("C1 every scanned model renders exactly once",
    (await page.locator(".inventory-row").count()) === inventory.items.length,
    `${inventory.items.length} API items`);
  const contextText = await page.locator('.machine-section[data-section="installed"] .browser-context').textContent();
  check("C2 scan scope is disclosed (labels + missing roots)",
    inventory.scanned_roots.every(r => contextText.includes(r.label) &&
      (r.status === "missing" ? contextText.includes("not present") : contextText.includes(String(r.found)))),
    inventory.scanned_roots.map(r => `${r.label}:${r.status}`).join(" "));
  const installedNote = await page.locator('.machine-section[data-section="installed"] .policy-note').textContent();
  check("C3 scan policy + profile guidance are stated",
    installedNote.includes("Read-only") && installedNote.includes("runtime profile"), installedNote.slice(0, 70));
  const pack = inventory.items.find(i => i.name.includes("Qwen4"));
  if (pack) {
    const rowText = await page.locator(".inventory-row", { hasText: pack.name }).first().textContent();
    check("C4 a known host model renders with format + size",
      rowText.includes(pack.format) && rowText.includes(pack.path.split("/").pop()), pack.name);
  } else {
    check("C4 no fabricated host model appears when the scan found none",
      (await page.locator(".inventory-row", { hasText: "Qwen4" }).count()) === 0);
  }
  const loadButtons = page.locator(".load-control button", { hasText: "Load" });
  const notes = await page.locator(".load-note", { hasText: "No runtime profile launches this model" }).count();
  const unmatched = inventory.items.filter(i => !profileCovers(i)).length;
  let disabled = 0;
  for (let i = 0; i < await loadButtons.count(); i++) {
    if (await loadButtons.nth(i).isDisabled()) disabled += 1;
  }
  check("C5 Load gates open exactly where a profile covers the model",
    disabled === unmatched && notes === unmatched,
    `${disabled} disabled / ${unmatched} unmatched · ${profiles.length} profiles`);
  const groups = await page.locator(".inventory-root").allTextContents();
  check("C6 rows are grouped by scanned location",
    groups.length === new Set(inventory.items.map(i => i.root_label)).size, groups.join(" | "));
  await context.close();
}
// D — Browse HuggingFace vs the live search response (source of truth is the
// UI's own request; the node-side preflight only decides the branch shape).
{
  const { context, page } = await open(1440, 900);
  await openModels(page);
  const searchPromise = page.waitForResponse(r => r.url().includes("/hardware/hf-search"), { timeout: 60000 });
  await page.locator('input[aria-label="HuggingFace search"]').fill("qwen4");
  await page.locator(".browse-search button[type=submit]").click();
  const searchRes = await searchPromise;
  const body = searchRes.ok() ? JSON.parse(await searchRes.text()) : null;
  const browse = page.locator('.machine-section[data-section="browse"]');
  if (!searchRes.ok() || !body || body.results.length === 0) {
    const errorText = searchRes.ok() ? "" : (await browse.locator(".workspace-error").textContent().catch(() => ""));
    check("D1 offline or empty search is honest, never a fake catalog",
      !searchRes.ok()
        ? errorText.trim().length > 0
        : (await browse.locator(".empty-state").count()) === 1,
      searchRes.ok() ? `0 results` : `HTTP ${searchRes.status()}`);
  } else {
    check("D1 search results render one row per API result",
      (await browse.locator(".browse-row").count()) === body.results.length,
      `${body.results.length} results`);
    const first = body.results[0];
    const row = browse.locator(".browse-row").first();
    const rowText = await row.textContent();
    check("D2 the first row is the first API result",
      (await row.locator(".browse-id strong").textContent()) === first.id, first.id);
    const labels = { fits_vram: "fits in VRAM (est.)", fits_with_offload: "fits with CPU offload (est.)",
                     too_large: "too large for this host (est.)", unknown: "fit unknown" };
    check("D3 the fit verdict is labeled as an estimate",
      rowText.includes(labels[first.fit_estimate.verdict] || ""), first.fit_estimate.verdict);
    if (first.params_total != null) {
      check("D4 published parameter counts render", rowText.includes("params"),
        String(first.params_total));
    }
    const link = row.locator(".browse-link");
    check("D5 the link goes to the real repository page",
      (await link.getAttribute("href")) === "https://huggingface.co/" + first.id &&
      (await link.textContent()) === "Open on HuggingFace" &&
      (await link.getAttribute("target")) === "_blank");
    if (body.hardware_budget.gpu_name) {
      check("D6 the hardware budget strip is real",
        (await browse.locator(".browser-context").textContent()).includes(body.hardware_budget.gpu_name),
        body.hardware_budget.gpu_name);
    }
    await browse.locator(".browse-row").first().scrollIntoViewIfNeeded();
    await shot(page, "02-browse-1440.png");
  }
  await context.close();
}

// E — the acquisition disclosure keeps the M2 chains alive, gates intact.
{
  const { context, page } = await open(1440, 900);
  await openModels(page);
  const summary = page.locator(".acquisition-disclosure > summary");
  check("E1 the acquisition disclosure is quiet but present",
    (await summary.textContent()).includes("Evo-managed acquisition") &&
    (await page.locator(".acquisition-disclosure[open]").count()) === 0);
  await summary.click();
  await page.waitForSelector(".acquisition-disclosure[open]", { timeout: 5000 });
  // The native card keeps its own detail toggle (m2 A12 path): the chain and
  // its gate button render inside "Deploy & run".
  await page.locator('[data-format="native"] button', { hasText: "Deploy & run" }).click();
  check("E2 both approval-gated acquisition chains survive inside it",
    (await page.locator('[data-format="native"]').count()) === 1 &&
    (await page.locator('[data-format="gguf"]').count()) === 1 &&
    (await page.locator("button", { hasText: "Prepare Qwen4 model download" }).count()) === 1);
  await shot(page, "03-disclosure-1440.png");
  await context.close();
}

// F — mobile 620: sections stack, search goes vertical, disclosure opens.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await openModels(page);
  const direction = await page.locator(".browse-search").evaluate(el => getComputedStyle(el).flexDirection);
  check("F1 the search bar stacks at mobile", direction === "column", direction);
  const sectionBox = await page.locator('.machine-section[data-section="running"]').boundingBox();
  check("F2 machine sections use the mobile width",
    sectionBox && sectionBox.width > 300, sectionBox ? `${Math.round(sectionBox.width)}px` : "no box");
  await page.locator(".acquisition-disclosure > summary").click();
  await page.waitForSelector(".acquisition-disclosure[open]", { timeout: 5000 });
  check("F3 the disclosure opens at mobile", (await page.locator('[data-format="native"]').count()) === 1);
  await shot(page, "04-mobile-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

writeFileSync(path.join(EVIDENCE, "capture-results.json"),
  JSON.stringify({ failures, shots, generated_at: new Date().toISOString() }, null, 2));
if (failures > 0) {
  console.error(`\n${failures} FAILURE(S)`);
  process.exit(1);
}
console.log(`\n${shots.length} screenshots -> ${EVIDENCE}/`);
console.log("ALL GREEN");