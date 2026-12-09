/**
 * M5 running-model connections check — the top-right dropdown can connect
 * Evo chat to a running local model server. Real DOM + real chat completion
 * through Evo's own /api/v1/chat endpoint. This check intentionally changes
 * the harness session connection (that is the capability being delivered);
 * it never starts or stops a model. Screenshots: evidence/m5/.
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
const EVIDENCE = path.join(repo, "docs", "autonomous-ui-rework", "evidence", "m5");
mkdirSync(EVIDENCE, { recursive: true });

let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}
const getJSON = async (url) => {
  const response = await fetch(API + url, { headers: { "X-Evo-Request": "1" } });
  return { status: response.status, body: await response.json().catch(() => null) };
};
const probeRes = await getJSON("/hardware/model-connections");
if (probeRes.status >= 500) { console.error(`harness broken: ${probeRes.status}`); process.exit(2); }
const candidate = (probeRes.body?.candidates || [])[0];

const browser = await chromium.launch();
const consoleErrors = [];
const shots = [];
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
page.on("console", m => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", e => consoleErrors.push(e.message));
page.on("dialog", d => void d.accept()); // the Connect confirmation is part of the gate
await page.goto(UI, { waitUntil: "domcontentloaded" });
await page.waitForSelector(".model-pill", { timeout: 15000 });

// A — the dropdown lists running model APIs from the probe.
await page.locator(".model-pill").click();
await page.waitForSelector(".model-connections", { timeout: 15000 });
await page.waitForFunction(() => document.querySelectorAll(".model-connection-row").length > 0,
  { timeout: 20000 }).catch(() => {});
const rows = page.locator(".model-connection-row");
if (candidate) {
  check("A1 the running server is offered as a connection",
    (await rows.count()) >= 1 &&
    (await page.locator(".model-connection-row", { hasText: candidate.model_id }).count()) === 1,
    `${candidate.model_id} @ ${candidate.endpoint}`);
  check("A2 ownership is disclosed next to the candidate",
    (await rows.first().textContent()).includes("not started by Evo"));
  await page.screenshot({ path: path.join(EVIDENCE, "01-candidates-1440.png") });
  shots.push("01-candidates-1440.png");

  // B — connecting changes the pill and the health record (session-scoped).
  const target = page.locator(".model-connection-row", { hasText: candidate.model_id });
  const connectButton = target.locator("button", { hasText: "Connect" });
  if (await connectButton.count() === 1) {
    await connectButton.click();
    await page.waitForFunction(model =>
      document.querySelector(".model-pill")?.textContent?.includes(model), candidate.model_id,
      { timeout: 20000 });
  } else {
    check("B0 already connected from a prior run", true, "session retained the connection");
  }
  const health = await getJSON("/health");
  check("B1 health reports the selected model", health.body?.model === candidate.model_id,
    `${health.body?.model} · ${health.body?.endpoint}`);
  check("B2 the endpoint is the verified loopback server root",
    health.body?.endpoint === candidate.source && health.body?.provider === "openai_compatible",
    health.body?.endpoint);
  check("B3 the active row is marked Connected",
    (await page.locator(".model-connection-active", { hasText: "Connected" }).count()) >= 1);
  await page.screenshot({ path: path.join(EVIDENCE, "02-connected-1440.png") });
  shots.push("02-connected-1440.png");

  // C — the real proof: a chat completion routed by Evo to that server.
  const response = await fetch(API + "/chat", {
    method: "POST", headers: { "Content-Type": "application/json", "X-Evo-Request": "1" },
    body: JSON.stringify({ message: "Reply with exactly EVO_READY." }),
  });
  const stream = await response.text();
  const chunks = [...stream.matchAll(/^data: "([^"]*)"$/gm)].map(match => JSON.parse('"' + match[1] + '"'));
  const reply = chunks.join("");
  check("C1 Evo chat completes through the connected model",
    response.ok && reply.includes("EVO_READY"),
    stream.includes("ProviderTransportError") || stream.includes("ProviderHTTPError")
      ? stream.slice(0, 160) : `HTTP ${response.status} · ${reply.slice(0, 40)}`);
} else {
  check("A1 no foreign model claimed when none is running",
    (await rows.count()) === 0);
}

await page.locator(".model-pill").click();
check("Z1 zero console/page errors", consoleErrors.length === 0, consoleErrors.slice(0, 3).join(" ; "));
await context.close();
await browser.close();
writeFileSync(path.join(EVIDENCE, "capture-results.json"),
  JSON.stringify({ failures, shots, generated_at: new Date().toISOString() }, null, 2));
if (failures > 0) {
  console.error(`\n${failures} FAILURE(S)`);
  process.exit(1);
}
console.log(`\n${shots.length} screenshots -> ${EVIDENCE}/`);
console.log("ALL GREEN");
