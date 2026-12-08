/**
 * M3 machine-API contract check — the data layer that survived the M4 UI
 * simplification. The DOM assertions moved to check-m4-console.mjs; this
 * check keeps the API boundaries honest (real disk, real loopback probes,
 * real HuggingFace proxy). Every host-dependent assertion is branched on
 * API truth. Prereq: backend :8766 (worktree source). Exit 0 = all green.
 */
const API = process.env.EVO_API_BASE || "http://127.0.0.1:8766/api/v1";
let failures = 0;
function check(name, ok, detail = "") {
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  [${detail}]` : ""}`);
}
const get = async (url) => {
  const response = await fetch(API + url, { headers: { "X-Evo-Request": "1" } });
  return { status: response.status, body: await response.json().catch(() => null) };
};

// A — inventory: real roots, real sizes, no fabricated entries.
const inventory = await get("/hardware/model-inventory");
if (inventory.status !== 200) { console.error(`harness unreachable: inventory ${inventory.status}`); process.exit(2); }
const roots = inventory.body.scanned_roots || [];
check("A1 the scan ledger names its roots", roots.length >= 1 && roots.every(r => r.path && r.label && r.status),
  roots.map(r => `${r.label}:${r.status}`).join(" "));
check("A2 every reported item has a real absolute path and apparent size",
  (inventory.body.items || []).every(i => i.path.startsWith("/") && typeof i.size_bytes === "number" && i.format),
  `${inventory.body.items.length} items`);
check("A3 the scan policy is disclosed", /Read-only/.test(inventory.body.scan_policy) &&
  /no content hashing/.test(inventory.body.scan_policy));
const pack = (inventory.body.items || []).find(i => i.format === "basalt");
if (pack) check("A4 a Basalt model pack is found with its real size",
  pack.size_bytes > 10 ** 9 && pack.name.includes("Qwen4"), `${pack.name} · ${pack.size_bytes}`);
check("A5 missing roots are not hidden or faked",
  roots.every(r => r.status !== "missing" || (r.note || "").includes("not present")));

// B — probes: only verified model APIs, with the ownership split stated.
const probe = await get("/hardware/local-model-servers");
check("B1 probe results carry an explicit ownership note",
  typeof probe.body?.ownership_note === "string" &&
  /will not signal processes it does not own/.test(probe.body.ownership_note));
check("B2 probed ports are recorded, not guessed",
  (probe.body?.probed || []).every(p => Number.isInteger(p.port) && typeof p.state === "string"),
  (probe.body?.probed || []).map(p => `${p.port}:${p.state}`).join(" "));
for (const server of probe.body?.servers || []) {
  check(`B3 ${server.endpoint} identity is verified`, server.model_ids.length > 0 &&
    server.kind && server.owned === false && typeof server.note === "string");
}

// C — HuggingFace proxy: real results or an explicit failure, never silence.
const hf = await get("/hardware/hf-search?q=qwen4&limit=3");
if (hf.status === 200) {
  check("C1 search results are real repository ids", hf.body.results.length > 0 &&
    hf.body.results.every(r => typeof r.id === "string" && r.id.includes("/")),
    `${hf.body.results.length} results`);
  check("C2 fit estimates are weight-only and labeled", hf.body.results.every(r => {
    const e = r.fit_estimate || {};
    if (e.basis !== "weights_only_estimate") return false;
    return e.q4_weight_bytes === null
      ? e.verdict === "unknown"
      : typeof e.q4_weight_bytes === "number" && typeof e.bf16_weight_bytes === "number";
  }), hf.body.results.map(r => `${r.id}:${r.fit_estimate?.verdict}`).join(" "));
  check("C3 the host budget is sampled", Boolean(hf.body.hardware_budget?.gpu_name ||
    hf.body.hardware_budget?.ram_available_bytes != null));
} else {
  check("C1 network failure is explicit", hf.status >= 500 || hf.status === 502, `HTTP ${hf.status}`);
}

// D — the console backend reports availability honestly.
const backends = await get("/hardware/model-console/backends");
check("D1 backends are reported with availability, not implied",
  backends.status === 200 && (backends.body.items || []).every(b =>
    typeof b.id === "string" && typeof b.available === "boolean" && typeof b.detail === "string"),
  (backends.body?.items || []).map(b => `${b.id}:${b.available}`).join(" "));

if (failures > 0) {
  console.error(`\n${failures} FAILURE(S)`);
  process.exit(1);
}
console.log("\nALL GREEN");
