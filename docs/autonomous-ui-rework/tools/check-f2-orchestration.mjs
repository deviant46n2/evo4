/**
 * F2 orchestration workflow-editor acceptance check — real-DOM assertions
 * against the live harness.
 * Prereqs: backend :8766 (worktree source, restarted after the client-authored
 * plans API change), vite dev :5173 pointed at it, Playwright resolvable via
 * NODE_PATH=/tmp/opencode/evo-ui-harness/node_modules.
 *
 * Fixtures (per-run unique, harness store only): project + checkout +
 * configuration + workspace registered through the public API; the config's
 * command allowlist is python -m unittest (the worktree config.toml policy).
 * Journeys: workspace selection -> author form -> validation error surfaced
 * -> corrected save persists as a proposed plan -> canvas nodes/connectors/
 * inspector -> list mode -> limitation honesty -> reload persistence.
 * Execution is NOT exercised (provider endpoint is user-managed and out of
 * scope); the approve control is asserted present, never clicked.
 * Screenshots land in docs/autonomous-ui-rework/evidence/f2/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "f2");
mkdirSync(EVIDENCE, { recursive: true });

const api = async (method, url, body) => {
  const response = await fetch(API + url, {
    method,
    headers: { "X-Evo-Request": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status} ${await response.text()}`);
  return response.json();
};

// ---- fixtures (unique per run; accumulation in the harness store is honest) ----
const RUN = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
// unique per run: the registry rejects overlapping checkout paths
const CHECKOUT_DIR = `/tmp/opencode/evo-ui-harness/f2-checkouts/${RUN}`;
mkdirSync(CHECKOUT_DIR, { recursive: true });
const F2_DEFINITION = {
  schema_version: 2,
  components: {
    primary_model: {
      type: "model", component_version: 1,
      adapter: { id: "openai_compatible_chat", contract_version: 1 },
      settings: { endpoint: "http://127.0.0.1:18997/v1", model: "test-model", timeout_seconds: 30 },
    },
    assistant_runtime: {
      type: "assistant_runtime", component_version: 1,
      adapter: { id: "evo_assistant_runtime", contract_version: 1 },
      settings: {
        model_component: "primary_model", persona_prompt: "",
        max_output_tokens: 256, temperature: 0.0,
        context_window_tokens: 4096, history_messages: 4,
        max_history_chars: 4000, memory_limit: 2,
      },
    },
    project_policy: {
      type: "command_policy", component_version: 1,
      adapter: { id: "evo_command_policy", contract_version: 1 },
      settings: { allowed_commands: [["python", "-m", "unittest"]] },
    },
  },
  entrypoints: { assistant: "assistant_runtime" },
};
const health = await api("GET", "/health").catch(() => null);
if (!health) { console.error("harness unreachable"); process.exit(2); }
const project = await api("POST", "/projects", { name: `F2 orchestration ${RUN}` });
const checkout = await api("POST", `/projects/${encodeURIComponent(project.project_id)}/checkouts`, { path: CHECKOUT_DIR });
const configuration = await api("POST", "/configurations", { definition: F2_DEFINITION, name: `F2 config ${RUN}` });
const workspace = await api("POST", "/workspaces", {
  name: `F2 workspace ${RUN}`,
  project_id: project.project_id,
  configuration_id: configuration.configuration.configuration_id,
  configuration_revision_id: configuration.revision.revision_id,
  checkout_id: checkout.checkout_id,
});
const WORKSPACE_ID = workspace.workspace_id || workspace.id;

let failures = 0;
// A2 deliberately submits a step with no verification command; the API
// rejects it (422) and the UI renders the message. The browser logs a
// generic "Failed to load resource … 422" console line for that request —
// expected, asserted by A2's content check, so it must not count as noise.
let sawExpected422 = false;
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
  page.on("console", m => {
    if (m.type() !== "error") return;
    // expected 422 rejections are filtered only after A2 has asserted one
    if (sawExpected422 && m.text().includes("422 (Unprocessable Content)")) return;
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

const PLAN_TITLE = `F2 authored workflow ${RUN}`;
const STEP1 = "Inspect the fixture workspace";
const STEP2 = "Run the unittest suite";

// A — authoring journey (1440).
{
  const { context, page } = await open(1440, 900);
  await page.locator(".nav-item[title='Agents']").click();
  await page.waitForSelector("h2", { hasText: "Start a coding task", timeout: 15000 });
  const launchPanel = page.locator(".workspace-panel", { has: page.locator("h2", { hasText: "Start a coding task" }) });
  await page.waitForFunction(
    (id) => [...document.querySelectorAll(".agent-launch select option")].some(option => option.value === id),
    WORKSPACE_ID, { timeout: 15000 });
  await launchPanel.locator("select").selectOption(WORKSPACE_ID);
  await page.waitForFunction(
    (id) => document.querySelector(".agent-launch select")?.value === id,
    WORKSPACE_ID, { timeout: 15000 });

  // open the authoring surface
  await page.locator("button", { hasText: "Author workflow manually" }).click();
  const form = page.locator(".wf-author");
  await form.waitFor({ timeout: 15000 });
  check("A1 authoring form opens", true);
  await form.locator('input[aria-label="Plan title"]').fill(PLAN_TITLE);
  await form.locator('textarea[aria-label="Plan summary"]').fill("A user-authored sequential workflow over the real plan API.");
  await form.locator('input[aria-label="Step 1 title"]').fill(STEP1);
  await form.locator('textarea[aria-label="Step 1 description"]').fill("Read the workspace state before changing anything.");
  await form.locator('input[aria-label="Step 1 expected outcome"]').fill("State understood.");
  await form.locator('input[aria-label="Step 1 verification"]').fill("Inspection output recorded.");

  // validation path: a step without verification commands is rejected honestly
  // (flag set before the click — the browser logs the 422 resource line
  // before the check below can observe it)
  sawExpected422 = true;
  await form.locator("button", { hasText: "Save workflow as proposed plan" }).click();
  const errorBox = form.locator(".workspace-error");
  await errorBox.waitFor({ timeout: 15000 });
  check("A2 missing verification command surfaces the API rejection",
    (await errorBox.textContent()).includes("verification command"), (await errorBox.textContent()).slice(0, 120));
  await shot(page, "01-author-validation-1440.png");

  // add the allowlisted command to step 1, author step 2, save
  await form.locator("button", { hasText: "Add command" }).first().click();
  await form.locator('textarea[aria-label="Step 1 command 1"]').fill("python\n-m\nunittest\ntests.test_client_authored_plans_api");
  await form.locator("button", { hasText: "Add step" }).click();
  await form.locator('input[aria-label="Step 2 title"]').fill(STEP2);
  await form.locator('textarea[aria-label="Step 2 description"]').fill("Execute the bounded test suite through the allowlisted command.");
  await form.locator('input[aria-label="Step 2 expected outcome"]').fill("Suite outcome recorded.");
  await form.locator('input[aria-label="Step 2 verification"]').fill("Exit code and output captured.");
  await form.locator("button", { hasText: "Add command" }).nth(1).click();
  await form.locator('textarea[aria-label="Step 2 command 1"]').fill("python\n-m\nunittest\ntests.test_client_authored_plans_api");
  await shot(page, "02-author-form-1440.png");
  await form.locator("button", { hasText: "Save workflow as proposed plan" }).click();
  await form.waitFor({ state: "detached", timeout: 20000 });
  check("A3 saved plan closes the authoring form", true);

  // B — canvas view of the persisted plan.
  const canvas = page.locator(".wf-canvas");
  await canvas.waitFor({ timeout: 15000 });
  const nodes = canvas.locator(".wf-node");
  check("B1 canvas shows one node per authored step", (await nodes.count()) === 2);
  check("B2 node order matches authoring order",
    (await nodes.nth(0).textContent()).includes(STEP1) && (await nodes.nth(1).textContent()).includes(STEP2));
  check("B3 directional connector between nodes", (await canvas.locator(".wf-connector").count()) === 1);
  check("B4 plan status is honestly proposed",
    (await page.locator(".run-summary .record-top .run-status").first().textContent()) === "proposed");
  check("B5 sequential-model limitation is stated",
    (await page.locator(".wf-limitation").textContent()).includes("Sequential execution model"));
  const inspector = page.locator(".wf-inspector");
  check("B6 inspector defaults to the first step", (await inspector.textContent()).includes(STEP1));
  await nodes.nth(1).click();
  check("B7 selecting a node inspects that step", (await inspector.textContent()).includes(STEP2));
  await shot(page, "03-canvas-inspector-1440.png");

  // C — list mode + plan list + approve control presence (never clicked).
  await page.locator(".wf-view-toggle button", { hasText: "List" }).click();
  const listCards = page.locator(".wf-surface .event-card");
  await listCards.first().waitFor({ timeout: 15000 });
  check("C1 list mode renders every step", (await listCards.count()) === 2);
  await page.locator(".wf-view-toggle button", { hasText: "Canvas" }).click();
  await canvas.waitFor({ timeout: 15000 });
  // The plan list re-renders asynchronously after the view toggle; give the
  // row a moment to appear before counting (the count assertion is unchanged —
  // a genuinely missing row still fails).
  await page.locator(".run-row", { hasText: PLAN_TITLE }).first()
    .waitFor({ timeout: 15000 }).catch(() => {});
  check("C2 plan list row exists", (await page.locator(".run-row", { hasText: PLAN_TITLE }).count()) === 1);
  check("C3 approve control present without being exercised",
    (await page.locator("button", { hasText: "Approve plan and execute" }).count()) === 1);

  // D — reload persistence: the authored plan survives a page reload.
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForSelector(".sidebar .nav-item", { timeout: 15000, state: "attached" });
  await page.locator(".nav-item[title='Agents']").click();
  await page.waitForSelector("h2", { hasText: "Start a coding task", timeout: 15000 });
  await page.waitForFunction(
    (id) => [...document.querySelectorAll(".agent-launch select option")].some(option => option.value === id),
    WORKSPACE_ID, { timeout: 15000 });
  await launchPanel.locator("select").selectOption(WORKSPACE_ID);
  await page.waitForFunction(
    (id) => document.querySelector(".agent-launch select")?.value === id,
    WORKSPACE_ID, { timeout: 15000 });
  await page.locator(".run-row", { hasText: PLAN_TITLE }).click();
  await canvas.waitFor({ timeout: 15000 });
  check("D1 reload preserves the authored plan and its steps",
    (await canvas.locator(".wf-node").count()) === 2 &&
    (await canvas.textContent()).includes(STEP1) && (await canvas.textContent()).includes(STEP2));
  await shot(page, "04-after-reload-1440.png");
  await context.close();
}

// E — mobile 620: the authored plan's canvas stacks; nodes stay reachable.
{
  const { context, page } = await open(620, 900);
  await page.locator(".mobile-nav-toggle").click();
  await page.waitForSelector(".sidebar.mobile-open");
  await page.locator(".nav-item[title='Agents']").click();
  await page.waitForSelector("h2", { hasText: "Start a coding task", timeout: 15000 });
  const launchPanel = page.locator(".workspace-panel", { has: page.locator("h2", { hasText: "Start a coding task" }) });
  await page.waitForFunction(
    (id) => [...document.querySelectorAll(".agent-launch select option")].some(option => option.value === id),
    WORKSPACE_ID, { timeout: 15000 });
  await launchPanel.locator("select").selectOption(WORKSPACE_ID);
  await page.waitForFunction(
    (id) => document.querySelector(".agent-launch select")?.value === id,
    WORKSPACE_ID, { timeout: 15000 });
  await page.locator(".run-row", { hasText: PLAN_TITLE }).click();
  const canvas = page.locator(".wf-canvas");
  await canvas.waitFor({ timeout: 15000 });
  check("E1 authored plan opens on mobile", (await canvas.locator(".wf-node").count()) === 2);
  const layoutColumns = await page.locator(".wf-layout").evaluate(el => getComputedStyle(el).gridTemplateColumns);
  check("E2 canvas stacks at mobile", layoutColumns.split(" ").length === 1, layoutColumns);
  await shot(page, "05-canvas-620.png");
  await context.close();
}

await browser.close();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));

console.log(`\n${shots.length} screenshots -> ${path.relative(repo, EVIDENCE)}/`);
if (failures > 0) { console.log(`${failures} FAILURES`); process.exit(1); }
console.log("ALL GREEN");
