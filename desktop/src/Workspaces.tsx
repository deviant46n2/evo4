import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MemoryGraph } from "./MemoryGraph";
import type { FormEvent, ReactElement } from "react";

const API = (import.meta.env.VITE_EVO_API_BASE || "http://127.0.0.1:8765/api/v1").replace(/\/$/, "");
function formatApiErrorDetail(value: unknown): string {
  if (typeof value === "string") return value;
  if (value == null) return "";
  if (Array.isArray(value)) return value.map(formatApiErrorDetail).filter(Boolean).join(" · ");
  if (typeof value === "object") {
    const record = value as Record<string, unknown>;
    for (const key of ["message", "error", "reason", "detail", "description"]) {
      const candidate = record[key];
      if (typeof candidate === "string" && candidate.trim()) return candidate;
    }
    try { return JSON.stringify(value); } catch { return "Unrecognized error details"; }
  }
  return String(value);
}
async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  headers.set("X-Evo-Request", "1");
  const response = await fetch(API + path, { ...init, headers });
  if (!response.ok) {
    let detail = response.statusText || "Request failed";
    try {
      const body = await response.json();
      detail = formatApiErrorDetail(body?.detail) || formatApiErrorDetail(body?.message) || formatApiErrorDetail(body?.error) || detail;
    } catch { /* response was not JSON */ }
    throw new Error(`Evo API error (${response.status}): ${detail}`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
function lifecycleEventSummary(payload: Record<string, any>): string {
  const preferred = ["message", "reason", "error", "tool_name", "path", "outcome", "previous_status", "status"];
  const entries = Object.entries(payload || {});
  const selected = preferred
    .map(key => entries.find(([name]) => name === key))
    .filter((entry): entry is [string, any] => Boolean(entry))
    .filter(([, value]) => ["string", "number", "boolean"].includes(typeof value))
    .slice(0, 2);
  if (!selected.length) return entries.length ? `${entries.length} additional detail fields` : "No additional details recorded";
  return selected.map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`).join(" · ");
}

const json = (value: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value),
});

type DemoStatus = {active:boolean;memories:number;candidates:number;agent_runs:number;experiments:number};
function DemoDataBanner() {
  const [status,setStatus]=useState<DemoStatus|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [expanded,setExpanded]=useState(false);
  const refresh=useCallback(async()=>{try{setStatus(await api<DemoStatus>("/demo/status"));setError("");}catch(e){setError(e instanceof Error?e.message:String(e));}},[]);
  useEffect(()=>{void refresh();},[refresh]);
  async function change(seed:boolean) {
    setBusy(true);setError("");
    try { await api("/demo/seed",seed?json({}):{method:"DELETE"}); await refresh(); window.dispatchEvent(new Event("evo-demo-data-changed")); }
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <section className={"demo-data-banner "+(expanded?"expanded":"")}>
    <button type="button" className="demo-data-toggle" aria-expanded={expanded} onClick={()=>setExpanded(value=>!value)}>
      <span className="demo-tag">SAMPLE DATA</span>
      <strong>{status?.active?"Sample data loaded":"Explore sample data"}</strong>
      <small>{status?.active?"Illustrative records are present":"Optional · does not represent real activity"}</small>
      <span className="demo-data-chevron" aria-hidden="true">{expanded?"−":"＋"}</span>
    </button>
    {expanded&&<div className="demo-data-details">
      <p>Clearly labeled illustrative memories, agent activity, experiment results, and historical telemetry. These are not real measurements or completed work.</p>
      {status&&status.active&&<small>{status.memories} memories · {status.candidates} candidates · {status.agent_runs} agent runs · {status.experiments} experiments</small>}
      {error&&<small className="workspace-error">{error}</small>}
      <div className="inline-actions">
        <button className="quiet-button" disabled={busy||!!status?.active} onClick={()=>void change(true)}>{busy?"Working…":"Load sample data"}</button>
        {status?.active&&<button className="quiet-button danger" disabled={busy} onClick={()=>{if(window.confirm("Remove only Evo sample records? Your real data will not be touched."))void change(false);}}>Remove samples</button>}
      </div>
    </div>}
  </section>;
}

type Memory = { id: string; content: string; category: string; tags: string[]; source: string; confidence: number; status: string; created_at: string; updated_at: string; access_count: number; supersedes_memory_id?: string | null; supersession_reason?: string; supersedes_memory?: { id: string; content: string; status: string } | null };
// B6 (F-09): the add form offers a constrained category control; the wording
// mirrors the form's own placeholder, plus the categories in real use.
const MEMORY_CATEGORIES = ["general", "fact", "preference", "project", "correction", "hardware", "models", "safety", "engineering"];
type Candidate = { id: string; content: string; category: string; source: string; confidence: number; created_at: string };
type RecallPreview = { query:string; count:number; retrieval:string; matches:Array<{id:string;content:string;category:string;source:string;confidence:number;score:number;coverage:number;matched_terms:string[];reason:string;method:string}> };
type MemoryReview = {count:number;analyzed_records:number;method:string;mutates_memory:boolean;note:string;suggestions:Array<{left:{id:string;content:string;category:string;source:string;confidence:number};right:{id:string;content:string;category:string;source:string;confidence:number};similarity:number;jaccard:number;containment:number;shared_terms:string[];reason:string;method:string}>};
type Run = { id: string; kind: string; status: string; started_at: string; finished_at?: string; summary?: string; metadata: Record<string, any> };
type RunDetail = Run & { events: Array<{ id: number; tool_name: string; input: Record<string, any>; output: string; status: string; created_at: string }>; pending_approval: null | { id: string; tool_name: string; arguments: Record<string, any> }; background_task?: {status:string;cancel_requested:boolean}; background_events?: Array<{id:number;type:string;payload:Record<string,any>;created_at:string}> };

function taskStatusLabel(status: string): string {
  switch (status) {
    case "queued": return "Queued";
    case "running": return "Running";
    case "awaiting_approval": return "Waiting for approval";
    case "cancel_requested": return "Cancellation requested";
    case "completed": return "Completed";
    case "failed": return "Failed";
    case "cancelled": return "Cancelled";
    case "interrupted": return "Interrupted";
    default: return status.replaceAll("_", " ");
  }
}
type AgentPlanSummary = {id:string;title:string;summary:string;status:string;created_at:string;updated_at:string;run_id:string|null;error:string|null};
type AgentPlan = AgentPlanSummary & {request:string;workspace:string;workspace_id?:string|null;steps:Array<{id:string;position:number;title:string;description:string;expected_outcome:string;verification:string;verification_commands?:string[][];verification_status?:string;verification_checks?:Array<{id:number;command:string[];status:string;exit_code:number|null;stdout:string;stderr:string;created_at:string}>;status:string;result:string}>;verification_summary?:{passed:number;failed:number;not_run:number;not_configured:number;not_required:number};events:Array<{id:number;step_id:string|null;type:string;payload:Record<string,any>;created_at:string}>};
type RegistryWorkspace = {workspace_id:string;name:string;status:string;project_id:string;checkout_id:string|null;configuration_id:string;configuration_revision_id:string};
type ProjectSummary = {project_id:string;name:string;status:string};
type ConfigurationSummary = {configuration_id:string;name:string;status:string};
type CheckoutSummary = {checkout_id:string;canonical_path:string;availability_status:string};
type TaskWorkspaceReview = {operation_id:string;status:string;stable:boolean;unstable:boolean;source_revision:string;current_head:string;changed_files:Array<{status:string;path:string}>;changed_file_count:number;file_change_summary:{total:number;applied:number;pending:number;failed:number;indeterminate:number;truncated:boolean;limit:number};file_change_history:Array<{change_id:string;operation_id:string;path:string;before_sha256:string|null;after_sha256:string;size_bytes:number;created_at:string;status:string;error_code:string|null;finalized_at:string|null}>;changed_files_omitted:number;excluded_files:string[];excluded_files_omitted:number;unreadable_files:Array<{path:string;reason:string}>;unreadable_files_omitted:number;patch:string;patch_bytes:number;truncated:boolean;truncation_reason:string|null;max_files:number;max_bytes:number;execution_evidence?:Array<{run_id:string;kind:string;status:string;started_at:string;finished_at:string|null;summary:string|null;verification_state:string;successful_file_writes:number|null;managed_executions:Array<{id:string;status:string;argv:string[];effective_command_policy:string[][];working_directory:string;source_revision:string;timeout_seconds:number;requested_at:string|null;started_at:string|null;finished_at:string|null;returncode:number|null;elapsed_seconds:number|null;stdout:string;stdout_truncated:boolean;stderr:string;stderr_truncated:boolean;error:string;approval_source:string|null;approved_at:string|null;argv_sha256:string|null;execution_specification_sha256?:string|null;artifacts?:Array<{path:string;status:string;size_bytes?:number;sha256?:string;reason?:string}>}>;managed_executions_omitted:number;plan_id:string|null;plan_status:string|null;verification_summary:{passed:number;failed:number;not_run:number;not_configured:number;not_required:number}|null;verification_evidence_summary?:{command_coverage_state:string;workspace_snapshot_state:string;configured_commands:number;recorded_checks:number;unrecorded_commands:number;unmatched_checks:number;passed_checks:number;invalid_checks:number;failed_checks:number;denied_checks:number;error_checks:number;timed_out_checks:number;stable_snapshots:number;changed_or_incomplete_snapshots:number;unavailable_snapshots:number}|null;steps:Array<{step_id:string;position:number;title:string;status:string;verification_status:string;verification_checks:Array<{id:number;command:string[];status:string;exit_code:number|null;created_at:string;execution_id:string|null;managed_execution:{id:string;status:string;argv:string[];effective_command_policy:string[][];working_directory:string;source_revision:string;timeout_seconds:number;requested_at:string|null;started_at:string|null;finished_at:string|null;returncode:number|null;elapsed_seconds:number|null;approval_source:string|null;approved_at:string|null;argv_sha256:string|null}|null;workspace_fingerprint_before:string|null;workspace_fingerprint_after:string|null;workspace_snapshot_stable:boolean|null;stdout:string;stdout_truncated:boolean;stderr:string;stderr_truncated:boolean}>}>}>};
type TaskWorkspaceOperation = {operation_id:string;task_id:string;parent_workspace_id:string;task_workspace_id:string|null;project_id:string;checkout_id:string|null;source_revision:string;destination_path:string;status:string;created_at:string;updated_at:string;error_recorded:boolean};
type TaskWorkspaceOperationDetail = TaskWorkspaceOperation & {filesystem:{path_exists:boolean;path_is_directory:boolean;path_is_symlink:boolean};recovery_guidance:string|null};
type TaskWorkspaceFileItem = {name:string;path:string;kind:"directory"|"file"|"symlink"|"other";size_bytes:number|null;modified_at_ns:number};
type TaskWorkspaceFileListing = {operation_id:string;source_revision:string;path:string;items:TaskWorkspaceFileItem[];total:number;total_exact:boolean;scan_truncated:boolean;scan_limit:number;omitted_unreadable:number;truncated:boolean;limit:number};
type TaskWorkspaceFileContent = {operation_id:string;source_revision:string;path:string;size_bytes:number;sha256:string;content:string;truncated:boolean;max_bytes:number};
type TaskWorkspaceFileChange = {change_id:string;operation_id:string;source_revision?:string;path:string;before_sha256:string|null;after_sha256:string;size_bytes:number;created_at:string;status:"pending"|"applied"|"failed"|"indeterminate";error_code?:string|null;finalized_at?:string|null};
type TaskWorkspaceFileChanges = {operation_id:string;source_revision:string;items:TaskWorkspaceFileChange[];total:number;truncated:boolean;limit:number};
function isRunRecord(value: unknown): value is Run {
  return isTaskWorkspaceRecord(value) &&
    typeof value.id === "string" && value.id.trim().length > 0 &&
    typeof value.kind === "string" && value.kind.trim().length > 0 &&
    typeof value.status === "string" && value.status.trim().length > 0 &&
    typeof value.started_at === "string" && Number.isFinite(Date.parse(value.started_at)) &&
    (value.finished_at === null || value.finished_at === undefined ||
      (typeof value.finished_at === "string" && Number.isFinite(Date.parse(value.finished_at)))) &&
    (value.summary === null || value.summary === undefined || typeof value.summary === "string") &&
    isTaskWorkspaceRecord(value.metadata);
}
function isRunDetail(value: unknown, runId: string): value is RunDetail {
  if (!isRunRecord(value) || value.id !== runId) return false;
  const detail = value as RunDetail;
  if (!Array.isArray(detail.events) ||
      !detail.events.every(event => isTaskWorkspaceRecord(event) &&
        Number.isSafeInteger(event.id) && (event.id as number) > 0 &&
        typeof event.tool_name === "string" && isTaskWorkspaceRecord(event.input) &&
        typeof event.output === "string" && typeof event.status === "string" &&
        typeof event.created_at === "string" && Number.isFinite(Date.parse(event.created_at))) ||
      (detail.pending_approval !== null && (!isTaskWorkspaceRecord(detail.pending_approval) ||
        typeof detail.pending_approval.id !== "string" || typeof detail.pending_approval.tool_name !== "string" ||
        !isTaskWorkspaceRecord(detail.pending_approval.arguments)))) return false;
  if (detail.background_task !== undefined &&
      (!isTaskWorkspaceRecord(detail.background_task) || typeof detail.background_task.status !== "string" ||
        typeof detail.background_task.cancel_requested !== "boolean")) return false;
  return detail.background_events === undefined || (Array.isArray(detail.background_events) &&
    detail.background_events.every(event => isTaskWorkspaceRecord(event) &&
      Number.isSafeInteger(event.id) && typeof event.type === "string" &&
      isTaskWorkspaceRecord(event.payload) && typeof event.created_at === "string" &&
      Number.isFinite(Date.parse(event.created_at))));
}
function isAgentPlanDetail(value: unknown, planId: string): value is AgentPlan {
  if (!isAgentPlanSummary(value) || value.id !== planId) return false;
  const detail = value as AgentPlan;
  if (typeof detail.request !== "string" || typeof detail.workspace !== "string" ||
      !Array.isArray(detail.steps) || !Array.isArray(detail.events)) return false;
  const stepIds = new Set<string>();
  for (const step of detail.steps) {
    if (!isTaskWorkspaceRecord(step) || typeof step.id !== "string" || !step.id.trim() ||
        stepIds.has(step.id) || !Number.isSafeInteger(step.position) || (step.position as number) < 0 ||
        typeof step.title !== "string" || typeof step.description !== "string" ||
        typeof step.expected_outcome !== "string" || typeof step.verification !== "string" ||
        typeof step.status !== "string" || typeof step.result !== "string") return false;
    stepIds.add(step.id);
    if (step.verification_commands !== undefined &&
        (!Array.isArray(step.verification_commands) ||
          !step.verification_commands.every(command => Array.isArray(command) &&
            command.every(part => typeof part === "string")))) return false;
  }
  const eventIds = new Set<number>();
  for (const event of detail.events) {
    if (!isTaskWorkspaceRecord(event) || !Number.isSafeInteger(event.id) ||
        eventIds.has(event.id as number) || !(event.step_id === null || typeof event.step_id === "string") ||
        typeof event.type !== "string" || !isTaskWorkspaceRecord(event.payload) ||
        typeof event.created_at !== "string" || !Number.isFinite(Date.parse(event.created_at))) return false;
    eventIds.add(event.id as number);
  }
  return true;
}
function isRunList(value: unknown): value is Run[] {
  return Array.isArray(value) && value.every(isRunRecord) &&
    new Set(value.map(item => (item as Run).id)).size === value.length;
}
function isAgentPlanSummary(value: unknown): value is AgentPlanSummary {
  return isTaskWorkspaceRecord(value) &&
    typeof value.id === "string" && value.id.trim().length > 0 &&
    typeof value.title === "string" && typeof value.summary === "string" &&
    typeof value.status === "string" && value.status.trim().length > 0 &&
    typeof value.created_at === "string" && Number.isFinite(Date.parse(value.created_at)) &&
    typeof value.updated_at === "string" && Number.isFinite(Date.parse(value.updated_at)) &&
    (value.run_id === null || typeof value.run_id === "string") &&
    (value.error === null || typeof value.error === "string");
}
function isAgentPlanSummaryList(value: unknown): value is AgentPlanSummary[] {
  return Array.isArray(value) && value.every(isAgentPlanSummary) &&
    new Set(value.map(item => (item as AgentPlanSummary).id)).size === value.length;
}
function isTaskWorkspaceReview(value: unknown, operationId: string): value is TaskWorkspaceReview {
  if (!isTaskWorkspaceRecord(value) || value.operation_id !== operationId ||
      typeof value.status !== "string" || typeof value.stable !== "boolean" ||
      typeof value.unstable !== "boolean" || typeof value.source_revision !== "string" ||
      typeof value.current_head !== "string" || !Array.isArray(value.changed_files) ||
      !value.changed_files.every(file => isTaskWorkspaceRecord(file) &&
        typeof file.status === "string" && typeof file.path === "string") ||
      !Number.isSafeInteger(value.changed_file_count) || (value.changed_file_count as number) < value.changed_files.length ||
      !isTaskWorkspaceRecord(value.file_change_summary) || !Array.isArray(value.file_change_history) ||
      !Number.isSafeInteger(value.changed_files_omitted) || (value.changed_files_omitted as number) < 0 ||
      !Array.isArray(value.excluded_files) || !value.excluded_files.every(path => typeof path === "string") ||
      !Number.isSafeInteger(value.excluded_files_omitted) || (value.excluded_files_omitted as number) < 0 ||
      !Array.isArray(value.unreadable_files) || !value.unreadable_files.every(file =>
        isTaskWorkspaceRecord(file) && typeof file.path === "string" && typeof file.reason === "string") ||
      !Number.isSafeInteger(value.unreadable_files_omitted) || (value.unreadable_files_omitted as number) < 0 ||
      typeof value.patch !== "string" || !Number.isSafeInteger(value.patch_bytes) ||
      (value.patch_bytes as number) !== new TextEncoder().encode(value.patch).length ||
      typeof value.truncated !== "boolean" ||
      !(value.truncation_reason === null || typeof value.truncation_reason === "string") ||
      !Number.isSafeInteger(value.max_files) || (value.max_files as number) < 1 ||
      !Number.isSafeInteger(value.max_bytes) || (value.max_bytes as number) < 1 ||
      !Array.isArray(value.steps) ||
      (value.execution_evidence !== undefined && (!Array.isArray(value.execution_evidence) ||
        value.execution_evidence.length > 20 || !value.execution_evidence.every(isTaskWorkspaceExecutionEvidence)))) return false;
  const summary = value.file_change_summary;
  const history = value.file_change_history;
  if (![summary.total, summary.applied, summary.pending, summary.failed, summary.indeterminate, summary.limit]
      .every(item => Number.isSafeInteger(item) && (item as number) >= 0) ||
      (summary.total as number) < history.length || (summary.limit as number) < history.length ||
      summary.truncated !== ((summary.total as number) > (summary.limit as number)) ||
      Number(summary.applied) + Number(summary.pending) + Number(summary.failed) + Number(summary.indeterminate) !== history.length ||
      typeof summary.truncated !== "boolean" ||
      !history.every(item => isTaskWorkspaceRecord(item) &&
        typeof item.change_id === "string" && item.change_id.trim().length > 0 && item.operation_id === operationId &&
        typeof item.path === "string" && typeof item.after_sha256 === "string" &&
        /^[a-f0-9]{64}$/.test(item.after_sha256) &&
        (item.before_sha256 === null || (typeof item.before_sha256 === "string" && /^[a-f0-9]{64}$/.test(item.before_sha256))) &&
        Number.isSafeInteger(item.size_bytes) && (item.size_bytes as number) >= 0 &&
        typeof item.created_at === "string" && Number.isFinite(Date.parse(item.created_at)) &&
        ["pending", "applied", "failed", "indeterminate"].includes(String(item.status))) ||
      new Set(history.map(item => (item as Record<string, unknown>).change_id)).size !== history.length ||
      (value.patch_bytes as number) > (value.max_bytes as number)) return false;
  const observedCounts = {applied:0,pending:0,failed:0,indeterminate:0};
  for (const item of history) observedCounts[String((item as Record<string, unknown>).status) as keyof typeof observedCounts] += 1;
  return observedCounts.applied === summary.applied && observedCounts.pending === summary.pending &&
    observedCounts.failed === summary.failed && observedCounts.indeterminate === summary.indeterminate;
}
function isTaskWorkspaceExecutionEvidence(value: unknown): value is NonNullable<TaskWorkspaceReview["execution_evidence"]>[number] {
  const isNullableTimestamp = (item: unknown) => item === null || (typeof item === "string" && Number.isFinite(Date.parse(item)));
  const isNullableString = (item: unknown) => item === null || typeof item === "string";
  const isNonNegativeInteger = (item: unknown) => Number.isSafeInteger(item) && (item as number) >= 0;
  const isNullableInteger = (item: unknown) => item === null || Number.isSafeInteger(item);
  const isNullableHash = (item: unknown) => item === null || (typeof item === "string" && /^[a-f0-9]{64}$/.test(item));
  const isStringArray = (item: unknown) => Array.isArray(item) && item.every(part => typeof part === "string");
  const isCommandPolicy = (item: unknown) => Array.isArray(item) && item.every(isStringArray);
  const isSummary = (item: unknown) => isTaskWorkspaceRecord(item) &&
    ["passed", "failed", "not_run", "not_configured", "not_required"].every(key => isNonNegativeInteger(item[key]));
  const isVerificationEvidenceSummary = (item: unknown) => isTaskWorkspaceRecord(item) &&
    typeof item.command_coverage_state === "string" && typeof item.workspace_snapshot_state === "string" &&
    ["configured_commands", "recorded_checks", "unrecorded_commands", "unmatched_checks", "passed_checks",
      "invalid_checks", "failed_checks", "denied_checks", "error_checks", "timed_out_checks",
      "stable_snapshots", "changed_or_incomplete_snapshots", "unavailable_snapshots"].every(key => isNonNegativeInteger(item[key]));
  const isManagedExecution = (item: unknown, detailed: boolean) => {
    if (!isTaskWorkspaceRecord(item) ||
        typeof item.id !== "string" || !item.id.trim() ||
        typeof item.status !== "string" ||
        !isStringArray(item.argv) || !isCommandPolicy(item.effective_command_policy) ||
        typeof item.working_directory !== "string" || !item.working_directory ||
        typeof item.source_revision !== "string" || !item.source_revision ||
        !Number.isFinite(item.timeout_seconds) || (item.timeout_seconds as number) <= 0 ||
        !isNullableTimestamp(item.requested_at) || !isNullableTimestamp(item.started_at) ||
        !isNullableTimestamp(item.finished_at) || !isNullableInteger(item.returncode) ||
        (detailed && !(item.elapsed_seconds === null || (typeof item.elapsed_seconds === "number" && Number.isFinite(item.elapsed_seconds) && item.elapsed_seconds >= 0))) ||
        !isNullableString(item.approval_source) || !isNullableTimestamp(item.approved_at) ||
        !isNullableHash(item.argv_sha256)) return false;
    if (!detailed) return true;
    return typeof item.stdout === "string" && typeof item.stdout_truncated === "boolean" &&
      typeof item.stderr === "string" && typeof item.stderr_truncated === "boolean" &&
      typeof item.error === "string" &&
      (item.execution_specification_sha256 === undefined || isNullableHash(item.execution_specification_sha256)) &&
      (item.artifacts === undefined || (Array.isArray(item.artifacts) && item.artifacts.every(artifact =>
        isTaskWorkspaceRecord(artifact) && typeof artifact.path === "string" && typeof artifact.status === "string" &&
        (artifact.size_bytes === undefined || isNonNegativeInteger(artifact.size_bytes)) &&
        (artifact.sha256 === undefined || isNullableHash(artifact.sha256)) &&
        (artifact.reason === undefined || typeof artifact.reason === "string"))));
  };
  if (!isTaskWorkspaceRecord(value) ||
      typeof value.run_id !== "string" || !value.run_id.trim() ||
      typeof value.kind !== "string" || !value.kind.trim() ||
      typeof value.status !== "string" || !value.status.trim() ||
      typeof value.started_at !== "string" || !Number.isFinite(Date.parse(value.started_at)) ||
      !isNullableTimestamp(value.finished_at) || !isNullableString(value.summary) ||
      typeof value.verification_state !== "string" ||
      !(value.successful_file_writes === null || isNonNegativeInteger(value.successful_file_writes)) ||
      !Array.isArray(value.managed_executions) || !value.managed_executions.every(item => isManagedExecution(item, true)) ||
      !isNonNegativeInteger(value.managed_executions_omitted) ||
      !isNullableString(value.plan_id) || !isNullableString(value.plan_status) ||
      !(value.verification_summary === null || isSummary(value.verification_summary)) ||
      !(value.verification_evidence_summary === undefined || value.verification_evidence_summary === null ||
        isVerificationEvidenceSummary(value.verification_evidence_summary)) ||
      !Array.isArray(value.steps)) return false;
  const executionIds = value.managed_executions.map(item => (item as Record<string, unknown>).id);
  if (new Set(executionIds).size !== executionIds.length) return false;
  const stepIds = new Set<string>();
  for (const step of value.steps) {
    if (!isTaskWorkspaceRecord(step) || typeof step.step_id !== "string" || !step.step_id.trim() ||
        stepIds.has(step.step_id) || !Number.isSafeInteger(step.position) || (step.position as number) < 0 ||
        typeof step.title !== "string" || typeof step.status !== "string" ||
        typeof step.verification_status !== "string" || !Array.isArray(step.verification_checks)) return false;
    stepIds.add(step.step_id);
    const checkIds = new Set<number>();
    for (const check of step.verification_checks) {
      if (!isTaskWorkspaceRecord(check) || !Number.isSafeInteger(check.id) || (check.id as number) <= 0 ||
          checkIds.has(check.id as number) || !isStringArray(check.command) ||
          typeof check.status !== "string" || !isNullableInteger(check.exit_code) ||
          typeof check.created_at !== "string" || !Number.isFinite(Date.parse(check.created_at)) ||
          !isNullableString(check.execution_id) ||
          !(check.managed_execution === null || isManagedExecution(check.managed_execution, false)) ||
          !isNullableHash(check.workspace_fingerprint_before) || !isNullableHash(check.workspace_fingerprint_after) ||
          !(check.workspace_snapshot_stable === null || typeof check.workspace_snapshot_stable === "boolean") ||
          typeof check.stdout !== "string" || typeof check.stdout_truncated !== "boolean" ||
          typeof check.stderr !== "string" || typeof check.stderr_truncated !== "boolean") return false;
      checkIds.add(check.id as number);
    }
  }
  return true;
}
function isTaskWorkspaceOperation(value: unknown): value is TaskWorkspaceOperation {
  if (!isTaskWorkspaceRecord(value)) return false;
  return typeof value.operation_id === "string" && value.operation_id.trim().length > 0 &&
    typeof value.task_id === "string" && value.task_id.trim().length > 0 &&
    typeof value.parent_workspace_id === "string" && value.parent_workspace_id.trim().length > 0 &&
    (value.task_workspace_id === null || (typeof value.task_workspace_id === "string" && value.task_workspace_id.trim().length > 0)) &&
    typeof value.project_id === "string" && value.project_id.trim().length > 0 &&
    (value.checkout_id === null || (typeof value.checkout_id === "string" && value.checkout_id.trim().length > 0)) &&
    typeof value.source_revision === "string" && value.source_revision.trim().length > 0 &&
    typeof value.destination_path === "string" && value.destination_path.trim().length > 0 &&
    ["provisioning", "completed", "recovery_required", "failed"].includes(String(value.status)) &&
    typeof value.created_at === "string" && Number.isFinite(Date.parse(value.created_at)) &&
    typeof value.updated_at === "string" && Number.isFinite(Date.parse(value.updated_at)) &&
    typeof value.error_recorded === "boolean";
}
function isTaskWorkspaceOperationList(value: unknown, projectId: string | null): value is {items:TaskWorkspaceOperation[];total:number} {
  if (!isTaskWorkspaceRecord(value) || !Array.isArray(value.items) ||
      !Number.isSafeInteger(value.total) || value.total !== value.items.length ||
      !value.items.every(isTaskWorkspaceOperation)) return false;
  const ids = value.items.map(item => (item as TaskWorkspaceOperation).operation_id);
  return new Set(ids).size === ids.length &&
    (!projectId || value.items.every(item => (item as TaskWorkspaceOperation).project_id === projectId));
}
function taskWorkspaceDestinationObservation(detail: TaskWorkspaceOperationDetail): string {
  const filesystem = detail.filesystem;
  return filesystem.path_is_symlink ? "is a symbolic link" :
    filesystem.path_is_directory ? "directory exists" :
    filesystem.path_exists ? "path exists but is not a directory" : "path is not present";
}
function isTaskWorkspaceOperationStatusDetail(value: unknown, operationId: string): value is TaskWorkspaceOperationDetail {
  if (!isTaskWorkspaceOperation(value) || value.operation_id !== operationId) return false;
  const detail = value as TaskWorkspaceOperationDetail;
  return isTaskWorkspaceRecord(detail.filesystem) &&
    typeof detail.filesystem.path_exists === "boolean" &&
    typeof detail.filesystem.path_is_directory === "boolean" &&
    typeof detail.filesystem.path_is_symlink === "boolean" &&
    (!detail.filesystem.path_is_directory || detail.filesystem.path_exists) &&
    (!detail.filesystem.path_is_symlink || detail.filesystem.path_exists) &&
    (detail.recovery_guidance === null || typeof detail.recovery_guidance === "string");
}
function isTaskWorkspaceOperationDetail(value: unknown, operationId: string, expected: TaskWorkspaceOperation): value is TaskWorkspaceOperationDetail {
  if (!isTaskWorkspaceOperation(value) || value.operation_id !== operationId ||
      value.task_id !== expected.task_id || value.parent_workspace_id !== expected.parent_workspace_id ||
      (expected.task_workspace_id !== null && value.task_workspace_id !== expected.task_workspace_id) ||
      value.project_id !== expected.project_id ||
      (expected.checkout_id !== null && value.checkout_id !== expected.checkout_id) ||
      value.source_revision !== expected.source_revision ||
      value.destination_path !== expected.destination_path) return false;
  const detail = value as TaskWorkspaceOperationDetail;
  return isTaskWorkspaceRecord(detail.filesystem) &&
    typeof detail.filesystem.path_exists === "boolean" &&
    typeof detail.filesystem.path_is_directory === "boolean" &&
    typeof detail.filesystem.path_is_symlink === "boolean" &&
    (!detail.filesystem.path_is_directory || detail.filesystem.path_exists) &&
    (!detail.filesystem.path_is_symlink || detail.filesystem.path_exists) &&
    (detail.recovery_guidance === null || typeof detail.recovery_guidance === "string");
}
function isTaskWorkspaceRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === "object" && !Array.isArray(value));
}
function isTaskWorkspaceFileItem(value: unknown): value is TaskWorkspaceFileItem {
  if (!isTaskWorkspaceRecord(value)) return false;
  return typeof value.name === "string" && value.name.length > 0 &&
    typeof value.path === "string" && value.path.length > 0 &&
    ["directory", "file", "symlink", "other"].includes(String(value.kind)) &&
    (value.size_bytes === null || (Number.isSafeInteger(value.size_bytes) && (value.size_bytes as number) >= 0)) &&
    typeof value.modified_at_ns === "number" && Number.isFinite(value.modified_at_ns) && Number.isInteger(value.modified_at_ns);
}
function isTaskWorkspaceFileListing(value: unknown, operationId: string, path: string): value is TaskWorkspaceFileListing {
  if (!isTaskWorkspaceRecord(value)) return false;
  return value.operation_id === operationId && typeof value.source_revision === "string" &&
    value.path === path && Array.isArray(value.items) && value.items.every(isTaskWorkspaceFileItem) &&
    Number.isSafeInteger(value.total) && (value.total as number) >= value.items.length &&
    typeof value.total_exact === "boolean" && typeof value.scan_truncated === "boolean" &&
    Number.isSafeInteger(value.scan_limit) && (value.scan_limit as number) >= 1 &&
    Number.isSafeInteger(value.omitted_unreadable) && (value.omitted_unreadable as number) >= 0 &&
    typeof value.truncated === "boolean" && Number.isSafeInteger(value.limit) &&
    (value.limit as number) >= value.items.length && value.scan_truncated === !value.total_exact;
}
function isTaskWorkspaceFileContent(value: unknown, operationId: string, path: string): value is TaskWorkspaceFileContent {
  if (!isTaskWorkspaceRecord(value) || value.operation_id !== operationId ||
      typeof value.source_revision !== "string" || value.path !== path ||
      !Number.isSafeInteger(value.size_bytes) || (value.size_bytes as number) < 0 ||
      typeof value.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(value.sha256) ||
      typeof value.content !== "string" || typeof value.truncated !== "boolean" ||
      !Number.isSafeInteger(value.max_bytes) || (value.max_bytes as number) < 1) return false;
  const contentBytes = new TextEncoder().encode(value.content).length;
  if (contentBytes > (value.max_bytes as number) || contentBytes > (value.size_bytes as number)) return false;
  // A complete response must contain the entire file. A truncated response is
  // valid evidence too, but only as a strictly incomplete, read-only preview.
  return value.truncated
    ? contentBytes < (value.size_bytes as number)
    : contentBytes === value.size_bytes;
}
function isTaskWorkspaceFileChange(value: unknown, operationId: string, path: string, expectedSourceRevision?: string): value is TaskWorkspaceFileChange {
  if (!isTaskWorkspaceRecord(value)) return false;
  return typeof value.change_id === "string" && value.change_id.length > 0 &&
    value.operation_id === operationId &&
    ((typeof value.source_revision === "string" && value.source_revision.length > 0) ||
      (value.source_revision === undefined && expectedSourceRevision !== undefined)) &&
    (expectedSourceRevision === undefined || value.source_revision === undefined || value.source_revision === expectedSourceRevision) &&
    value.path === path && (value.before_sha256 === null || (typeof value.before_sha256 === "string" && /^[a-f0-9]{64}$/.test(value.before_sha256))) &&
    typeof value.after_sha256 === "string" && /^[a-f0-9]{64}$/.test(value.after_sha256) &&
    Number.isSafeInteger(value.size_bytes) && (value.size_bytes as number) >= 0 &&
    typeof value.created_at === "string" && Number.isFinite(Date.parse(value.created_at)) &&
    ["pending", "applied", "failed", "indeterminate"].includes(String(value.status)) &&
    (value.error_code === undefined || value.error_code === null || typeof value.error_code === "string") &&
    (value.finalized_at === undefined || value.finalized_at === null || (typeof value.finalized_at === "string" && Number.isFinite(Date.parse(value.finalized_at))));
}
function isTaskWorkspaceFileChanges(value: unknown, operationId: string): value is TaskWorkspaceFileChanges {
  if (!isTaskWorkspaceRecord(value)) return false;
  return value.operation_id === operationId && typeof value.source_revision === "string" &&
    Array.isArray(value.items) && value.items.every(item =>
      isTaskWorkspaceRecord(item) && isTaskWorkspaceFileChange(item, operationId, String(item.path), String(value.source_revision))
    ) && new Set(value.items.map(item => (item as TaskWorkspaceFileChange).change_id)).size === value.items.length &&
    Number.isSafeInteger(value.total) && (value.total as number) >= value.items.length &&
    typeof value.truncated === "boolean" && value.truncated === ((value.total as number) > (value.limit as number)) &&
    Number.isSafeInteger(value.limit) && (value.limit as number) >= value.items.length;
}


export function MemoryWorkspace({ projectId, workspaceId }: { projectId: string | null; workspaceId: string | null }) {
  // F1: three-level explorer state. Universe → collection → record.
  const [level, setLevel] = useState<"universe" | "collection" | "record">("universe");
  // M1 (user directive 2026-12-08): the plotted graph is the primary Memory
  // surface; the accepted B6/F1 list explorer stays intact behind the toggle.
  const [graphMode, setGraphMode] = useState(true);
  const [activeCategory, setActiveCategory] = useState<string | null>(null);
  const [activeMemoryId, setActiveMemoryId] = useState<string | null>(null);
  const [byStatus, setByStatus] = useState<Record<string, Memory[]>>({ active: [], archived: [], superseded: [] });
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [query, setQuery] = useState("");
  const [recallQuery, setRecallQuery] = useState("");
  const [recallPreview, setRecallPreview] = useState<RecallPreview | null>(null);
  const [recallBusy, setRecallBusy] = useState(false);
  const [reviewResults, setReviewResults] = useState<MemoryReview | null>(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [status, setStatus] = useState("active");
  const [content, setContent] = useState("");
  const [category, setCategory] = useState("general");
  // F1: user-assigned topics feed the collection level's tag grouping; the
  // API bounds them (12 tags, 80 chars each) and the store persists them.
  const [tagsInput, setTagsInput] = useState("");
  const [replacing, setReplacing] = useState<string | null>(null);
  const [replacement, setReplacement] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // B8 review correction: lineage navigation highlights the prior record once
  // revealed; the highlight clears when the operator changes the status view.
  const [highlightedMemoryId, setHighlightedMemoryId] = useState("");
  const scopeWorkspaceId = workspaceId;
  const scopeKey = `${projectId || "global"}:${scopeWorkspaceId || ""}`;
  const scopeKeyRef = useRef(scopeKey);
  scopeKeyRef.current = scopeKey;
  const refreshGeneration = useRef(0);
  const scopeParams = useCallback(() => {
    const params = new URLSearchParams();
    if (projectId) params.set("project_id", projectId);
    if (scopeWorkspaceId) params.set("workspace_id", scopeWorkspaceId);
    return params;
  }, [projectId, scopeWorkspaceId]);
  const scopeSuffix = useCallback(() => {
    const params = scopeParams();
    return params.toString() ? "?" + params.toString() : "";
  }, [scopeParams]);
  const refresh = useCallback(async () => {
    const requestId = ++refreshGeneration.current;
    const requestedScope = scopeKey;
    try {
      // F1: the universe level needs counts across statuses, so fetch all
      // three status sets in parallel (each honours the search + scope).
      const statusParams = (statusValue: string) => {
        const p = new URLSearchParams({ status: statusValue, limit: "200" });
        if (query.trim()) p.set("q", query.trim());
        scopeParams().forEach((value, key) => p.set(key, value));
        return p.toString();
      };
      const candidateParams = new URLSearchParams({ limit: "200" });
      scopeParams().forEach((value, key) => candidateParams.set(key, value));
      const [activeRows, archivedRows, supersededRows, candidateRows] = await Promise.all([
        api<Memory[]>("/memories?" + statusParams("active")),
        api<Memory[]>("/memories?" + statusParams("archived")),
        api<Memory[]>("/memories?" + statusParams("superseded")),
        api<Candidate[]>("/memory-candidates?" + candidateParams.toString()),
      ]);
      if (requestId !== refreshGeneration.current || scopeKeyRef.current !== requestedScope) return;
      setByStatus({ active: activeRows, archived: archivedRows, superseded: supersededRows });
      setCandidates(candidateRows); setError("");
    } catch (e) {
      if (requestId === refreshGeneration.current && scopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    }
  }, [query, scopeParams, scopeKey]);
  useEffect(() => {
    setRecallPreview(null);
    setReviewResults(null);
    void refresh();
    const changed=()=>void refresh();
    window.addEventListener("evo-demo-data-changed",changed);
    return ()=>window.removeEventListener("evo-demo-data-changed",changed);
  }, [refresh]);
  // F1 derived views. The API caps each status page at 200 records; counts
  // below are therefore "latest 200 per status", labelled as such in the UI.
  const items = byStatus[status] ?? [];
  const collections = useMemo(() => {
    const counts = new Map<string, { active: number; archived: number; superseded: number; latest: string; retrieved: number }>();
    for (const statusValue of ["active", "archived", "superseded"] as const) {
      for (const m of byStatus[statusValue] ?? []) {
        let c = counts.get(m.category);
        if (!c) { c = { active: 0, archived: 0, superseded: 0, latest: "", retrieved: 0 }; counts.set(m.category, c); }
        c[statusValue]++;
        c.retrieved += m.access_count;
        if (m.updated_at > c.latest) c.latest = m.updated_at;
      }
    }
    return [...counts.entries()].sort((a, b) =>
      (b[1].active + b[1].archived + b[1].superseded) - (a[1].active + a[1].archived + a[1].superseded));
  }, [byStatus]);
  const collectionRecords = useMemo(
    () => activeCategory ? items.filter(m => m.category === activeCategory) : items,
    [items, activeCategory]);
  const tagGroups = useMemo(() => {
    const groups = new Map<string, Memory[]>();
    for (const m of collectionRecords) {
      const tags = m.tags && m.tags.length ? m.tags : ["(no tags)"];
      for (const t of tags) {
        const g = groups.get(t);
        if (g) g.push(m); else groups.set(t, [m]);
      }
    }
    return [...groups.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [collectionRecords]);
  // F1: a multi-tag record renders under each of its tags; DOM ids must stay
  // unique, so only the first group occurrence carries the scroll/highlight id.
  const recordDomId = useMemo(() => {
    const map = new Map<string, string>();
    for (const [, rows] of tagGroups) {
      for (const m of rows) if (!map.has(m.id)) map.set(m.id, "memory-" + m.id);
    }
    return map;
  }, [tagGroups]);
  const activeMemory = useMemo(() => {
    if (level !== "record" || !activeMemoryId) return null;
    for (const statusValue of ["active", "archived", "superseded"] as const) {
      const hit = (byStatus[statusValue] ?? []).find(m => m.id === activeMemoryId);
      if (hit) return hit;
    }
    return null;
  }, [level, activeMemoryId, byStatus]);
  function openCollection(name: string) { setActiveCategory(name); setLevel("collection"); setHighlightedMemoryId(""); }
  function openRecord(id: string) { setActiveMemoryId(id); setLevel("record"); }
  function backToUniverse() { setLevel("universe"); setActiveCategory(null); setActiveMemoryId(null); setHighlightedMemoryId(""); }
  function backToCollection() { setLevel("collection"); setActiveMemoryId(null); }
  async function previewRecall(event: FormEvent) {
    event.preventDefault();
    if (!recallQuery.trim() || recallBusy) return;
    setRecallBusy(true); setError(""); setRecallPreview(null);
    try {
      const params = new URLSearchParams({ q: recallQuery.trim(), limit: "8" });
      scopeParams().forEach((value, key) => params.set(key, value));
      const requestedScope = scopeKey;
      const result = await api<RecallPreview>("/memories/search?" + params.toString());
      if (scopeKeyRef.current === requestedScope) setRecallPreview(result);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setRecallBusy(false); }
  }
  async function scanForDuplicates() {
    if (reviewBusy) return;
    setReviewBusy(true); setError(""); setReviewResults(null);
    const requestedScope = scopeKey;
    try {
      const result = await api<MemoryReview>("/memories/review?limit=30" + scopeSuffix());
      if (scopeKeyRef.current === requestedScope) setReviewResults(result);
    } catch (e) {
      if (scopeKeyRef.current === requestedScope) setError(e instanceof Error ? e.message : String(e));
    }
    finally { setReviewBusy(false); }
  }
  async function addMemory(event: FormEvent) {
    event.preventDefault();
    if (!content.trim()) return;
    setBusy(true);
    try {
      const tags = tagsInput.split(",").map(tag => tag.trim()).filter(Boolean);
      await api("/memories", json({ content: content.trim(), category, source: "user", confidence: 1,
        ...(tags.length ? { tags } : {}),
        ...(projectId ? { project_id: projectId } : {}),
        ...(workspaceId ? { workspace_id: workspaceId } : {}) }));
      setContent(""); setTagsInput(""); await refresh();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  async function archive(id: string) {
    try {
      await api("/memories/" + encodeURIComponent(id) + "/archive" + scopeSuffix(), { method: "POST" });
      // F1: archiving from the inspector leaves the active list; return to the
      // collection so the operator lands on a view that still exists.
      if (level === "record") { setLevel("collection"); setActiveMemoryId(null); }
      await refresh();
    }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }
  async function supersede(id: string) {
    if (!replacement.trim()) return;
    try {
      await api("/memories/" + encodeURIComponent(id) + "/supersede" + scopeSuffix(), json({ content: replacement.trim(), reason: reason.trim() }));
      setReplacing(null); setReplacement(""); setReason("");
      // F1: the corrected record replaces the inspected one; return to the
      // collection where the new record is now visible.
      if (level === "record") { setLevel("collection"); setActiveMemoryId(null); }
      await refresh();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }
  async function review(id: string, approved: boolean) {
    try { await api("/memory-candidates/" + encodeURIComponent(id) + "/review" + scopeSuffix(), json({ approved })); await refresh(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }
  // B8 review correction + F1: lineage navigation. Switch to the status view
  // that contains the prior record, clear the search so it is reachable, mark
  // it for highlight, and open it directly in the record inspector (the prior
  // record may live in a different collection, so resolve that too).
  function revealPriorRecord(id: string, priorStatus: string) {
    setQuery("");
    const nextStatus = priorStatus === "archived" || priorStatus === "superseded" ? priorStatus : "active";
    setStatus(nextStatus);
    setHighlightedMemoryId(id);
    const priorCategory = activeCategory;
    const hit = (byStatus[nextStatus] ?? []).find(m => m.id === id);
    if (hit) setActiveCategory(hit.category);
    else if (priorCategory) setActiveCategory(priorCategory);
    setActiveMemoryId(id);
    setLevel("record");
  }
  useEffect(() => {
    if (!highlightedMemoryId) return;
    document.getElementById("memory-" + highlightedMemoryId)?.scrollIntoView({ block: "center" });
  }, [highlightedMemoryId, items]);
  // F1: move focus to the active level's heading when the operator drills in
  // or back out, so keyboard users always land somewhere meaningful.
  const levelHeadingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => { levelHeadingRef.current?.focus(); }, [level, activeCategory, activeMemoryId]);
  // F1: compact record row for the collection level; the explicit Inspect
  // button keeps keyboard access without nesting interactive controls.
  function recordRow(m: Memory) {
    return <article className={"record-card" + (highlightedMemoryId === m.id ? " record-highlight" : "")} id={recordDomId.get(m.id)} key={m.id}>
      <div className="record-top"><span className="record-category">{m.category}</span><span>{m.source}</span>{m.source === "demo-seed" && <span className="demo-tag">SAMPLE</span>}<span>{Math.round(m.confidence * 100)}% confidence</span>{m.status !== "active" && <span className={"record-status record-status-" + m.status}>{m.status}</span>}</div>
      <p>{m.content}</p>
      {m.supersedes_memory_id && <p className="policy-note">Corrects a prior record{m.supersession_reason ? ": " + m.supersession_reason : ""}.</p>}
      <div className="record-bottom"><small>Added {new Date(m.created_at).toLocaleString()} · Retrieved {m.access_count} time{m.access_count === 1 ? "" : "s"}</small><div className="inline-actions"><button className="quiet-button" onClick={() => openRecord(m.id)}>Inspect</button></div></div>
    </article>;
  }
  return <div className="workspace-page">
    <DemoDataBanner/>
    <div className="workspace-heading"><div><div className="eyebrow">PERSISTENT KNOWLEDGE</div><h1>Memory</h1><p>Explore what Evo retains — collections, topics, and individual records with full provenance.</p></div><span className="workspace-count">{(byStatus.active ?? []).length} active records</span>
      <div className="mem-view-toggle" role="group" aria-label="Memory view mode"><button type="button" className={graphMode ? "current" : ""} aria-pressed={graphMode} onClick={() => setGraphMode(true)}>Graph</button><button type="button" className={graphMode ? "" : "current"} aria-pressed={!graphMode} onClick={() => setGraphMode(false)}>List</button></div></div>
    {error && <div className="workspace-error" role="alert">{error}</div>}
    {graphMode && <section className="workspace-panel memory-graph-section" aria-label="Memory graph">
      <div className="panel-toolbar"><div><h2>Memory graph</h2><p>Plotted view of what Evo retains — categories, subjects, and individual records. Zoom with the scroll wheel or the controls; click a circle for details; drag to pan.</p></div>
        <div className="memory-filters"><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search memories…" aria-label="Search memories"/><select value={status} onChange={e => { setStatus(e.target.value); setHighlightedMemoryId(""); }} aria-label="Record status"><option value="active">Active</option><option value="archived">Archived</option><option value="superseded">Superseded</option></select></div></div>
      <MemoryGraph memories={items} status={status} />
    </section>}
    {!graphMode && <nav className="mem-level-nav" aria-label="Memory levels">
      <button className={"mem-level-link" + (level === "universe" ? " current" : "")} onClick={backToUniverse} disabled={level === "universe"} aria-current={level === "universe" ? "page" : undefined}>Universe</button>
      {level !== "universe" && <><span className="mem-level-sep" aria-hidden="true">/</span>
        <button className={"mem-level-link" + (level === "collection" ? " current" : "")} onClick={backToCollection} disabled={level === "collection"} aria-current={level === "collection" ? "page" : undefined}>{activeCategory ?? "Collection"}</button></>}
      {level === "record" && <><span className="mem-level-sep" aria-hidden="true">/</span><span className="mem-level-current" aria-current="page">Record</span></>}
    </nav>}
    <p className="policy-note mem-scope-note">Scope: global memory plus records scoped to the current project/workspace selection. This is page-level context — individual records do not expose their scope.</p>
    {!graphMode && <>
    {level === "universe" && <section className="workspace-panel" aria-label="Memory collections">
      <div className="panel-toolbar"><div><h2 ref={levelHeadingRef} tabIndex={-1}>Memory universe</h2><p>Collections group what Evo retains. Open a collection to explore its topics and records.</p></div>
        <span className="workspace-count">{(byStatus.archived ?? []).length} archived · {(byStatus.superseded ?? []).length} superseded · {candidates.length} pending review</span></div>
      <div className="mem-collections">
        {collections.map(([name, c]) => <button className="mem-collection-card" key={name} onClick={() => openCollection(name)} aria-label={`Open collection ${name}: ${c.active} active records`}>
          <span className="mem-collection-name">{name}</span>
          <span className="mem-collection-count">{c.active} active</span>
          <span className="mem-collection-meta">{[c.archived ? `${c.archived} archived` : "", c.superseded ? `${c.superseded} superseded` : "", `retrieved ${c.retrieved}×`].filter(Boolean).join(" · ")}</span>
          {c.latest && <span className="mem-collection-meta">last updated {new Date(c.latest).toLocaleDateString()}</span>}
        </button>)}
        {collections.length === 0 && <div className="empty-state">No memories stored{query.trim() ? " match this search" : " yet"}. Add one below, or review candidates detected from conversations.</div>}
      </div>
      {query.trim() && <p className="policy-note">Counts respect the search filter “{query.trim()}”.</p>}
    </section>}
    {level === "collection" && activeCategory && <section className="workspace-panel" aria-label={`Collection ${activeCategory}`}>
      <div className="panel-toolbar"><div><h2 ref={levelHeadingRef} tabIndex={-1}>{activeCategory}</h2><p>{collectionRecords.length} {status} record{collectionRecords.length === 1 ? "" : "s"}, grouped by tags. A record carrying several tags appears under each.</p></div>
        <div className="memory-filters"><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search memories…" aria-label="Search memories"/><select value={status} onChange={e => { setStatus(e.target.value); setHighlightedMemoryId(""); }} aria-label="Record status"><option value="active">Active</option><option value="archived">Archived</option><option value="superseded">Superseded</option></select></div></div>
      {collectionRecords.length >= 200 && <p className="policy-note">Showing the latest 200 {status} records — the API caps each page at 200.</p>}
      <div className="record-list">
        {tagGroups.map(([tag, rows]) => <div className="mem-tag-group" key={tag}>
          <h3 className="mem-tag-header">{tag}<span className="mem-tag-count">{rows.length}</span></h3>
          {rows.map(recordRow)}
        </div>)}
        {tagGroups.length === 0 && <div className="empty-state">No {status} records in this collection{query.trim() ? " match the search" : ""}.</div>}
      </div>
    </section>}
    {level === "record" && <section className="workspace-panel mem-detail" aria-label="Memory record">
      <div className="panel-toolbar"><div><h2 ref={levelHeadingRef} tabIndex={-1}>Record</h2><p>Full content, provenance, and supported operations. In-place editing is not supported by the backend: a correction creates a new record that supersedes this one, preserving history.</p></div>
        <button className="quiet-button" onClick={backToCollection}>← {activeCategory ?? "Collection"}</button></div>
      {activeMemory ? <>
        <div className="mem-detail-content"><p>{activeMemory.content}</p></div>
        {activeMemory.supersedes_memory ? <div className="record-lineage"><p className="policy-note">Corrects prior record{activeMemory.supersession_reason ? ": " + activeMemory.supersession_reason : ""}: “{activeMemory.supersedes_memory.content.length > 140 ? activeMemory.supersedes_memory.content.slice(0, 140).trimEnd() + "…" : activeMemory.supersedes_memory.content}”</p><button className="quiet-button" onClick={() => revealPriorRecord(activeMemory.supersedes_memory!.id, activeMemory.supersedes_memory!.status)}>View prior record</button></div> : activeMemory.supersedes_memory_id ? <p className="policy-note">Corrects a prior record{activeMemory.supersession_reason ? ": " + activeMemory.supersession_reason : ""}.</p> : null}
        <dl className="mem-detail-grid">
          <div><dt>Category</dt><dd>{activeMemory.category}</dd></div>
          <div><dt>Tags</dt><dd>{activeMemory.tags && activeMemory.tags.length ? activeMemory.tags.join(", ") : "none"}</dd></div>
          <div><dt>Source</dt><dd>{activeMemory.source}</dd></div>
          <div><dt>Status</dt><dd>{activeMemory.status}</dd></div>
          <div><dt>Confidence</dt><dd>{Math.round(activeMemory.confidence * 100)}%</dd></div>
          <div><dt>Created</dt><dd>{new Date(activeMemory.created_at).toLocaleString()}</dd></div>
          <div><dt>Updated</dt><dd>{new Date(activeMemory.updated_at).toLocaleString()}</dd></div>
          <div><dt>Retrieved</dt><dd>{activeMemory.access_count} time{activeMemory.access_count === 1 ? "" : "s"}</dd></div>
        </dl>
        <p className="policy-note">Freshness signals come from update time and retrieval count — the API does not expose a per-record last-accessed timestamp.</p>
        {activeMemory.status === "active" && <div className="inline-actions">
          <button className="quiet-button" onClick={() => { setReplacing(replacing === activeMemory.id ? null : activeMemory.id); setReplacement(""); setReason(""); }}>Correct / replace</button>
          <button className="quiet-button danger" onClick={() => void archive(activeMemory.id)}>Archive</button>
        </div>}
        {activeMemory.status !== "active" && <p className="policy-note">This record is {activeMemory.status}; correction and archiving apply to active records.</p>}
        {replacing === activeMemory.id && <div className="supersede-editor"><textarea value={replacement} onChange={e => setReplacement(e.target.value)} placeholder="Enter the corrected memory…" rows={2}/><input value={reason} onChange={e => setReason(e.target.value)} placeholder="Why is this replacing the old record? (optional)"/><div className="inline-actions"><button className="quiet-button" onClick={() => setReplacing(null)}>Cancel</button><button disabled={!replacement.trim()} onClick={() => void supersede(activeMemory.id)}>Save correction</button></div></div>}
      </> : <div className="empty-state">This record is not in the loaded views (the status filter or search may exclude it). <button className="quiet-button" onClick={backToCollection}>Back to collection</button></div>}
    </section>}
    </>}
    <section className="workspace-panel">
      <h2>Test memory recall</h2>
      <p>Preview the records Evo would retrieve for a prompt, including why each result matched.</p>
      <form className="memory-add" onSubmit={previewRecall}>
        <div className="memory-add-footer"><input value={recallQuery} onChange={e => setRecallQuery(e.target.value)} placeholder="Try a natural-language question or topic…" aria-label="Memory recall query"/><button disabled={recallBusy || !recallQuery.trim()}>{recallBusy ? "Searching…" : "Preview recall"}</button></div>
      </form>
      {recallPreview && <div className="record-list">
        <small>{recallPreview.count} results · {recallPreview.retrieval}</small>
        {recallPreview.matches.map((match,index)=><article className="record-card" key={match.id}>
          <div className="record-top"><span className="record-category">#{index+1} · {match.category}</span><span>{match.source}</span><span>rank score {match.score.toFixed(3)}</span></div>
          <p>{match.content}</p>
          <div className="record-bottom"><small>{match.reason} · {Math.round(match.coverage*100)}% query-term coverage</small></div>
        </article>)}
        {recallPreview.count===0 && <div className="empty-state">No active memories matched this query.</div>}
      </div>}
    </section>
    <section className="workspace-panel">
      <div className="panel-toolbar"><div><h2>Review possible duplicates</h2><p>Find records with substantial shared wording. This scan is read-only and never merges or changes memories.</p></div><button className="quiet-button" disabled={reviewBusy} onClick={()=>void scanForDuplicates()}>{reviewBusy?"Scanning…":"Scan memories"}</button></div>
      {reviewResults && <><small>{reviewResults.count} suggestions from {reviewResults.analyzed_records} active records · {reviewResults.method}</small><p className="policy-note">{reviewResults.note}</p>
        <div className="record-list">{reviewResults.suggestions.map((pair,index)=><article className="record-card" key={pair.left.id+":"+pair.right.id}>
          <div className="record-top"><span className="record-category">Possible duplicate #{index+1}</span><span>similarity {pair.similarity.toFixed(2)}</span></div>
          <p><strong>{pair.left.category} · {pair.left.source}</strong><br/>{pair.left.content}</p>
          <p><strong>{pair.right.category} · {pair.right.source}</strong><br/>{pair.right.content}</p>
          <div className="record-bottom"><small>Shared terms: {pair.shared_terms.join(", ")}</small></div>
        </article>)}{reviewResults.count===0&&<div className="empty-state">No strong lexical-overlap candidates found. This does not rule out paraphrases or semantic duplicates.</div>}</div>
      </>}
    </section>
    <section className="workspace-panel">
      <h2>Add a memory</h2>
      <form className="memory-add" onSubmit={addMemory}>
        <textarea value={content} onChange={e => setContent(e.target.value)} placeholder="A fact, preference, project decision, or correction you want Evo to retain…" rows={3}/>
        <div className="memory-add-footer"><select aria-label="Memory category" value={category} onChange={e => setCategory(e.target.value)}>{MEMORY_CATEGORIES.map(value => <option key={value} value={value}>{value}</option>)}</select><input value={tagsInput} onChange={e => setTagsInput(e.target.value)} placeholder="Tags, comma-separated (optional)" aria-label="Memory tags"/><button disabled={busy || !content.trim()}>{busy ? "Saving…" : "Save memory"}</button></div>
      </form>
    </section>
    <section className="workspace-panel">
      <div className="panel-toolbar"><div><h2>Awaiting review</h2><p>Heuristically detected candidates are not used as trusted memories until accepted.</p></div><span className="workspace-count">{candidates.length} pending</span></div>
      <div className="record-list">{candidates.map(item => <article className="record-card candidate-card" key={item.id}><div className="record-top"><span className="record-category">{item.category}</span><span>{item.source}</span>{item.source==="demo-seed"&&<span className="demo-tag">SAMPLE</span>}<span>{Math.round(item.confidence * 100)}% candidate confidence</span></div><p>{item.content}</p><div className="record-bottom"><small>Detected {new Date(item.created_at).toLocaleString()}</small><div className="inline-actions"><button className="quiet-button" onClick={() => void review(item.id, false)}>Reject</button><button onClick={() => void review(item.id, true)}>Accept</button></div></div></article>)}{candidates.length === 0 && <div className="empty-state">Nothing needs review.</div>}</div>
    </section>
  </div>;
}

function taskReviewVerificationLabel(review: TaskWorkspaceReview): string {
  const evidence = review.execution_evidence ?? [];
  if (evidence.length === 0) return "verification not recorded";
  const hasSummary = evidence.some(run => run.verification_summary || run.verification_evidence_summary);
  if (!hasSummary) return `${evidence.length} execution record${evidence.length === 1 ? "" : "s"} · check outcomes unavailable`;
  const passed = evidence.reduce((total, run) =>
    total + (run.verification_evidence_summary?.passed_checks ?? run.verification_summary?.passed ?? 0), 0);
  const failed = evidence.reduce((total, run) =>
    total + (run.verification_evidence_summary?.failed_checks ?? run.verification_summary?.failed ?? 0), 0);
  const otherIssues = evidence.reduce((total, run) =>
    total + (run.verification_evidence_summary?.invalid_checks ?? 0) +
      (run.verification_evidence_summary?.denied_checks ?? 0) +
      (run.verification_evidence_summary?.error_checks ?? 0) +
      (run.verification_evidence_summary?.timed_out_checks ?? 0), 0);
  const notRun = evidence.reduce((total, run) => run.verification_evidence_summary
    ? total + run.verification_evidence_summary.unrecorded_commands
    : total + (run.verification_summary?.not_run ?? 0) + (run.verification_summary?.not_configured ?? 0), 0);
  const unavailableRuns = evidence.filter(run => !run.verification_summary && !run.verification_evidence_summary).length;
  return `Verification: ${passed} passed · ${failed} failed · ${otherIssues} other evidence flags · ${notRun} not run/unrecorded · ${unavailableRuns} execution records without check summaries`;
}

export function ConversationTaskReview({ operationId }: { operationId: string }) {
  const [review, setReview] = useState<TaskWorkspaceReview | null>(null);
  const [operationStatus, setOperationStatus] = useState<string | null>(null);
  const [operationDetail, setOperationDetail] = useState<TaskWorkspaceOperationDetail | null>(null);
  const [reviewRefreshFailed, setReviewRefreshFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const generation = useRef(0);
  const hasChecked = useRef(false);
  const refresh = useCallback(async () => {
    const token = ++generation.current;
    setRefreshing(true);
    if (!hasChecked.current) setLoading(true);
    setError("");
    try {
      const operation = await api<unknown>("/task-workspaces/" + encodeURIComponent(operationId));
      if (token !== generation.current) return;
      if (!isTaskWorkspaceOperationStatusDetail(operation, operationId)) {
        throw new Error("Task workspace operation returned invalid identity, lifecycle, or filesystem evidence.");
      }
      setOperationDetail(operation);
      setOperationStatus(operation.status);
      if (operation.status !== "completed") {
        setReview(null);
        if (operation.status === "failed") {
          setError("Task workspace creation failed; no review artifact is available.");
        }
        return;
      }
      const result = await api<unknown>("/task-workspaces/" + encodeURIComponent(operationId) + "/review");
      if (token !== generation.current) return;
      if (!isTaskWorkspaceReview(result, operationId)) {
        throw new Error("Task workspace review returned invalid or mismatched change evidence.");
      }
      setReview(result);
      setReviewRefreshFailed(false);
    } catch (e) {
      if (token === generation.current) {
        setError(e instanceof Error ? e.message : String(e));
        setReviewRefreshFailed(true);
      }
    } finally {
      if (token === generation.current) { hasChecked.current = true; setLoading(false); setRefreshing(false); }
    }
  }, [operationId]);
  useEffect(() => {
    void refresh();
    return () => { generation.current += 1; };
  }, [refresh]);
  useEffect(() => {
    if (refreshing || review || operationStatus === "completed" || operationStatus === "failed" || operationStatus === "recovery_required") return;
    const interval = window.setInterval(() => void refresh(), 5000);
    return () => window.clearInterval(interval);
  }, [refresh, review, operationStatus, refreshing]);
  return <details className="conversation-task-review">
    <summary>{loading ? "Checking task workspace…" : review ? "Review changes · " + review.changed_file_count + " files · " + (review.stable ? "stable snapshot" : "snapshot needs attention") + " · " + taskReviewVerificationLabel(review) + (reviewRefreshFailed ? " · earlier snapshot" : "") : operationStatus === "provisioning" ? "Preparing isolated workspace…" : operationStatus === "completed" ? "Review artifact unavailable" : operationStatus === "recovery_required" ? "Task workspace needs recovery" : operationStatus === "failed" ? "Task workspace creation failed" : "Task review unavailable"}</summary>
    <div className="conversation-task-review-body">
      <div className="conversation-task-review-toolbar">
        {review && <small>Source {review.source_revision.slice(0, 12)} · Current HEAD {review.current_head.slice(0, 12)} · {review.patch_bytes.toLocaleString()} patch bytes</small>}
        <button type="button" className="quiet-button" disabled={refreshing} onClick={() => void refresh()}>{refreshing ? "Refreshing…" : "Refresh review"}</button>
      </div>
      {error && <p className="activity-error" role="status">{error}</p>}
      {review && reviewRefreshFailed && <p className="conversation-task-review-warning" role="status">Showing previously loaded review evidence; the latest refresh failed. Treat this as an earlier snapshot until a refresh succeeds.</p>}
      {operationDetail?.operation_id === operationId && operationDetail.status === "recovery_required" && <div className="conversation-task-review-warning conversation-task-review-recovery" role="status">
        <strong>Recovery inspection required</strong>
        <p>{operationDetail.recovery_guidance || "Inspect the recorded destination and Git worktree metadata before taking action."}</p>
        <small>Recorded destination: {taskWorkspaceDestinationObservation(operationDetail)} · {operationDetail.error_recorded ? "an error was recorded" : "no error detail was recorded"}</small>
      </div>}
      {operationDetail?.operation_id === operationId && operationDetail.status === "provisioning" && <p className="policy-note" role="status">
        {operationDetail.filesystem.path_is_symlink ? "The recorded destination is a symbolic link; inspect it before taking action." : operationDetail.filesystem.path_is_directory ? "The destination directory exists while provisioning remains unresolved." : operationDetail.filesystem.path_exists ? "The destination path exists but is not a directory." : "The destination directory has not appeared yet."}
      </p>}
      {operationDetail?.operation_id === operationId && operationDetail.status === "failed" && <div className="conversation-task-review-warning conversation-task-review-recovery" role="status">
        <strong>Workspace creation failed; inspect destination before retrying</strong>
        <p>The operation is recorded as failed. Check the destination observation and recorded error state before deciding whether another attempt is safe.</p>
        <small>Recorded destination: {taskWorkspaceDestinationObservation(operationDetail)} · {operationDetail.error_recorded ? "an error was recorded" : "no error detail was recorded"}</small>
      </div>}
      {operationDetail?.operation_id === operationId && operationDetail.status === "completed" && !review && <div className="conversation-task-review-warning conversation-task-review-recovery" role="status">
        <strong>Workspace created; review evidence unavailable</strong>
        <p>The operation is recorded as completed, but its review artifact could not be loaded. Refresh to retry retrieving the review.</p>
        <small>Recorded destination: {taskWorkspaceDestinationObservation(operationDetail)} · {operationDetail.error_recorded ? "an error was recorded" : "no error detail was recorded"}</small>
      </div>}
      {review && <>
        {(!review.stable || review.unstable || review.status !== "ok") && <p className="conversation-task-review-warning" role="status">Review evidence needs attention · {review.status.replaceAll("_", " ")}{review.unstable ? " · workspace changed during review" : ""}</p>}
        <div className="conversation-task-review-files" role="list" aria-label="Changed files">
          {review.changed_files.slice(0, 12).map(file => <div key={file.path} role="listitem"><span>{file.status}</span><code>{file.path}</code></div>)}
          {review.changed_files.length > 12 && <details className="conversation-task-review-more-files" role="listitem">
            <summary>Show {review.changed_files.length - 12} more changed files</summary>
            <div role="list" aria-label="Additional changed files">{review.changed_files.slice(12).map(file => <div key={file.path} role="listitem"><span>{file.status}</span><code>{file.path}</code></div>)}</div>
          </details>}
          {review.changed_files_omitted > 0 && <small role="listitem">{review.changed_files_omitted} additional changed files omitted by the review limit.</small>}
          {review.changed_files.length === 0 && review.changed_files_omitted === 0 && <small role="listitem">No reviewable file changes were found.</small>}
        </div>
        <div className="conversation-task-review-summary">
          <span>{review.file_change_summary.applied} applied</span>
          <span>{review.file_change_summary.pending} pending</span>
          <span>{review.file_change_summary.failed} failed</span>
          <span>{review.file_change_summary.indeterminate} indeterminate</span>
        </div>
        {review.file_change_history.length > 0 && <details className="conversation-task-review-write-history">
          <summary>Inspect {review.file_change_history.length} recorded file writes{review.file_change_summary.total > review.file_change_history.length ? " · " + (review.file_change_summary.total - review.file_change_history.length) + " additional records omitted" : ""}</summary>
          <div role="list" aria-label="Recorded file writes">{review.file_change_history.slice(0, 20).map(change => <div className="conversation-task-review-write" key={change.change_id} role="listitem">
            <div><strong>{change.status.replaceAll("_", " ")}</strong> · <code>{change.path}</code></div>
            <small>{change.size_bytes.toLocaleString()} bytes · {new Date(change.created_at).toLocaleString()}{change.finalized_at ? " · Finalized " + new Date(change.finalized_at).toLocaleString() : ""}</small>
            <small>Before: {change.before_sha256 ? change.before_sha256.slice(0, 12) : "new file"} · After: {change.after_sha256.slice(0, 12)}</small>
            {change.error_code && <small className="conversation-task-review-command-error">Recorded error: {change.error_code.replaceAll("_", " ")}</small>}
          </div>)}
          {review.file_change_history.length > 20 && <small role="listitem">{review.file_change_history.length - 20} additional records hidden in this view.</small>}</div>
        </details>}
        {(review.excluded_files.length > 0 || review.excluded_files_omitted > 0) && <div className="conversation-task-review-warning">Excluded from patch review: {review.excluded_files.slice(0, 5).join(", ") || "additional paths"}{review.excluded_files_omitted > 0 ? ` · ${review.excluded_files_omitted} more omitted` : ""}</div>}
        {(review.unreadable_files.length > 0 || review.unreadable_files_omitted > 0) && <div className="conversation-task-review-warning">Some files could not be read: {review.unreadable_files.slice(0, 5).map(file => file.path).join(", ") || "additional paths"}{review.unreadable_files_omitted > 0 ? ` · ${review.unreadable_files_omitted} more omitted` : ""}</div>}
        {(review.execution_evidence || []).map(run => <section className="conversation-task-review-execution" key={run.run_id} aria-label={"Verification evidence for " + run.kind}>
          <div className="conversation-task-review-execution-heading">
            <strong>Verification · {run.status}</strong>
            <span>{run.verification_state.replaceAll("_", " ")}</span>
            <small>{run.kind} · Started {new Date(run.started_at).toLocaleString()}{run.finished_at ? " · Finished " + new Date(run.finished_at).toLocaleString() : ""}</small>
          </div>
          {run.summary && <p>{run.summary}</p>}
          {run.verification_summary && <div className="conversation-task-review-summary">
            <span>{run.verification_summary.passed} passed</span>
            <span>{run.verification_summary.failed} failed</span>
            <span>{run.verification_summary.not_run} not run</span>
            <span>{run.verification_summary.not_configured} not configured</span>
            <span>{run.verification_summary.not_required} not required</span>
          </div>}
          {!run.verification_summary && !run.verification_evidence_summary && <small className="conversation-task-review-unavailable">Verification check outcomes were not recorded for this execution.</small>}
          {run.verification_evidence_summary && <div className="conversation-task-review-evidence-summary">
            <strong>Evidence coverage · {run.verification_evidence_summary.command_coverage_state.replaceAll("_", " ")}</strong>
            <span>{run.verification_evidence_summary.recorded_checks} recorded / {run.verification_evidence_summary.configured_commands} configured commands</span>
            <span>{run.verification_evidence_summary.unrecorded_commands} unrecorded · {run.verification_evidence_summary.unmatched_checks} unmatched</span>
            <span>{run.verification_evidence_summary.passed_checks} passed · {run.verification_evidence_summary.failed_checks} failed · {run.verification_evidence_summary.invalid_checks} invalid</span>
            <span>{run.verification_evidence_summary.denied_checks} denied · {run.verification_evidence_summary.error_checks} errors · {run.verification_evidence_summary.timed_out_checks} timed out</span>
            <span>Workspace snapshots: {run.verification_evidence_summary.stable_snapshots} stable · {run.verification_evidence_summary.changed_or_incomplete_snapshots} changed/incomplete · {run.verification_evidence_summary.unavailable_snapshots} unavailable</span>
          </div>}
          {run.managed_executions.length > 0 && <details className="conversation-task-review-commands">
            <summary>Inspect {run.managed_executions.length} command executions{run.managed_executions_omitted > 0 ? " · " + run.managed_executions_omitted + " more omitted" : ""}</summary>
            <div role="list" aria-label="Command executions">{run.managed_executions.map(execution => <details className="conversation-task-review-command" key={execution.id} role="listitem">
              <summary><strong>{execution.status}</strong> · <code>{execution.argv.length ? JSON.stringify(execution.argv) : "Command unavailable"}</code>{execution.returncode !== null ? " · exit " + execution.returncode : ""}{execution.elapsed_seconds !== null ? " · " + execution.elapsed_seconds.toFixed(2) + "s" : ""}</summary>
              <div className="conversation-task-review-command-meta">
                <span>Working directory: <code>{execution.working_directory}</code></span>
                <span>Source revision: <code>{execution.source_revision.slice(0, 12)}</code></span>
                <span>Timeout: {execution.timeout_seconds}s</span>
                {execution.approval_source && <span>Approval: {execution.approval_source}</span>}
                {execution.error && <span className="conversation-task-review-command-error">{execution.error}</span>}
              </div>
              {(execution.stdout || execution.stdout_truncated) && <div><small>Standard output{execution.stdout_truncated ? " · truncated" : ""}</small><pre>{execution.stdout || "Output was truncated before capture."}</pre></div>}
              {(execution.stderr || execution.stderr_truncated) && <div><small>Standard error{execution.stderr_truncated ? " · truncated" : ""}</small><pre>{execution.stderr || "Error output was truncated before capture."}</pre></div>}
              {execution.artifacts && execution.artifacts.length > 0 && <div className="conversation-task-review-artifacts" role="list" aria-label="Execution artifacts"><small role="listitem">Execution artifacts</small>{execution.artifacts.map((artifact, index) => <div key={artifact.path + index} role="listitem"><code>{artifact.path}</code> · {artifact.status}{artifact.size_bytes !== undefined ? " · " + artifact.size_bytes + " bytes" : ""}{artifact.reason ? " · " + artifact.reason : ""}</div>)}</div>}
            </details>)}</div>
          </details>}
        </section>)}
        <details className="conversation-task-review-patch">
          <summary>View patch ({review.patch_bytes.toLocaleString()} bytes{review.truncated ? " · truncated" : ""})</summary>
          {review.truncated && <small className="conversation-task-review-warning">Patch is incomplete{review.truncation_reason ? ` · ${review.truncation_reason.replaceAll("_", " ")}` : ""}.</small>}
          <pre>{review.patch || "No patch content."}</pre>
        </details>
      </>}
    </div>
  </details>;
}

type ConversationLaunchWorkspace = {
  workspace_id: string;
  name: string;
  project_id: string;
  checkout_id: string;
  configuration_id: string;
  configuration_revision_id: string;
};
type ConversationLaunchProject = { project_id: string; name: string; status: string };
type ConversationLaunchConfiguration = { configuration_id: string; name: string; status: string; current_revision_id: string };
type ConversationLaunchCheckout = { checkout_id: string; canonical_path: string; availability_status: string };

export function ConversationTaskLauncher({ projectId, workspaceId: conversationWorkspaceId, conversationId, onStarted, onClose, onOpenWorkspaces }: {
  projectId: string;
  workspaceId: string | null;
  conversationId: string;
  onStarted: (runId: string) => void;
  onClose: () => void;
  onOpenWorkspaces: () => void;
}) {
  const [workspaces, setWorkspaces] = useState<Array<ConversationLaunchWorkspace & { checkout_path: string; configuration_name: string }>>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState(conversationWorkspaceId || "");
  const [request, setRequest] = useState("");
  const [isolateWorkspace, setIsolateWorkspace] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [readinessMessage, setReadinessMessage] = useState("");
  const [readinessCheckFailed, setReadinessCheckFailed] = useState(false);
  const [readinessRefresh, setReadinessRefresh] = useState(0);
  const generation = useRef(0);

  useEffect(() => {
    let alive = true;
    const token = ++generation.current;
    setLoading(true);
    setError("");
    setWorkspaces([]);
    setSelectedWorkspaceId("");
    setReadinessMessage("");
    setReadinessCheckFailed(false);
    (async () => {
      try {
        const [workspaceResult, projectResult, configurationResult] = await Promise.all([
          api<unknown>("/workspaces?status=active"),
          api<unknown>("/projects?status=active"),
          api<unknown>("/configurations?status=active"),
        ]);
        const items = (value: unknown, label: string): Record<string, unknown>[] => {
          if (!isTaskWorkspaceRecord(value) || !Array.isArray(value.items) || !value.items.every(isTaskWorkspaceRecord)) {
            throw new Error(label + " registry returned invalid data.");
          }
          return value.items;
        };
        const projects = items(projectResult, "Project").filter(item =>
          typeof item.project_id === "string" && item.status === "active") as unknown as ConversationLaunchProject[];
        const configurations = items(configurationResult, "Configuration").filter(item =>
          typeof item.configuration_id === "string" && typeof item.name === "string" &&
          item.status === "active" && typeof item.current_revision_id === "string" &&
          item.current_revision_id.trim().length > 0) as unknown as ConversationLaunchConfiguration[];
        const projectIds = new Set(projects.map(item => item.project_id));
        const configurationIds = new Set(configurations.map(item => item.configuration_id));
        const activeProjectWorkspaces = items(workspaceResult, "Workspace").filter(item =>
          typeof item.workspace_id === "string" && typeof item.name === "string" &&
          item.project_id === projectId && item.status === "active");
        const identityMatchedProjectWorkspaces = activeProjectWorkspaces.filter(item =>
          typeof item.configuration_id === "string" && configurationIds.has(item.configuration_id));
        const configuredProjectWorkspaces = identityMatchedProjectWorkspaces.filter(item =>
          typeof item.configuration_revision_id === "string" &&
          configurations.some(configuration =>
            configuration.configuration_id === item.configuration_id &&
            configuration.current_revision_id === item.configuration_revision_id,
          ));
        const scopedWorkspaces = configuredProjectWorkspaces.filter(item =>
          !conversationWorkspaceId || item.workspace_id === conversationWorkspaceId);
        const candidates = scopedWorkspaces.filter(item =>
          typeof item.checkout_id === "string") as unknown as ConversationLaunchWorkspace[];
        const checkoutIds = [...new Set(candidates.map(item => item.checkout_id))];
        const checkoutEntries = await Promise.all(checkoutIds.map(async id => {
          try {
            const checkout = await api<unknown>("/checkouts/" + encodeURIComponent(id));
            if (!isTaskWorkspaceRecord(checkout) || checkout.checkout_id !== id ||
                typeof checkout.canonical_path !== "string" || checkout.availability_status !== "available") return null;
            return [id, checkout as unknown as ConversationLaunchCheckout] as const;
          } catch { return null; }
        }));
        if (!alive || token !== generation.current) return;
        const checkouts = new Map(checkoutEntries.filter((entry): entry is readonly [string, ConversationLaunchCheckout] => entry !== null));
        const configurationNames = new Map(configurations.map(configuration =>
          [configuration.configuration_id, configuration.name],
        ));
        const executable = candidates.filter(item => checkouts.has(item.checkout_id)).map(item => ({
          ...item,
          checkout_path: checkouts.get(item.checkout_id)!.canonical_path,
          configuration_name: configurationNames.get(item.configuration_id) || "Configuration unavailable",
        }));
        let readiness = "";
        if (!projectIds.has(projectId)) readiness = "This project is not active. Reactivate it before starting a coding task.";
        else if (activeProjectWorkspaces.length === 0) readiness = "No active execution workspace is registered for this project. Create or activate a workspace first.";
        else if (configurations.length === 0) readiness = "No active configuration is available. Create or activate a configuration, then assign it to a workspace.";
        else if (configuredProjectWorkspaces.length === 0 && identityMatchedProjectWorkspaces.length > 0) readiness = "A workspace is linked to an active configuration, but not its current revision. Update the workspace configuration association before starting a task.";
        else if (configuredProjectWorkspaces.length === 0) readiness = "Active workspaces exist, but none is linked to an active configuration.";
        else if (scopedWorkspaces.length === 0 && conversationWorkspaceId) readiness = "This conversation is scoped to a workspace that is not currently eligible. Switch to a project-wide conversation or update the workspace.";
        else if (scopedWorkspaces.length > 0 && candidates.length === 0) readiness = "No registered checkout is attached to the eligible workspace. Attach an existing checkout before starting a task.";
        else if (executable.length === 0) readiness = "The registered checkout is not confirmed available. Refresh its availability or attach another existing checkout.";
        if (alive && token === generation.current) setReadinessMessage(readiness);
        setWorkspaces(executable);
        setSelectedWorkspaceId(current => {
          if (current && executable.some(item => item.workspace_id === current)) return current;
          return executable[0]?.workspace_id || "";
        });
      } catch (e) {
        if (alive && token === generation.current) {
          setError(e instanceof Error ? e.message : String(e));
          setReadinessMessage("Workspace readiness could not be confirmed because registry data could not be loaded.");
          setReadinessCheckFailed(true);
        }
      } finally {
        if (alive && token === generation.current) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [projectId, conversationWorkspaceId, readinessRefresh]);

  async function start(event: FormEvent) {
    event.preventDefault();
    const selectedWorkspace = workspaces.find(item => item.workspace_id === selectedWorkspaceId);
    if (!selectedWorkspace || !request.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<unknown>("/agents", json({
        request: request.trim(),
        workspace_id: selectedWorkspace.workspace_id,
        isolate_workspace: isolateWorkspace,
        conversation_id: conversationId,
      }));
      if (!isTaskWorkspaceRecord(result) || typeof result.run_id !== "string" || !result.run_id.trim() ||
          (result.task_workspace_operation_id !== undefined &&
            (typeof result.task_workspace_operation_id !== "string" || !result.task_workspace_operation_id.trim()))) {
        throw new Error("Agent start returned invalid run or task workspace identity evidence.");
      }
      onStarted(result.run_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return <section className="workspace-panel conversation-task-launcher" aria-label="Start a coding task" aria-busy={loading || busy}>
    <div className="panel-toolbar">
      <div><h2>Start a coding task</h2><p>Launch work from this conversation. Progress, approvals, and results will remain attached to this chat.</p></div>
      <button type="button" className="quiet-button" onClick={onClose} disabled={busy}>Close</button>
    </div>
    {error && <div className="workspace-error" role="alert">{error}</div>}
    {loading ? <p className="policy-note">Checking registered execution workspaces…</p> : <form className="agent-launch" onSubmit={start}>
      <label className="policy-note" htmlFor="conversation-task-request">What should Evo do?</label>
      <textarea id="conversation-task-request" value={request} onChange={event => setRequest(event.target.value)} rows={3} placeholder="Describe the coding task. Evo will inspect first and request approval before file writes or commands." disabled={busy}/>
      <div className="agent-launch-footer">
        <select aria-label="Execution workspace" value={selectedWorkspaceId} onChange={event => setSelectedWorkspaceId(event.target.value)} disabled={busy || workspaces.length === 0}>
          <option value="">Select an executable workspace…</option>
          {workspaces.map(item => <option key={item.workspace_id} value={item.workspace_id}>{item.name} · {item.configuration_name} — {item.checkout_path}</option>)}
        </select>
        <button type="submit" disabled={busy || !request.trim() || !selectedWorkspaceId}>{busy ? "Starting…" : "Start task"}</button>
      </div>
      <label className="policy-note conversation-task-isolation"><input type="checkbox" checked={isolateWorkspace} onChange={event => setIsolateWorkspace(event.target.checked)} disabled={busy}/> Create a separate, revision-pinned task worktree (requires a clean source checkout)</label>
      {workspaces.length === 0 && <div className="conversation-task-prerequisite"><p className="policy-note">{readinessMessage || "No executable workspace is available in this conversation’s project scope. An active project, configuration, registered checkout, and workspace are required."}</p>{readinessCheckFailed && <button type="button" className="quiet-button" disabled={loading || busy} onClick={() => setReadinessRefresh(value => value + 1)}>Retry readiness check</button>}<button type="button" className="quiet-button" onClick={onOpenWorkspaces}>Manage workspaces</button></div>}
    </form>}
    <p className="policy-note">Inspection is read-only. File writes and allowlisted commands retain their existing approval requirements. Cancellation and recovery remain available in task activity.</p>
  </section>;
}

// F2a: visual workflow editor surface. The backend execution model is a
// bounded sequential plan (orchestration.py): steps run one after another
// and a failed step stops the plan. The canvas is a view and authoring
// surface over that real contract — not arbitrary graph execution — and
// proposed plans are immutable; changing steps means authoring a new plan.
function PlanWorkflowView({ plan }: { plan: AgentPlan }) {
  const [selectedStepId, setSelectedStepId] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"canvas" | "list">("canvas");
  useEffect(() => {
    if (!plan.steps.some(step => step.id === selectedStepId)) {
      setSelectedStepId(plan.steps[0]?.id ?? null);
    }
  }, [plan, selectedStepId]);
  const selectedStep = plan.steps.find(step => step.id === selectedStepId) ?? null;
  return <div className="wf-surface">
    <div className="wf-toolbar">
      <div className="wf-view-toggle" role="group" aria-label="Workflow view">
        <button type="button" className={"quiet-button" + (viewMode === "canvas" ? " wf-active" : "")} aria-pressed={viewMode === "canvas"} onClick={() => setViewMode("canvas")}>Canvas</button>
        <button type="button" className={"quiet-button" + (viewMode === "list" ? " wf-active" : "")} aria-pressed={viewMode === "list"} onClick={() => setViewMode("list")}>List</button>
      </div>
      <p className="policy-note wf-limitation">Sequential execution model: steps run one after another; a failed step stops the plan. The canvas is not arbitrary graph execution, and proposed plans are immutable — author a new plan to change steps.</p>
    </div>
    {viewMode === "canvas" ? <div className="wf-layout">
      <div className="wf-canvas" aria-label="Workflow steps">
        {plan.steps.map((step, index) => <div className="wf-node-wrap" key={step.id}>
          {index > 0 && <div className="wf-connector" aria-hidden="true"><span>↓</span><small>then</small></div>}
          <button type="button" className={"wf-node" + (selectedStepId === step.id ? " selected" : "")} aria-pressed={selectedStepId === step.id} onClick={() => setSelectedStepId(step.id)}>
            <span className="wf-node-position">{index + 1}</span>
            <span className="wf-node-body"><strong>{step.title}</strong><small>{step.expected_outcome}</small></span>
            <span className={"run-status " + step.status}>{step.status}</span>
          </button>
        </div>)}
      </div>
      <aside className="wf-inspector" aria-label="Step inspector">
        {selectedStep ? <>
          <div className="record-top"><strong>Step {selectedStep.position + 1} — {selectedStep.title}</strong><span className={"run-status " + selectedStep.status}>{selectedStep.status}</span><span>verification: {selectedStep.verification_status || "not recorded"}</span></div>
          <p><strong>Description.</strong> {selectedStep.description}</p>
          <p><strong>Expected outcome.</strong> {selectedStep.expected_outcome}</p>
          <p><strong>Verification.</strong> {selectedStep.verification}</p>
          {(selectedStep.verification_commands || []).length > 0 && <p><strong>Verification commands.</strong> {(selectedStep.verification_commands || []).map((command: any) => JSON.stringify(command)).join(" | ")}</p>}
          {(selectedStep.verification_checks || []).length > 0 && <pre>{(selectedStep.verification_checks || []).map((check: any) => `$ ${Array.isArray(check.command) ? JSON.stringify(check.command) : ""}\nexit ${check.exit_code}\n${check.stdout || ""}${check.stderr ? `\n${check.stderr}` : ""}`).join("\n---\n")}</pre>}
          {selectedStep.result && <pre>{selectedStep.result}</pre>}
        </> : <div className="empty-state">Select a step to inspect its configuration and recorded evidence.</div>}
      </aside>
    </div> : <div className="event-list">{plan.steps.map(step => <article className="event-card" key={step.id}><div className="event-head"><strong>{step.position + 1}. {step.title}</strong><span className={"run-status " + step.status}>{step.status}</span></div><p>{step.description}</p><small>Expected: {step.expected_outcome}</small><small>Verify: {step.verification}</small><small>Verification status: {step.verification_status || "unknown"}</small>{(step.verification_commands || []).length > 0 && <small>Verification commands: {(step.verification_commands || []).map((command: any) => JSON.stringify(command)).join(" | ")}</small>}{(step.verification_checks || []).length > 0 && <pre>{(step.verification_checks || []).map((check: any) => `$ ${Array.isArray(check.command) ? JSON.stringify(check.command) : ""}\nexit ${check.exit_code}\n${check.stdout || ""}${check.stderr ? `\n${check.stderr}` : ""}`).join("\n---\n")}</pre>}{step.result && <pre>{step.result}</pre>}</article>)}</div>}
  </div>;
}

type AuthorStep = { title: string; description: string; expectedOutcome: string; verification: string; commands: string[] };

function emptyAuthorStep(): AuthorStep {
  return { title: "", description: "", expectedOutcome: "", verification: "", commands: [] };
}

// F2b wiring: client-authored sequential plans persist through
// POST /agents/plans with an explicit steps array. Bounds and the command
// allowlist are enforced server-side by the same gates the LLM path uses;
// API errors surface here verbatim.
function AuthorWorkflowForm({ workspaceId, conversationId, request, onCreated }: {
  workspaceId: string;
  conversationId?: string | null;
  request: string;
  onCreated: (plan: AgentPlan) => void;
}) {
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [steps, setSteps] = useState<AuthorStep[]>([emptyAuthorStep()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function updateStep(index: number, patch: Partial<AuthorStep>) {
    setSteps(current => current.map((step, i) => i === index ? { ...step, ...patch } : step));
  }
  function moveStep(index: number, delta: number) {
    setSteps(current => {
      const target = index + delta;
      if (target < 0 || target >= current.length) return current;
      const next = [...current];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !title.trim() || !summary.trim() || !workspaceId) return;
    setBusy(true); setError("");
    try {
      const result = await api<unknown>("/agents/plans", json({
        request: (request.trim() || title.trim()).slice(0, 12000),
        workspace_id: workspaceId,
        ...(conversationId ? { conversation_id: conversationId } : {}),
        title: title.trim(), summary: summary.trim(),
        steps: steps.map(step => ({
          title: step.title.trim(), description: step.description.trim(),
          expected_outcome: step.expectedOutcome.trim(), verification: step.verification.trim(),
          // one argv part per line; empty lines are dropped
          verification_commands: step.commands
            .map(command => command.split("\n").map(part => part.trim()).filter(Boolean))
            .filter(parts => parts.length > 0),
        })),
      }));
      if (!isTaskWorkspaceRecord(result) || typeof result.id !== "string" || !isAgentPlanDetail(result, result.id)) {
        throw new Error("Authored plan returned invalid lifecycle or step evidence.");
      }
      onCreated(result);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  return <form className="wf-author" onSubmit={submit}>
    <h3>Author a workflow</h3>
    <p className="policy-note">Steps persist as a proposed plan through the real API. Every step needs at least one verification command matching the workspace command allowlist; execution still requires your approval.</p>
    <div className="wf-author-fields">
      <label><strong>Plan title</strong><input value={title} maxLength={160} onChange={e => setTitle(e.target.value)} placeholder="What this workflow accomplishes" aria-label="Plan title"/></label>
      <label><strong>Summary</strong><textarea value={summary} maxLength={3000} rows={2} onChange={e => setSummary(e.target.value)} placeholder="Why this sequence of steps" aria-label="Plan summary"/></label>
    </div>
    <div className="wf-author-steps">
      {steps.map((step, index) => <div className="wf-author-step" key={index}>
        <div className="wf-author-step-head"><strong>Step {index + 1}</strong>
          <div className="inline-actions">
            <button type="button" className="quiet-button" disabled={index === 0} onClick={() => moveStep(index, -1)} aria-label={`Move step ${index + 1} earlier`}>↑</button>
            <button type="button" className="quiet-button" disabled={index === steps.length - 1} onClick={() => moveStep(index, 1)} aria-label={`Move step ${index + 1} later`}>↓</button>
            <button type="button" className="quiet-button danger" disabled={steps.length === 1} onClick={() => setSteps(current => current.filter((_, i) => i !== index))} aria-label={`Remove step ${index + 1}`}>Remove</button>
          </div>
        </div>
        <input value={step.title} maxLength={160} onChange={e => updateStep(index, { title: e.target.value })} placeholder="Step title" aria-label={`Step ${index + 1} title`}/>
        <textarea value={step.description} maxLength={3000} rows={2} onChange={e => updateStep(index, { description: e.target.value })} placeholder="What the step does" aria-label={`Step ${index + 1} description`}/>
        <input value={step.expectedOutcome} maxLength={1000} onChange={e => updateStep(index, { expectedOutcome: e.target.value })} placeholder="Expected outcome" aria-label={`Step ${index + 1} expected outcome`}/>
        <input value={step.verification} maxLength={1000} onChange={e => updateStep(index, { verification: e.target.value })} placeholder="How success is verified" aria-label={`Step ${index + 1} verification`}/>
        <div className="wf-author-commands">
          <small>Verification commands — one argv part per line; must match the workspace allowlist</small>
          {step.commands.map((command, ci) => <div className="wf-command-row" key={ci}>
            <textarea value={command} rows={2} onChange={e => updateStep(index, { commands: step.commands.map((c, i2) => i2 === ci ? e.target.value : c) })} aria-label={`Step ${index + 1} command ${ci + 1}`} placeholder={"python\n-c\nprint('ok')"} />
            <button type="button" className="quiet-button danger" onClick={() => updateStep(index, { commands: step.commands.filter((_, i2) => i2 !== ci) })} aria-label={`Remove command ${ci + 1} of step ${index + 1}`}>×</button>
          </div>)}
          <button type="button" className="quiet-button" onClick={() => updateStep(index, { commands: [...step.commands, ""] })}>Add command</button>
        </div>
      </div>)}
    </div>
    <div className="inline-actions wf-author-actions">
      <button type="button" className="quiet-button" disabled={steps.length >= 12} onClick={() => setSteps(current => [...current, emptyAuthorStep()])}>Add step</button>
      <button type="submit" disabled={busy || !title.trim() || !summary.trim() || !workspaceId}>{busy ? "Saving…" : "Save workflow as proposed plan"}</button>
    </div>
    {error && <div className="workspace-error" role="alert">{error}</div>}
    {!workspaceId && <p className="policy-note">Select an executable workspace above first — authored plans are stored against that workspace.</p>}
  </form>;
}

export function AgentsWorkspace({ projectId, workspaceId: scopeWorkspaceId, conversationId, focusRunId, onScopeChange, onOpenConversation }: {
  projectId: string | null;
  workspaceId: string | null;
  conversationId?: string | null;
  focusRunId?: string | null;
  onScopeChange: (projectId: string | null, workspaceId: string | null) => void;
  onOpenConversation?: (projectId: string, conversationId: string) => void;
}) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [request, setRequest] = useState("");
  const [workspaceId, setWorkspaceId] = useState("");
  const [isolateWorkspace, setIsolateWorkspace] = useState(false);
  const [taskReview, setTaskReview] = useState<TaskWorkspaceReview | null>(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [taskReviewError, setTaskReviewError] = useState("");
  const [taskOperations, setTaskOperations] = useState<TaskWorkspaceOperation[]>([]);
  const [taskOperationDetail, setTaskOperationDetail] = useState<TaskWorkspaceOperationDetail | null>(null);
  const [taskOperationBusy, setTaskOperationBusy] = useState(false);
  const [taskOperationError, setTaskOperationError] = useState("");
  const taskOperationGeneration = useRef(0);
  const [taskFiles, setTaskFiles] = useState<TaskWorkspaceFileListing | null>(null);
  const [taskFileContent, setTaskFileContent] = useState<TaskWorkspaceFileContent | null>(null);
  const [taskFileDraft, setTaskFileDraft] = useState("");
  const [taskFileChanges, setTaskFileChanges] = useState<TaskWorkspaceFileChanges | null>(null);
  const taskFileGeneration = useRef(0);
  const taskFileChangesGeneration = useRef(0);
  const taskFileWriteGeneration = useRef(0);
  const [newTaskFilePath, setNewTaskFilePath] = useState("");
  const [taskFileSaving, setTaskFileSaving] = useState(false);
  const [taskFilePath, setTaskFilePath] = useState("");
  const [taskFileBusy, setTaskFileBusy] = useState(false);
  const [taskFileError, setTaskFileError] = useState("");
  const taskReviewGeneration = useRef(0);
  const selectedRunRef = useRef<string | null>(selected);
  selectedRunRef.current = selected;
  function resetTaskWorkspaceInspection() {
    taskReviewGeneration.current += 1;
    taskFileGeneration.current += 1;
    taskFileChangesGeneration.current += 1;
    taskFileWriteGeneration.current += 1;
    setTaskReview(null); setTaskReviewError(""); setReviewBusy(false);
    setTaskFiles(null); setTaskFileContent(null); setTaskFileDraft(""); setTaskFileChanges(null);
    setNewTaskFilePath(""); setTaskFilePath(""); setTaskFileError(""); setTaskFileBusy(false);
  }
  const [registryWorkspaces, setRegistryWorkspaces] = useState<RegistryWorkspace[]>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [configurations, setConfigurations] = useState<ConfigurationSummary[]>([]);
  const [checkouts, setCheckouts] = useState<Record<string, CheckoutSummary>>({});
  const runDetailGeneration = useRef(0);
  const planDetailGeneration = useRef(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const scopeParams = useCallback(() => {
    const params = new URLSearchParams();
    if (projectId) params.set("project_id", projectId);
    if (scopeWorkspaceId) params.set("workspace_id", scopeWorkspaceId);
    return params;
  }, [projectId, scopeWorkspaceId]);
  const scopeSuffix = useCallback(() => {
    const params = scopeParams();
    return params.toString() ? "?" + params.toString() : "";
  }, [scopeParams]);
  const scopeKey = `${projectId || "global"}:${scopeWorkspaceId || ""}`;
  const scopeKeyRef = useRef(scopeKey);
  scopeKeyRef.current = scopeKey;
  const runsGeneration = useRef(0);
  const plansGeneration = useRef(0);
  const [plans, setPlans] = useState<AgentPlanSummary[]>([]);
  const [plan, setPlan] = useState<AgentPlan | null>(null);
  const [planning, setPlanning] = useState(false);
  // F2a: manual authoring surface for client-authored sequential plans.
  const [authoring, setAuthoring] = useState(false);
  const refresh = useCallback(async () => {
    const requestId = ++runsGeneration.current;
    const requestedScope = scopeKey;
    try {
      const runParams = new URLSearchParams({ limit: "100" });
      if (projectId) runParams.set("project_id", projectId);
      if (!focusRunId && scopeWorkspaceId) runParams.set("workspace_id", scopeWorkspaceId);
      const rows = await api<unknown>("/agents?" + runParams.toString());
      if (requestId === runsGeneration.current && scopeKeyRef.current === requestedScope) {
        if (!isRunList(rows)) throw new Error("Agent run list returned invalid or duplicate records.");
        setRuns(rows);
      }
      const taskParams = new URLSearchParams({limit:"100"});
      if (projectId) taskParams.set("project_id", projectId);
      try {
        const taskRows = await api<unknown>("/task-workspaces?" + taskParams.toString());
        if (requestId === runsGeneration.current && scopeKeyRef.current === requestedScope) {
          if (!isTaskWorkspaceOperationList(taskRows, projectId)) throw new Error("Task workspace operation list returned invalid, duplicate, or cross-project records.");
          setTaskOperations(taskRows.items);
          setTaskOperationError("");
        }
      } catch (taskError) {
        if (requestId === runsGeneration.current && scopeKeyRef.current === requestedScope) {
          setTaskOperationError(taskError instanceof Error ? taskError.message : String(taskError));
        }
      }
    } catch (e) {
      if (requestId === runsGeneration.current && scopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    }
  }, [projectId, scopeWorkspaceId, focusRunId, scopeKey]);
  const refreshPlans = useCallback(async () => {
    const requestId = ++plansGeneration.current;
    const requestedScope = scopeKey;
    try {
      // F2 fix: build ONE query string. Concatenating scopeSuffix() onto
      // "?limit=30" produced "limit=30?project_id=..." — a 422 int_parsing
      // error that silently emptied the scoped plan list.
      const params = new URLSearchParams({ limit: "30" });
      scopeParams().forEach((value, key) => params.set(key, value));
      const rows = await api<unknown>("/agents/plans?" + params.toString());
      if (requestId === plansGeneration.current && scopeKeyRef.current === requestedScope) {
        if (!isAgentPlanSummaryList(rows)) throw new Error("Agent plan list returned invalid or duplicate records.");
        setPlans(rows);
      }
    } catch (e) {
      if (requestId === plansGeneration.current && scopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    }
  }, [scopeParams, scopeKey]);
  const loadPlan = useCallback(async (id: string) => {
    const token = ++planDetailGeneration.current;
    try {
      const result = await api<unknown>("/agents/plans/" + encodeURIComponent(id) + scopeSuffix());
      if (token !== planDetailGeneration.current) return;
      if (!isAgentPlanDetail(result, id)) throw new Error("Agent plan detail returned invalid or mismatched lifecycle evidence.");
      setPlan(result);
    } catch (e) {
      if (token !== planDetailGeneration.current) return;
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [scopeSuffix]);
  const refreshDetail = useCallback(async (id: string, projectWide = false) => {
    const token = ++runDetailGeneration.current;
    try {
      const params = new URLSearchParams();
      if (projectId) params.set("project_id", projectId);
      if (!projectWide && scopeWorkspaceId) params.set("workspace_id", scopeWorkspaceId);
      const suffix = params.toString() ? "?" + params.toString() : "";
      const result = await api<unknown>("/agents/" + encodeURIComponent(id) + suffix);
      if (token !== runDetailGeneration.current || selectedRunRef.current !== id) return;
      if (!isRunDetail(result, id)) throw new Error("Agent run detail returned invalid or mismatched event evidence.");
      setDetail(result);
    } catch (e) {
      if (token !== runDetailGeneration.current || selectedRunRef.current !== id) return;
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [projectId, scopeWorkspaceId]);
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [workspaceResult, projectResult, configurationResult] = await Promise.all([
          api<{items: RegistryWorkspace[]}>("/workspaces?status=active"),
          api<{items: ProjectSummary[]}>("/projects?status=active"),
          api<{items: ConfigurationSummary[]}>("/configurations?status=active"),
        ]);
        if (!alive) return;
        setRegistryWorkspaces(workspaceResult.items);
        setProjects(projectResult.items);
        setConfigurations(configurationResult.items);
        const checkoutIds = [...new Set(workspaceResult.items.map(item => item.checkout_id).filter(Boolean))] as string[];
        const checkoutEntries = await Promise.all(checkoutIds.map(async id => {
          try { return [id, await api<CheckoutSummary>("/checkouts/" + encodeURIComponent(id))] as const; }
          catch { return [id, null] as const; }
        }));
        if (!alive) return;
        const next: Record<string, CheckoutSummary> = {};
        for (const [id, checkout] of checkoutEntries) if (checkout) next[id] = checkout;
        setCheckouts(next);
      } catch (e) { if (alive) setError(e instanceof Error ? e.message : String(e)); }
    })();
    return () => { alive = false; };
  }, []);
  useEffect(() => {
    if (!selected) runDetailGeneration.current += 1;
    taskFileGeneration.current += 1;
    taskFileChangesGeneration.current += 1;
    taskFileWriteGeneration.current += 1;
    setTaskFiles(null);
    setTaskFileContent(null);
    setTaskFileDraft("");
    setTaskFileChanges(null);
    setNewTaskFilePath("");
    setTaskFilePath("");
    setTaskFileError("");
    setTaskFileBusy(false);
    setTaskFileSaving(false);
  }, [selected]);
  useEffect(() => {
    void refresh(); void refreshPlans();
    const changed=()=>{void refresh();void refreshPlans();if(selected)void refreshDetail(selected);};
    window.addEventListener("evo-demo-data-changed",changed);
    const handle = window.setInterval(() => { void refresh(); void refreshPlans(); if (selected) void refreshDetail(selected); if (plan) void loadPlan(plan.id); }, 1800);
    return () => {window.clearInterval(handle);window.removeEventListener("evo-demo-data-changed",changed);};
  }, [refresh, refreshDetail, refreshPlans, loadPlan, selected, plan?.id]);
  async function inspectTaskOperation(operationId: string) {
    const token = ++taskOperationGeneration.current;
    const expected = taskOperations.find(item => item.operation_id === operationId);
    setTaskOperationBusy(true); setTaskOperationError(""); setTaskOperationDetail(null);
    try {
      if (!expected) throw new Error("Task workspace operation is no longer present in the loaded project registry; refresh before inspecting it.");
      const result = await api<unknown>("/task-workspaces/" + encodeURIComponent(operationId));
      if (token !== taskOperationGeneration.current) return;
      if (!isTaskWorkspaceOperationDetail(result, operationId, expected)) throw new Error("Task workspace operation detail returned invalid, changed, or mismatched lifecycle evidence.");
      setTaskOperationDetail(result);
    } catch (e) {
      if (token === taskOperationGeneration.current) setTaskOperationError(e instanceof Error ? e.message : String(e));
    } finally { if (token === taskOperationGeneration.current) setTaskOperationBusy(false); }
  }
  function confirmTaskFileNavigation(): boolean {
    if (!taskFileContent || taskFileDraft === taskFileContent.content) return true;
    return window.confirm("Discard unsaved edits to " + taskFileContent.path + " and continue?");
  }
  function navigateTaskFileDirectory(operationId: string, path = "") {
    if (!confirmTaskFileNavigation()) return;
    void loadTaskFiles(operationId, path);
  }
  function inspectTaskFile(operationId: string, path: string) {
    if (!confirmTaskFileNavigation()) return;
    void openTaskFile(operationId, path);
  }
  async function loadTaskFiles(operationId: string, path = "") {
    const token = ++taskFileGeneration.current;
    const requestedRunId = selectedRunRef.current;
    setTaskFileBusy(true); setTaskFileError(""); setTaskFileContent(null); setTaskFileDraft("");
    try {
      const params = new URLSearchParams({path, limit:"200"});
      const result = await api<unknown>("/task-workspaces/" + encodeURIComponent(operationId) + "/files?" + params.toString());
      if (token !== taskFileGeneration.current || selectedRunRef.current !== requestedRunId) return;
      if (!isTaskWorkspaceFileListing(result, operationId, path)) throw new Error("Task workspace file listing returned invalid or mismatched data.");
      setTaskFiles(result); setTaskFilePath(path); setTaskFileDraft("");
    } catch (e) {
      if (token === taskFileGeneration.current && selectedRunRef.current === requestedRunId) setTaskFileError(e instanceof Error ? e.message : String(e));
    } finally { if (token === taskFileGeneration.current && selectedRunRef.current === requestedRunId) setTaskFileBusy(false); }
  }
  async function openTaskFile(operationId: string, path: string) {
    const token = ++taskFileGeneration.current;
    const requestedRunId = selectedRunRef.current;
    setTaskFileBusy(true); setTaskFileError(""); setTaskFileContent(null);
    try {
      const params = new URLSearchParams({path, max_bytes:"262144"});
      const result = await api<unknown>("/task-workspaces/" + encodeURIComponent(operationId) + "/file?" + params.toString());
      if (token !== taskFileGeneration.current || selectedRunRef.current !== requestedRunId) return;
      if (!isTaskWorkspaceFileContent(result, operationId, path)) throw new Error("Task workspace file content returned invalid or mismatched data.");
      setTaskFileContent(result); setTaskFileDraft(result.content);
    } catch (e) {
      if (token === taskFileGeneration.current && selectedRunRef.current === requestedRunId) setTaskFileError(e instanceof Error ? e.message : String(e));
    } finally { if (token === taskFileGeneration.current && selectedRunRef.current === requestedRunId) setTaskFileBusy(false); }
  }
  async function loadTaskChanges(operationId: string) {
    const token = ++taskFileChangesGeneration.current;
    const requestedRunId = selectedRunRef.current;
    try {
      const result = await api<unknown>("/task-workspaces/" + encodeURIComponent(operationId) + "/changes?limit=100");
      if (!isTaskWorkspaceFileChanges(result, operationId)) throw new Error("Task workspace file change history returned invalid or mismatched data.");
      if (token === taskFileChangesGeneration.current && selectedRunRef.current === requestedRunId) setTaskFileChanges(result);
    } catch (e) {
      if (token === taskFileChangesGeneration.current && selectedRunRef.current === requestedRunId) setTaskFileError(e instanceof Error ? e.message : String(e));
    }
  }
  async function createTaskFile(operationId: string) {
    const requestedRunId = selectedRunRef.current;
    const requestGeneration = taskFileGeneration.current;
    const path = newTaskFilePath.trim();
    if (!path || taskFileSaving) return;
    if (!confirmTaskFileNavigation()) return;
    if (!window.confirm("Create " + path + " inside this isolated task workspace?")) return;
    const writeToken = ++taskFileWriteGeneration.current;
    setTaskFileSaving(true); setTaskFileError("");
    try {
      const result = await api<unknown>(
        "/task-workspaces/" + encodeURIComponent(operationId) + "/file",
        json({path,content:"",expected_sha256:null,approved:true}),
      );
      if (!isTaskWorkspaceFileChange(result, operationId, path)) throw new Error("Task workspace file creation returned invalid or mismatched change evidence; verify the workspace before retrying.");
      if (selectedRunRef.current !== requestedRunId || taskFileGeneration.current !== requestGeneration) return;
      setNewTaskFilePath("");
      await loadTaskFiles(operationId, taskFilePath);
      await openTaskFile(operationId, result.path);
      await loadTaskChanges(operationId);
    } catch (e) { if (selectedRunRef.current === requestedRunId && taskFileGeneration.current === requestGeneration) setTaskFileError(e instanceof Error ? e.message : String(e)); }
    finally { if (taskFileWriteGeneration.current === writeToken) setTaskFileSaving(false); }
  }
  async function saveTaskFile(operationId: string) {
    const requestedRunId = selectedRunRef.current;
    const requestGeneration = taskFileGeneration.current;
    if (!taskFileContent || taskFileContent.operation_id !== operationId || taskFileSaving) return;
    if (taskFileContent.truncated) {
      setTaskFileError("This file preview is truncated at " + taskFileContent.max_bytes.toLocaleString() + " bytes. Saving a partial preview could destroy content, so editing is disabled. Use a larger-file workflow before changing this file.");
      return;
    }
    if (!window.confirm("Apply the edited contents of " + taskFileContent.path + " to this isolated task workspace? This changes only the task worktree.")) return;
    const writeToken = ++taskFileWriteGeneration.current;
    setTaskFileSaving(true); setTaskFileError("");
    try {
      const result = await api<unknown>(
        "/task-workspaces/" + encodeURIComponent(operationId) + "/file",
        json({path:taskFileContent.path,content:taskFileDraft,expected_sha256:taskFileContent.sha256,approved:true}),
      );
      if (!isTaskWorkspaceFileChange(result, operationId, taskFileContent.path)) throw new Error("Task workspace file save returned invalid or mismatched change evidence; verify the workspace before retrying.");
      if (selectedRunRef.current !== requestedRunId || taskFileGeneration.current !== requestGeneration) return;
      await loadTaskFiles(operationId, taskFilePath);
      await openTaskFile(operationId, result.path);
      await loadTaskChanges(operationId);
      await loadTaskReview(operationId);
    } catch (e) { if (selectedRunRef.current === requestedRunId && taskFileGeneration.current === requestGeneration) setTaskFileError(e instanceof Error ? e.message : String(e)); }
    finally { if (taskFileWriteGeneration.current === writeToken) setTaskFileSaving(false); }
  }
  async function loadTaskReview(operationId: string) {
    const token = ++taskReviewGeneration.current;
    const requestedRunId = selectedRunRef.current;
    setReviewBusy(true); setTaskReviewError(""); setTaskReview(null);
    try {
      const result = await api<unknown>("/task-workspaces/" + encodeURIComponent(operationId) + "/review");
      if (token !== taskReviewGeneration.current || selectedRunRef.current !== requestedRunId) return;
      if (!isTaskWorkspaceReview(result, operationId)) throw new Error("Task workspace review returned invalid or mismatched change evidence.");
      setTaskReview(result);
    } catch (e) {
      if (token !== taskReviewGeneration.current || selectedRunRef.current !== requestedRunId) return;
      setTaskReviewError(e instanceof Error ? e.message : String(e));
    } finally {
      if (token === taskReviewGeneration.current) setReviewBusy(false);
    }
  }
  async function start(event: React.FormEvent) {
    event.preventDefault();
    if (!request.trim() || busy || !workspaceId) return;
    setBusy(true); setError("");
    try {
      const result = await api<unknown>("/agents", json({ request: request.trim(), workspace_id: workspaceId, isolate_workspace: isolateWorkspace, ...(conversationId ? { conversation_id: conversationId } : {}) }));
      if (!isTaskWorkspaceRecord(result) || typeof result.run_id !== "string" || !result.run_id.trim() ||
          (result.task_workspace_operation_id !== undefined &&
            (typeof result.task_workspace_operation_id !== "string" || !result.task_workspace_operation_id.trim()))) {
        throw new Error("Agent start returned invalid run or task workspace identity evidence.");
      }
      setRequest(""); resetTaskWorkspaceInspection(); setSelected(result.run_id); await refresh(); await refreshDetail(result.run_id);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }
  async function proposePlan() {
    planDetailGeneration.current += 1;
    if (!request.trim() || planning || busy || !workspaceId) return;
    setPlanning(true); setError(""); setPlan(null);
    try {
      const result = await api<unknown>("/agents/plans", json({request:request.trim(),workspace_id:workspaceId,...(conversationId?{conversation_id:conversationId}:{})}));
      if (!isTaskWorkspaceRecord(result) || typeof result.id !== "string" || !isAgentPlanDetail(result, result.id)) {
        throw new Error("Agent plan proposal returned invalid lifecycle or step evidence.");
      }
      setPlan(result); await refreshPlans();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setPlanning(false); }
  }
  async function approveAndExecutePlan() {
    if (!plan || !["proposed","approved"].includes(plan.status) || busy) return;
    if (!window.confirm("Approve this plan and start sequential execution? File writes and commands will still require separate approval.")) return;
    setBusy(true); setError("");
    try {
      if (plan.status === "proposed") await api("/agents/plans/" + encodeURIComponent(plan.id) + "/approve" + scopeSuffix(), json({}));
      const executeScope = scopeSuffix();
      const isolateQuery = isolateWorkspace ? (executeScope ? "&" : "?") + "isolate_workspace=true" : "";
      const result = await api<unknown>("/agents/plans/" + encodeURIComponent(plan.id) + "/execute" + executeScope + isolateQuery, json({}));
      if (!isTaskWorkspaceRecord(result) || result.plan_id !== plan.id ||
          typeof result.run_id !== "string" || !result.run_id.trim()) {
        throw new Error("Agent plan execution returned invalid plan or run identity evidence.");
      }
      resetTaskWorkspaceInspection();
      setSelected(result.run_id); await loadPlan(plan.id); await refresh(); await refreshPlans(); await refreshDetail(result.run_id);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); await loadPlan(plan.id); }
    finally { setBusy(false); }
  }
  async function cancelRun() {
    if (!detail || !window.confirm("Request cancellation? Evo will stop at the next safe boundary. A provider call or tool action already in progress may need to finish or time out first.")) return;
    try { await api("/agents/" + encodeURIComponent(detail.id) + "/cancel" + scopeSuffix(), json({})); await refresh(); await refreshDetail(detail.id); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }
  async function decide(approved: boolean) {
    if (!detail) return;
    try {
      await api("/agents/" + encodeURIComponent(detail.id) + "/approval" + scopeSuffix(), json({ approved }));
      await refreshDetail(detail.id);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }
  useEffect(() => {
    setWorkspaceId(scopeWorkspaceId || "");
  }, [scopeWorkspaceId]);
  useEffect(() => {
    runsGeneration.current += 1;
    plansGeneration.current += 1;
    taskOperationGeneration.current += 1;
    setTaskOperationBusy(false);
    runDetailGeneration.current += 1;
    planDetailGeneration.current += 1;
    setRuns([]);
    setPlans([]);
    setSelected(null);
    setDetail(null);
    resetTaskWorkspaceInspection();
    setTaskOperations([]);
    setTaskOperationDetail(null);
    setTaskOperationError("");
    setPlan(null);
    setError("");
    void refresh();
    void refreshPlans();
  }, [projectId, scopeWorkspaceId, refresh, refreshPlans]);
  useEffect(() => {
    if (!focusRunId) return;
    resetTaskWorkspaceInspection();
    setSelected(focusRunId);
    setDetail(null);
    setError("");
    // A conversation may be scoped to the parent workspace while its run
    // executes in an isolated child workspace. Resolve the run in project scope.
    void refreshDetail(focusRunId, true);
  }, [focusRunId, refreshDetail]);
  const executableWorkspaces = registryWorkspaces.filter(workspace => {
    if (projectId && workspace.project_id !== projectId) return false;
    if (scopeWorkspaceId && workspace.workspace_id !== scopeWorkspaceId) return false;
    if (workspace.status !== "active" || !workspace.checkout_id) return false;
    const project = projects.find(item => item.project_id === workspace.project_id);
    if (!project || project.status !== "active") return false;
    const configuration = configurations.find(item => item.configuration_id === workspace.configuration_id);
    if (!configuration || configuration.status !== "active") return false;
    const checkout = checkouts[workspace.checkout_id];
    if (!checkout || checkout.availability_status !== "available") return false;
    return true;
  });
  useEffect(() => {
    if (workspaceId && !executableWorkspaces.some(item => item.workspace_id === workspaceId)) setWorkspaceId("");
  }, [workspaceId, executableWorkspaces]);
  return <div className="workspace-page">
    <DemoDataBanner/>
    <div className="workspace-heading"><div><div className="eyebrow">APPROVAL-GATED EXECUTION</div><h1>Agents</h1><p>Run Evo's existing coding agent, inspect its tool history, and approve every file write or command.</p></div><span className="workspace-count">{runs.length} runs</span></div>
    {error && <div className="workspace-error" role="alert">{error}</div>}
    <section className="workspace-panel">
      <div className="panel-toolbar"><div><h2>Isolated task workspaces</h2><p>Provisioning and recovery records are retained for inspection. Evo never removes these worktrees automatically.</p></div><button className="quiet-button" onClick={()=>void refresh()}>Refresh</button></div>
      {taskOperationError&&<div className="workspace-error" role="alert">{taskOperationError}</div>}
      <div className="record-list">{taskOperations.map(item=><article className="record-card" key={item.operation_id}>
        <div className="record-top"><span className={"run-status "+item.status}>{item.status.replaceAll("_"," ")}</span><span>{item.task_id}</span><small>{new Date(item.updated_at).toLocaleString()}</small></div>
        <small>Source revision {item.source_revision.slice(0,12)} · {item.error_recorded?"Error recorded":"No error recorded"}</small>
        <div className="inline-actions"><button className="quiet-button" disabled={taskOperationBusy} onClick={()=>void inspectTaskOperation(item.operation_id)}>Inspect lifecycle</button></div>
        {taskOperationDetail?.operation_id===item.operation_id&&<div className="policy-note">
          <div>Destination: {taskOperationDetail.destination_path}</div>
          <div>Filesystem: {taskOperationDetail.filesystem.path_is_symlink?"symlink":taskOperationDetail.filesystem.path_is_directory?"directory":taskOperationDetail.filesystem.path_exists?"present, not a directory":"missing"}</div>
          {taskOperationDetail.recovery_guidance&&<p>{taskOperationDetail.recovery_guidance}</p>}
        </div>}
      </article>)}{taskOperations.length===0&&<div className="empty-state">No isolated task workspace operations recorded.</div>}</div>
    </section>
    <section className="workspace-panel">
      <h2>Start a coding task</h2>
      {conversationId
        ? <p className="policy-note">Direct coding runs and plan-first executions started here are attached to the active conversation.</p>
        : <p className="policy-note">Open Agents from an existing conversation to attach a direct coding run to that conversation.</p>}
      <form className="agent-launch" onSubmit={start}>
        <textarea value={request} onChange={e => setRequest(e.target.value)} rows={3} placeholder="Describe the task. Evo will inspect the workspace first, then request approval before writes or commands…"/>
        <div className="agent-launch-footer">
          <select value={workspaceId} onChange={e => {
            const nextId = e.target.value;
            setWorkspaceId(nextId);
            const selectedWorkspace = executableWorkspaces.find(item => item.workspace_id === nextId);
            if (selectedWorkspace) onScopeChange(selectedWorkspace.project_id, selectedWorkspace.workspace_id);
            else onScopeChange(projectId, null);
          }} disabled={executableWorkspaces.length === 0}>
            <option value="">Select an executable workspace…</option>
            {executableWorkspaces.map(item => (
              <option key={item.workspace_id} value={item.workspace_id}>
                {item.name} — {projects.find(project => project.project_id === item.project_id)?.name || item.project_id} — {checkouts[item.checkout_id || ""]?.canonical_path || item.checkout_id}
              </option>
            ))}
          </select>
          <button disabled={busy || !request.trim() || !workspaceId}>{busy ? "Starting…" : "Start agent"}</button>
        </div>
        <label className="policy-note" style={{display:"flex",alignItems:"center",gap:8,marginTop:10}}><input type="checkbox" checked={isolateWorkspace} onChange={event=>setIsolateWorkspace(event.target.checked)}/> Use a separate, revision-pinned task workspace for direct runs and plan execution (requires a clean source checkout)</label>
        {executableWorkspaces.length === 0 && <p className="policy-note">No executable registered workspaces are available. Register a project, checkout, configuration, and workspace first.</p>}
      </form>
      <div className="policy-note">Read-only inspection runs automatically. File writes and allowlisted commands require explicit approval. Execution is bounded. Cancellation is cooperative: an active model request or tool action may finish or time out before Evo reaches a safe stop point. Interrupted tasks are recorded, not automatically resumed.</div>
    </section>
    <section className="workspace-panel">
      <div className="panel-toolbar"><div><h2>Plan first</h2><p>Generate a structured proposal or author the steps yourself, inspect each step on the workflow canvas, then explicitly approve execution.</p></div><span className="run-status">HUMAN APPROVAL</span></div>
      <div className="inline-actions"><button className="quiet-button" type="button" disabled={planning||busy||!request.trim()} onClick={()=>void proposePlan()}>{planning?"Planning…":"Generate plan for this request"}</button><button className="quiet-button" type="button" disabled={busy} onClick={()=>setAuthoring(value=>!value)}>{authoring?"Close authoring":"Author workflow manually"}</button></div>
      {authoring&&<AuthorWorkflowForm workspaceId={workspaceId} conversationId={conversationId} request={request} onCreated={(created)=>{setAuthoring(false);planDetailGeneration.current+=1;setPlan(created);void refreshPlans();}}/>}
      <div className="policy-note">The model's plan is untrusted until reviewed. Approval authorizes the listed sequence only; each file write and command still requires its existing per-action approval. Steps run sequentially. Failed steps stop the plan; interrupted plans are not replayed.</div>
      {plans.length>0&&<div className="run-list">{plans.map(item=><button key={item.id} className={"run-row "+(plan?.id===item.id?"selected":"")} onClick={()=>void loadPlan(item.id)}><span className={"run-status "+item.status}>{item.status}</span><strong>{item.title}</strong><small>{new Date(item.created_at).toLocaleString()}</small></button>)}</div>}
      {plan&&<div className="run-summary"><div className="record-top"><strong>{plan.title}</strong><span className={"run-status "+plan.status}>{plan.status}</span></div><p>{plan.summary}</p>
        <PlanWorkflowView plan={plan}/>
        <h3>Plan event history</h3><div className="event-list">{plan.events.map(event=><article className="event-card" key={event.id}><div className="event-head"><strong>{event.type.replaceAll("_"," ")}</strong><small>{new Date(event.created_at).toLocaleString()}</small></div>{Object.keys(event.payload).length>0&&<pre>{JSON.stringify(event.payload,null,2)}</pre>}</article>)}</div>
        {plan.error&&<p className="failed-note">{plan.error}</p>}
        {["proposed","approved"].includes(plan.status)&&<button disabled={busy||planning} onClick={()=>void approveAndExecutePlan()}>{plan.status==="proposed"?"Approve plan and execute":"Execute approved plan"}</button>}
        {plan.run_id&&<button className="quiet-button" onClick={()=>{resetTaskWorkspaceInspection();setSelected(plan.run_id!);void refreshDetail(plan.run_id!);}}>Open execution run</button>}
      </div>}
    </section>
    <div className="agent-layout">
      <section className="workspace-panel run-list-panel"><div className="panel-toolbar"><div><h2>Run history</h2><p>Most recent first</p></div><button className="quiet-button" onClick={() => void refresh()}>Refresh</button></div>
        <div className="run-list">{runs.map(run => <button key={run.id} className={"run-row " + (selected === run.id ? "selected" : "")} onClick={() => { resetTaskWorkspaceInspection(); setSelected(run.id); void refreshDetail(run.id, Boolean(focusRunId)); }}><span className={"run-status " + run.status} aria-label={`Task status: ${taskStatusLabel(run.status)}`}>{taskStatusLabel(run.status)}</span><strong>{String(run.metadata.request || run.summary || "Coding run").slice(0, 90)} {run.metadata.demo_seed&&<span className="demo-tag">SAMPLE</span>}</strong><small>{new Date(run.started_at).toLocaleString()}</small></button>)}{runs.length === 0 && <div className="empty-state">No agent runs yet.</div>}</div>
      </section>
      <section className="workspace-panel run-detail-panel"><div className="panel-toolbar"><div><h2>Execution details</h2><p>{detail ? detail.id : "Select a run to inspect its activity"}</p></div>{detail && <div className="inline-actions">{projectId && typeof detail.metadata.conversation_id === "string" && detail.metadata.conversation_id.trim() && onOpenConversation && <button className="quiet-button" aria-label="Open originating conversation" onClick={() => onOpenConversation(projectId, detail.metadata.conversation_id)}>Open originating conversation</button>}<span className={"run-status " + (detail.background_task?.status || detail.status)} aria-label={`Task status: ${taskStatusLabel(detail.background_task?.status || detail.status)}`}>{taskStatusLabel(detail.background_task?.status || detail.status)}</span>{detail.background_task && ["queued","running","awaiting_approval","cancel_requested"].includes(detail.background_task.status) && <button className="quiet-button danger" onClick={()=>void cancelRun()}>Request cancellation</button>}</div>}</div>
        {detail ? <><div className="run-summary"><strong>{detail.metadata.request || detail.summary || "Coding task"}</strong><small>Workspace: {detail.metadata.workspace || "—"} · Model: {detail.metadata.model || "—"}</small>{detail.summary && <p>{detail.summary}</p>}</div>
          {detail.metadata.task_workspace_operation_id && <section className="workspace-panel"><div className="panel-toolbar"><div><h3>Task workspace review</h3><p>Read-only snapshot of changes in this task’s isolated worktree.</p></div><button className="quiet-button" disabled={reviewBusy} onClick={()=>void loadTaskReview(String(detail.metadata.task_workspace_operation_id))}>{reviewBusy?"Reviewing…":taskReview?.operation_id===String(detail.metadata.task_workspace_operation_id)?"Refresh review":"Review changes"}</button></div>{taskReviewError&&<p className="workspace-error" role="alert">{taskReviewError}</p>}{taskReview?.operation_id===String(detail.metadata.task_workspace_operation_id)&&<><div className="policy-note">Pinned source {taskReview.source_revision.slice(0,12)} · Current HEAD {taskReview.current_head.slice(0,12)} · {taskReview.changed_file_count} changed files · {taskReview.patch_bytes.toLocaleString()} / {taskReview.max_bytes.toLocaleString()} patch bytes</div><div className="inline-actions"><span className={"run-status "+(taskReview.stable?"completed":"interrupted")}>{taskReview.stable?"Stable snapshot":taskReview.truncated?"Incomplete snapshot":"Snapshot changed during review"}</span>{taskReview.truncated&&<span className="run-status interrupted">Truncated: {taskReview.truncation_reason||"output limit"}</span>}</div>{taskReview.changed_files_omitted>0&&<p className="policy-note">{taskReview.changed_files_omitted} changed file entries omitted by the {taskReview.max_files}-file metadata limit.</p>}{taskReview.excluded_files.length>0&&<p className="policy-note">Excluded files: {taskReview.excluded_files.join(", ")}{taskReview.excluded_files_omitted>0?` · ${taskReview.excluded_files_omitted} more omitted`:""}</p>}{taskReview.unreadable_files.length>0&&<p className="policy-note">Unreadable files: {taskReview.unreadable_files.map(file=>`${file.path} (${file.reason})`).join(", ")}{taskReview.unreadable_files_omitted>0?` · ${taskReview.unreadable_files_omitted} more omitted`:""}</p>}<section className="workspace-panel"><div className="panel-toolbar"><div><h3>Approved file-change history</h3><p>Journal entries from Evo's approval-gated task-workspace write paths, including agent writes; other filesystem edits appear only in the workspace diff.</p></div><span className="workspace-count">{taskReview.file_change_summary.total} recorded</span></div><p className="policy-note">{taskReview.file_change_summary.applied} applied · {taskReview.file_change_summary.pending} pending · {taskReview.file_change_summary.failed} failed · {taskReview.file_change_summary.indeterminate} indeterminate{taskReview.file_change_summary.truncated?" · history truncated":""}</p><div className="event-list">{taskReview.file_change_history.map(change=><div className="event-card" key={change.change_id}><strong>{change.status} · {change.path}</strong><p>{change.before_sha256?"before "+change.before_sha256.slice(0,12):"new file"} → after {change.after_sha256.slice(0,12)} · {change.size_bytes.toLocaleString()} bytes</p>{change.error_code&&<small>{change.error_code}</small>}</div>)}{taskReview.file_change_history.length===0&&<div className="empty-state">No changes through Evo's approved task-workspace write paths are recorded.</div>}</div></section><div className="event-list">{taskReview.changed_files.map(file=><div className="event-card" key={file.path}><strong>{file.status} · {file.path}</strong></div>)}{taskReview.changed_files.length===0&&<div className="empty-state">No reviewable changed files were found.</div>}</div><section className="workspace-panel"><div className="panel-toolbar"><div><h3>Execution and verification evidence</h3><p>Runs are included only when their task workspace, project, and pinned source revision match this review.</p></div></div>{(taskReview.execution_evidence||[]).length===0?<div className="empty-state">No matching agent execution evidence is recorded for this task workspace.</div>:(taskReview.execution_evidence||[]).map(run=><div className="event-card" key={run.run_id}><strong>Run {run.run_id.slice(0,12)} · {run.status}</strong><p>Verification: {run.verification_state}{run.plan_id?` · Plan ${run.plan_id.slice(0,12)} (${run.plan_status||"unknown"})`:""}</p>{(run.managed_executions.length>0||run.managed_executions_omitted>0)&&<details><summary>Managed command executions ({run.managed_executions.length}{run.managed_executions_omitted>0?" · "+run.managed_executions_omitted+" older omitted":""})</summary>{run.managed_executions.map(execution=><div className="policy-note" key={execution.id}><strong>{execution.status} · exit {execution.returncode===null?"—":execution.returncode}</strong><p><code>{JSON.stringify(execution.argv)}</code> · {execution.elapsed_seconds??"—"}s · timeout {execution.timeout_seconds}s</p><small>Working directory: {execution.working_directory} · source {execution.source_revision.slice(0,12)} · approval: {execution.approval_source||"not recorded"}</small>{execution.artifacts&&execution.artifacts.length>0&&<div className="policy-note">Artifacts: {execution.artifacts.map(artifact=>`${artifact.path} (${artifact.status}${artifact.sha256?` · ${artifact.sha256.slice(0,12)}`:""})`).join(", ")}</div>}<details><summary>Bounded command output</summary><pre>{[execution.stdout+(execution.stdout_truncated?"\n[earlier stdout omitted]":""),execution.stderr+(execution.stderr_truncated?"\n[earlier stderr omitted]":""),execution.error].filter(Boolean).join("\n\n")||"No output recorded."}</pre></details></div>)}</details>}{run.verification_summary&&<p>{run.verification_summary.passed} passed · {run.verification_summary.failed} failed · {run.verification_summary.not_run} not run · {run.verification_summary.not_configured} not configured · {run.verification_summary.not_required} not required</p>}{run.verification_evidence_summary&&<><p>Command coverage: {run.verification_evidence_summary.command_coverage_state} · {run.verification_evidence_summary.recorded_checks} / {run.verification_evidence_summary.configured_commands} recorded · {run.verification_evidence_summary.unrecorded_commands} missing · {run.verification_evidence_summary.unmatched_checks} unmatched · {run.verification_evidence_summary.passed_checks} passed · {run.verification_evidence_summary.invalid_checks} invalid · {run.verification_evidence_summary.failed_checks} failed · {run.verification_evidence_summary.denied_checks} denied · {run.verification_evidence_summary.error_checks} errors · {run.verification_evidence_summary.timed_out_checks} timed out</p><p>Workspace snapshots: {run.verification_evidence_summary.workspace_snapshot_state} · {run.verification_evidence_summary.stable_snapshots} stable · {run.verification_evidence_summary.changed_or_incomplete_snapshots} changed/incomplete · {run.verification_evidence_summary.unavailable_snapshots} unavailable</p></>}{run.steps.map(step=><div key={step.step_id}><strong>{step.position+1}. {step.title} · {step.verification_status}</strong>{step.verification_checks.map(check=><div className="policy-note" key={check.id}><code>{JSON.stringify(check.command)}</code> · {check.status} · exit {check.exit_code===null?"—":check.exit_code}{check.execution_id?` · execution ${check.execution_id.slice(0,12)}`:""}{check.workspace_snapshot_stable===true?" · workspace unchanged":check.workspace_snapshot_stable===false?" · workspace changed or snapshot incomplete":" · workspace fingerprint unavailable"}{check.workspace_fingerprint_before&&<small> · before {check.workspace_fingerprint_before.slice(0,12)}</small>}{check.workspace_fingerprint_after&&<small> · after {check.workspace_fingerprint_after.slice(0,12)}</small>}{check.managed_execution&&<details><summary>Managed execution record</summary><pre>{JSON.stringify(check.managed_execution,null,2)}</pre></details>}{check.execution_id&&!check.managed_execution&&<small> · execution record missing or provenance mismatch</small>}<details><summary>Command output</summary><pre>{[check.stdout+(check.stdout_truncated?"\n[earlier stdout omitted]":""),check.stderr+(check.stderr_truncated?"\n[earlier stderr omitted]":"")].filter(Boolean).join("\n\n")||"No output recorded."}</pre></details></div>)}</div>)}</div>)}</section><details><summary>View patch ({taskReview.patch_bytes.toLocaleString()} bytes)</summary><pre>{taskReview.patch||"No patch content."}</pre></details></>}
          {detail.metadata.task_workspace_operation_id&&<section className="workspace-panel">
            <div className="panel-toolbar"><div><h3>Browse task files</h3><p>Read-only text inspection. Each response includes the pinned source revision.</p></div><button className="quiet-button" disabled={taskFileBusy||taskFileSaving} onClick={()=>{if(!confirmTaskFileNavigation())return;void loadTaskFiles(String(detail.metadata.task_workspace_operation_id));void loadTaskChanges(String(detail.metadata.task_workspace_operation_id));}}>{taskFileBusy?"Loading…":"Open file browser"}</button></div>
            {taskFileError&&<p className="workspace-error" role="alert">{taskFileError}</p>}
            {taskFiles?.operation_id===String(detail.metadata.task_workspace_operation_id)&&<>
              <div className="inline-actions"><span className="policy-note">/{taskFilePath}</span>{taskFilePath&&<button className="quiet-button" disabled={taskFileBusy||taskFileSaving} onClick={()=>navigateTaskFileDirectory(String(detail.metadata.task_workspace_operation_id),taskFilePath.split("/").slice(0,-1).join("/"))}>Parent directory</button>}<small>{taskFiles.total_exact?taskFiles.total+" entries":"At least "+taskFiles.total+" entries"}{taskFiles.truncated?" · list truncated":""}{taskFiles.scan_truncated?" · scan budget "+taskFiles.scan_limit+" reached":""}{taskFiles.omitted_unreadable>0?" · "+taskFiles.omitted_unreadable+" unreadable entries omitted":""}</small></div>
              <div className="inline-actions"><input aria-label="New relative file path" disabled={taskFileSaving||taskFileBusy} placeholder="New file path (for example src/module.py)" value={newTaskFilePath} onChange={event=>setNewTaskFilePath(event.target.value)} /><button className="quiet-button" disabled={taskFileSaving||taskFileBusy||!newTaskFilePath.trim()} onClick={()=>void createTaskFile(String(detail.metadata.task_workspace_operation_id))}>Create file</button></div>
              <div className="event-list">{taskFiles.items.map(item=><div className="event-card" key={item.path}><div className="event-head"><strong>{item.kind==="directory"?"Folder":item.kind==="file"?"File":item.kind==="symlink"?"Symlink":"Other"} · {item.name}</strong><small>{item.size_bytes===null?"":item.size_bytes.toLocaleString()+" bytes"}</small></div>{(item.kind==="directory"||item.kind==="file")&&<button className="quiet-button" disabled={taskFileBusy||taskFileSaving} onClick={()=>item.kind==="directory"?navigateTaskFileDirectory(String(detail.metadata.task_workspace_operation_id),item.path):inspectTaskFile(String(detail.metadata.task_workspace_operation_id),item.path)}>{item.kind==="directory"?"Open folder":"Read text file"}</button>}</div>)}{taskFiles.items.length===0&&<div className="empty-state">This directory is empty.</div>}</div>
            </>}
              <section className="workspace-panel">
                <div className="panel-toolbar"><div><h4>File change history</h4><p>Recorded write attempts and their reconciled outcomes in this isolated task workspace.</p></div><button className="quiet-button" disabled={taskFileSaving} onClick={()=>void loadTaskChanges(String(detail.metadata.task_workspace_operation_id))}>Refresh history</button></div>
                {taskFileChanges?.operation_id===String(detail.metadata.task_workspace_operation_id)&&<>
                  <small>{taskFileChanges.total} recorded changes{taskFileChanges.truncated?" · showing latest "+taskFileChanges.limit:""}</small>
                  <div className="event-list">{taskFileChanges.items.map(change=><article className="event-card" key={change.change_id}>
                    <div className="event-head"><strong>{change.path}</strong><small>{new Date(change.created_at).toLocaleString()}</small></div>
                    <div className="inline-actions"><small>{change.before_sha256?"Updated existing file":"Created new file"} · {change.size_bytes.toLocaleString()} bytes</small><span className={"run-status "+(change.status==="applied"?"completed":change.status==="failed"?"failed":"interrupted")}>{change.status}</span></div>
                    <small>After SHA-256 {change.after_sha256}</small>
                    {change.error_code&&<small>Recovery note: {change.error_code.replaceAll("_"," ")}</small>}
                  </article>)}{taskFileChanges.items.length===0&&<div className="empty-state">No file changes recorded yet.</div>}</div>
                </>}
              </section>
            {taskFileContent?.operation_id===String(detail.metadata.task_workspace_operation_id)&&<div className="event-card"><div className="event-head"><strong>{taskFileContent.path}</strong><small>{taskFileContent.size_bytes.toLocaleString()} bytes · SHA-256 {taskFileContent.sha256.slice(0,12)}</small></div>{taskFileContent.truncated&&<p className="failed-note" role="alert">This file is larger than the {taskFileContent.max_bytes.toLocaleString()}-byte preview limit. The displayed text is incomplete and cannot be safely saved. Editing is disabled to prevent accidental truncation.</p>}<textarea aria-label={"Edit "+taskFileContent.path} value={taskFileDraft} onChange={event=>setTaskFileDraft(event.target.value)} rows={16} spellCheck={false} readOnly={taskFileContent.truncated} disabled={taskFileSaving}/><div className="inline-actions"><span className="policy-note">{taskFileContent.truncated?"Read-only partial preview":taskFileDraft===taskFileContent.content?"No unsaved edits":"Unsaved edits · compare-and-swap protected"}</span><button className="quiet-button" disabled={taskFileContent.truncated||taskFileSaving||taskFileDraft===taskFileContent.content} onClick={()=>void saveTaskFile(String(detail.metadata.task_workspace_operation_id))}>{taskFileSaving?"Applying…":"Apply edited file"}</button></div></div>}
          </section>}
          </section>}
          {detail.pending_approval && <div className="approval-card"><div className="approval-title">Approval required · {detail.pending_approval.tool_name}</div><pre>{JSON.stringify(detail.pending_approval.arguments, null, 2)}</pre><div className="inline-actions"><button className="quiet-button danger" onClick={() => void decide(false)}>Deny</button><button onClick={() => void decide(true)}>Approve action</button></div></div>}
          <section className="workspace-panel"><h3>Task lifecycle</h3><div className="event-list">{(detail.background_events || []).map(event => <article className="event-card" key={"task-" + event.id}><div className="event-head"><strong>{event.type.replaceAll("_", " ")}</strong><small>{new Date(event.created_at).toLocaleString()}</small></div><p>{lifecycleEventSummary(event.payload)}</p>{Object.keys(event.payload || {}).length > 0 && <details><summary>Event details</summary><pre>{JSON.stringify(event.payload, null, 2)}</pre></details>}</article>)}{!(detail.background_events || []).length && <div className="empty-state">No lifecycle events recorded.</div>}</div></section>
          <div className="event-list">{detail.events.map(event => <article className="event-card" key={event.id}><div className="event-head"><strong>{event.tool_name}</strong><span className={"run-status " + event.status}>{event.status}</span></div><pre>{JSON.stringify(event.input, null, 2)}</pre><p>{event.output}</p><small>{new Date(event.created_at).toLocaleString()}</small></article>)}{detail.events.length === 0 && <div className="empty-state">No tool activity recorded yet.</div>}</div>
        </> : <div className="empty-state detail-empty">Choose an agent run to see its plan, approvals, and recorded tool events.</div>}
      </section>
    </div>
  </div>;
}


type HardwareSample = {
  sampled_at: string; collection_duration_seconds: number | null; gpu_name: string | null; gpu_available: boolean;
  gpu_utilization_percent: number | null; gpu_memory_used_mib: number | null;
  gpu_memory_total_mib: number | null; gpu_memory_used_percent: number | null;
  gpu_temperature_c: number | null; gpu_power_w: number | null;
  gpu_graphics_clock_mhz: number | null; gpu_sm_clock_mhz: number | null; gpu_memory_clock_mhz: number | null;
  gpu_power_limit_w: number | null; gpu_memory_controller_utilization_percent: number | null; gpu_fan_speed_percent: number | null; gpu_clock_event_reasons: string | null;
  gpu_processes: Array<{pid:number;process_name:string;memory_used_mib:number}>; gpu_processes_available: boolean;
  cpu_utilization_percent: number | null; cpu_logical_cores: number | null; cpu_frequency_avg_mhz: number | null; cpu_frequency_max_mhz: number | null;
  load_average_1m: number | null; load_average_5m: number | null; load_average_15m: number | null;
  ram_used_mib: number | null; ram_used_percent: number | null;
  ram_total_bytes: number | null; ram_available_bytes: number | null;
  swap_total_bytes: number | null; swap_available_bytes: number | null;
  swap_used_mib: number | null; swap_used_percent: number | null; swap_in_mib_per_second: number | null; swap_out_mib_per_second: number | null;
  memory_psi_some_10: number | null; memory_psi_some_60: number | null; memory_psi_some_300: number | null;
  memory_psi_full_10: number | null; memory_psi_full_60: number | null; memory_psi_full_300: number | null;
};
type HardwareResponse = {telemetry_error?:string|null;sample:HardwareSample;runtime:{provider:string;model:string;endpoint:string};budget:{vram_free_mib:number|null;ram_free_mib:number|null;background_work:string;reason:string};policy:{mode:string;actions_enabled:boolean;description:string};warnings:Array<{level:string;code:string;message:string}>};
type HardwareHistory = {id:number;experiment_id:number;is_demo?:boolean;sampled_at:string;gpu_utilization_percent:number|null;gpu_memory_used_mib:number|null;gpu_temperature_c:number|null;ram_used_mib:number|null;cpu_utilization_percent:number|null;cpu_frequency_avg_mhz:number|null;cpu_frequency_max_mhz:number|null;ram_used_percent:number|null;gpu_memory_used_percent:number|null;memory_psi_some_10:number|null;memory_psi_full_10:number|null;swap_used_mib:number|null;swap_used_percent:number|null;swap_in_mib_per_second:number|null;swap_out_mib_per_second:number|null;gpu_graphics_clock_mhz:number|null;gpu_sm_clock_mhz:number|null;gpu_memory_clock_mhz:number|null;gpu_power_limit_w:number|null;gpu_memory_controller_utilization_percent:number|null;gpu_fan_speed_percent:number|null};
type ExperimentRun = {id:number;is_demo?:boolean;started_at:string;finished_at:string|null;task_id:string;category:string;repetition:number;model:string;run_label:string|null;status:string;error:string|null;elapsed_seconds:number|null;time_to_first_token_seconds:number|null;prompt_tokens:number|null;completion_tokens:number|null;tokens_per_second:number|null;evaluation_status:string|null;evaluation_passed:number|null;evaluation_total:number|null};
type ExperimentAggregate = {configuration:string;is_demo?:boolean;model:string;category:string;runs:number;completed:number;failed:number;avg_tokens_per_second:number|null;avg_ttft_seconds:number|null;peak_vram_mib:number|null;peak_ram_mib:number|null};

function Metric({label,value,detail,percent,source}:{label:string;value:string;detail?:string;percent?:number|null;source?:string}) {
  const width = percent == null || !Number.isFinite(percent) ? 0 : Math.max(0,Math.min(100,percent));
  return <article className="metric-card"><span>{label}</span><strong>{value}</strong>{percent != null && <div className="metric-track"><i style={{width:width+"%"}}/></div>}{detail && <small>{detail}</small>}{source && <small className="metric-source">{source}</small>}</article>;
}
function fmt(value:number|null|undefined,digits=1) { return value == null || !Number.isFinite(value) ? "—" : value.toFixed(digits); }
function mib(value:number|null|undefined) { return value == null ? "—" : value >= 1024 ? (value/1024).toFixed(1)+" GiB" : Math.round(value)+" MiB"; }
// F3: freshness is the age of the sample actually on screen. The view keeps the
// last successful probe, so a failed refresh ages the displayed sample rather
// than pretending to be live; the label states exactly that.
function sampleAgeSeconds(sampledAt:string|null|undefined,now:number):number|null {
  if (!sampledAt) return null;
  const t = Date.parse(sampledAt);
  if (!Number.isFinite(t)) return null;
  return Math.max(0, Math.round((now - t) / 1000));
}
function freshness(ageSeconds:number|null):{text:string;state:"live"|"recent"|"stale"|"unknown"} {
  if (ageSeconds == null) return {text:"NO SAMPLE YET",state:"unknown"};
  if (ageSeconds <= 10) return {text:"LIVE · "+ageSeconds+"s ago",state:"live"};
  if (ageSeconds <= 45) return {text:"RECENT · "+ageSeconds+"s ago",state:"recent"};
  return {text:"STALE · last probe "+ageSeconds+"s ago",state:"stale"};
}
function HistoryLine({samples,field,label}:{samples:HardwareHistory[];field:"gpu_utilization_percent"|"gpu_memory_used_mib"|"gpu_temperature_c"|"ram_used_mib"|"cpu_utilization_percent"|"cpu_frequency_avg_mhz"|"cpu_frequency_max_mhz"|"memory_psi_some_10"|"memory_psi_full_10"|"swap_used_mib"|"swap_used_percent"|"swap_in_mib_per_second"|"swap_out_mib_per_second"|"gpu_graphics_clock_mhz"|"gpu_sm_clock_mhz"|"gpu_memory_clock_mhz"|"gpu_power_limit_w"|"gpu_memory_controller_utilization_percent"|"gpu_fan_speed_percent";label:string}) {
  const values=samples.map(item=>item[field]).filter((value):value is number=>value!=null&&Number.isFinite(value));
  const max=Math.max(1,...values);
  const points=values.map((value,index)=>`${values.length<2?0:index/(values.length-1)*600},${92-value/max*82}`).join(" ");
  return <div className="history-chart"><div className="history-chart-head"><strong>{label}</strong><small>{values.length} recorded samples{samples.some(item=>item.is_demo)?" · includes samples":""}</small></div>{values.length>1?<svg viewBox="0 0 600 100" preserveAspectRatio="none" role="img" aria-label={label+" history"}><line x1="0" y1="92" x2="600" y2="92"/><polyline points={points}/></svg>:<div className="chart-empty">Run an Evo Lab experiment to record resource history.</div>}</div>;
}


type ScheduledJob = {id:string;name:string;description:string;kind:string;status:string;priority:number;gpu_heavy:boolean|null;estimated_vram_mib:number|null;estimated_ram_mib:number|null;estimated_cpu_cores:number|null;runtime_profile_id:string|null;created_at:string;lease_expires_at:string|null;last_decision: {decision?:string;reasons?:string[]};outcome_note:string};
type ExecutionReconciliationItem = {
  execution_id:string;job_id:string|null;execution_status:string;recovery_kind:string;
  created_at:string;recovery_recorded_at:string|null;recorded_pid:number|null;process_group_id:number|null;
  ownership_observation:string;observation_recorded_at:string;operator_guidance:string;
  observed_members:Array<{pid:number;state:string}>;observation_complete:boolean;
  scheduler_job_status:string|null;scheduler_capacity_state:string;scheduler_capacity_held:boolean;
  scheduler_reserved_resources:Record<string,number>;resolution_allowed:boolean;
};
type ExecutionReconciliationResponse = {
  items:ExecutionReconciliationItem[];total:number;limit:number;read_only:boolean;automatic_resolution:boolean;
};
type SchedulerResponse = {jobs:ScheduledJob[];counts:Record<string,number>;lease_seconds:number;process_control:boolean};
type SchedulerDecision = {id:number;job_id:string;decided_at:string;decision:string;reasons:string[];resource_estimates:Record<string,number|string|boolean|null>;capacity_snapshot:Record<string,number|string>;profile_evidence:Record<string,any>};
type SchedulerProfile = {id:string;name:string;model:string;resident_vram_mib:number|null;estimated_ram_mib:number|null;estimated_cpu_cores:number|null;context_size:number|null;layers:number|null;kv_heads:number|null;head_dim:number|null;key_bytes:number;value_bytes:number};
type WorkloadExecution = {id:string;job_id:string;argv:string[];workspace:string;status:string;timeout_seconds:number;pid:number|null;started_at:string|null;finished_at:string|null;returncode:number|null;elapsed_seconds:number|null;stdout:string;stderr:string;error:string;resource_measurements?:{scope:string;sample_count:number;sample_errors:number;sample_attempts?:number;sample_success_rate_percent?:number|null;sampling_quality?:string;metric_sample_counts?:Record<string,number>;attribution:string;peaks:Record<string,number|null>;gpu_process_attribution?:{scope:string;method:string;sample_count:number;peak_memory_used_mib:number|null;peak_process_count:number|null;status_counts:Record<string,number>;limitations:string[]};process_memory_attribution?:{scope:string;method:string;sample_count:number;peak_memory_used_mib:number|null;peak_process_count:number|null;status_counts:Record<string,number>;limitations:string[]};process_cpu_attribution?:{scope:string;method:string;sample_count:number;peak_cpu_percent_of_host_capacity:number|null;peak_core_equivalents:number|null;status_counts:Record<string,number>;limitations:string[]};limitations:string[]}};
function ExecutionReconciliationPanel() {
  const [data,setData]=useState<ExecutionReconciliationResponse|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const refreshing=useRef(false);
  const refresh=useCallback(async()=>{
    if(refreshing.current)return;
    refreshing.current=true;setBusy(true);setError("");
    try {
      const result=await api<ExecutionReconciliationResponse>("/hardware/executions/reconciliation?limit=50");
      if(!result||result.read_only!==true||result.automatic_resolution!==false||
        !Array.isArray(result.items)||!Number.isInteger(result.total)||result.total<0||
        !Number.isInteger(result.limit)||result.limit<1||result.limit>200||
        result.items.some(item=>!item||typeof item.execution_id!=="string"||
          typeof item.ownership_observation!=="string"||typeof item.operator_guidance!=="string"||
          typeof item.observation_recorded_at!=="string"||!Number.isFinite(Date.parse(item.observation_recorded_at))||
          !Array.isArray(item.observed_members)||typeof item.scheduler_capacity_held!=="boolean"||
          item.resolution_allowed!==false)) {
        throw new Error("Execution reconciliation returned an invalid evidence payload.");
      }
      setData(result);
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {refreshing.current=false;setBusy(false);}
  },[]);
  useEffect(()=>{void refresh();},[refresh]);
  function capacityLabel(item:ExecutionReconciliationItem) {
    switch(item.scheduler_capacity_state) {
      case "held_running": return "Capacity held · running";
      case "held_reserved": return "Capacity held · reserved";
      case "reservation_expired_pending_reap": return "Reservation expired · pending scheduler refresh";
      case "job_missing": return "Scheduler job record missing";
      default: return "No scheduler capacity hold";
    }
  }
  function resourceSummary(resources:Record<string,number>) {
    const parts:string[]=[];
    if(Number.isFinite(resources.estimated_vram_mib))parts.push("VRAM "+mib(resources.estimated_vram_mib));
    if(Number.isFinite(resources.estimated_ram_mib))parts.push("RAM "+mib(resources.estimated_ram_mib));
    if(Number.isFinite(resources.estimated_cpu_cores))parts.push("CPU "+fmt(resources.estimated_cpu_cores,1)+" cores");
    return parts.length?parts.join(" · "):"No valid resource estimates recorded";
  }
  return <section className="workspace-panel">
    <div className="panel-toolbar">
      <div><h2>Interrupted execution reconciliation</h2><p>Read-only evidence for executions whose process ownership or launch outcome needs review.</p></div>
      <div className="inline-actions"><span className="run-status">READ ONLY</span><button className="quiet-button" disabled={busy} onClick={()=>void refresh()}>{busy?"Inspecting…":"Refresh evidence"}</button></div>
    </div>
    <p className="policy-copy">This inspection reads process identity and scheduler records only. It never signals or adopts processes, changes execution state, or releases capacity. An idle observation is not permission to stop a process.</p>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {!data&&!error&&<div className="empty-state">Loading reconciliation evidence…</div>}
    {data&&<><div className="record-top"><span>{data.total} unresolved records</span><span>{data.items.length} shown · limit {data.limit}</span><span>{data.read_only&&!data.automatic_resolution?"No automatic resolution":"Unexpected action capability state"}</span></div>
      {data.items.length? <div className="reconciliation-list">{data.items.map(item=><article className="reconciliation-card" key={item.execution_id}>
        <div className="record-top"><strong>{item.execution_id}</strong><span className="run-status">{item.recovery_kind.replaceAll("_"," ")}</span></div>
        <div className="reconciliation-meta"><span>Execution: {item.execution_status}</span><span>Ownership: {item.ownership_observation.replaceAll("_"," ")}</span><span>{capacityLabel(item)}</span></div>
        <p>{item.operator_guidance}</p>
        <small>Observed {new Date(item.observation_recorded_at).toLocaleString()} · process-group scan {item.observation_complete?"complete":"incomplete"} · {item.observed_members.length} non-zombie members observed</small>
        <small>{resourceSummary(item.scheduler_reserved_resources)}</small>
        <small>Resolution actions are unavailable.</small>
      </article>)}</div>:<div className="empty-state">{data.total===0?"No interrupted or launch-uncertain executions require reconciliation.":"No records are present in this page."}</div>}
    </>}
  </section>;
}

function WorkloadSchedulerPanel() {
  const [data,setData]=useState<SchedulerResponse|null>(null);
  const [name,setName]=useState("");
  const [kind,setKind]=useState("benchmark");
  const [priority,setPriority]=useState("10");
  const [gpuHeavy,setGpuHeavy]=useState("auto");
  const [vram,setVram]=useState("");
  const [ram,setRam]=useState("");
  const [cpuCores,setCpuCores]=useState("");
  const [runtimeProfileId,setRuntimeProfileId]=useState("");
  const [profiles,setProfiles]=useState<SchedulerProfile[]>([]);
  const [commandArgs,setCommandArgs]=useState("");
  const [timeout,setTimeout]=useState("300");
  const [executions,setExecutions]=useState<WorkloadExecution[]>([]);
  const [decisions,setDecisions]=useState<SchedulerDecision[]>([]);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const refresh=useCallback(async()=>{try{const [queue,history,savedProfiles,decisionHistory]=await Promise.all([api<SchedulerResponse>("/hardware/scheduler"),api<WorkloadExecution[]>("/hardware/executions?limit=30"),api<SchedulerProfile[]>("/hardware/profiles"),api<{decisions:SchedulerDecision[]}>("/hardware/scheduler/decisions?limit=40")]);setData(queue);setExecutions(history);setProfiles(savedProfiles);setDecisions(decisionHistory.decisions);setError("");}catch(e){setError(e instanceof Error?e.message:String(e));}},[]);
  useEffect(()=>{void refresh();const id=window.setInterval(()=>void refresh(),5000);return()=>window.clearInterval(id);},[refresh]);
  async function create(event:FormEvent) {
    event.preventDefault();if(!name.trim()||busy)return;setBusy(true);setError("");
    try {
      await api("/hardware/scheduler/jobs",json({name:name.trim(),kind,priority:Number(priority),
        gpu_heavy:gpuHeavy==="auto"?null:gpuHeavy==="true",
        estimated_vram_mib:vram.trim()?Number(vram):null,
        estimated_ram_mib:ram.trim()?Number(ram):null,
        estimated_cpu_cores:cpuCores.trim()?Number(cpuCores):null,
        runtime_profile_id:runtimeProfileId||null}));
      setName("");await refresh();
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function action(path:string,body?:unknown) {
    if(busy)return;setBusy(true);setError("");
    try{await api(path,body===undefined?{method:"POST"}:json(body));await refresh();}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function execute(job:ScheduledJob) {
    if(busy)return;
    const argv=commandArgs.split("\n").map(part=>part.trim()).filter(Boolean);
    if(!argv.length){setError("Enter an allowlisted command, one argument per line.");return;}
    if(!window.confirm("Execute this command inside Evo's configured workspace?\n\n"+JSON.stringify(argv)+"\n\nOnly configured command prefixes are accepted."))return;
    setBusy(true);setError("");
    try{await api("/hardware/scheduler/jobs/"+job.id+"/execute",json({argv,timeout_seconds:Number(timeout)}));await refresh();}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  const jobs=data?.jobs||[];
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Workload scheduler</h2><p>Persistent queue, resource reservations and explicit workload lifecycle.</p></div><span className="run-status">SUPERVISED EXECUTION</span></div>
    <p className="policy-copy">Dispatch reserves capacity using live telemetry. A reserved job can be started externally, or you can explicitly launch an allowlisted command that Evo supervises. Unstarted reservations expire after five minutes.</p>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    <form className="scheduler-form" onSubmit={create}>
      <label>Workload name<input value={name} onChange={e=>setName(e.target.value)} maxLength={120} required placeholder="e.g. Memory retrieval benchmark"/></label>
      <label>Type<select value={kind} onChange={e=>setKind(e.target.value)}><option value="benchmark">Benchmark</option><option value="research">Research</option><option value="agent">Agent</option><option value="maintenance">Maintenance</option><option value="cpu">CPU-only</option><option value="background">General background</option></select></label>
      <label>Priority (1–100)<input type="number" min="1" max="100" value={priority} onChange={e=>setPriority(e.target.value)}/></label>
      <label>GPU use<select value={gpuHeavy} onChange={e=>setGpuHeavy(e.target.value)}><option value="auto">Assume GPU-heavy</option><option value="true">GPU-heavy</option><option value="false">CPU-only (declared)</option></select></label>
      <label>Estimated VRAM (MiB)<input type="number" min="0" max="1000000" value={vram} onChange={e=>setVram(e.target.value)} placeholder="Required for GPU jobs"/></label>
      <label>Estimated RAM (MiB)<input type="number" min="0" max="1000000" value={ram} onChange={e=>setRam(e.target.value)} placeholder="Required for background jobs"/></label>
      <label>Estimated CPU (cores)<input type="number" min="0" max="256" step="0.1" value={cpuCores} onChange={e=>setCpuCores(e.target.value)} placeholder="Optional; enables CPU-aware admission"/></label>
      <small>Declared CPU demand is checked against live logical-core capacity, existing reservations, and a protected one-core desktop reserve. Unknown CPU telemetry leaves CPU-budgeted work queued.</small>
      <label>Runtime profile<select value={runtimeProfileId} disabled={busy} onChange={e=>setRuntimeProfileId(e.target.value)}><option value="">No saved profile</option>{profiles.map(profile=><option key={profile.id} value={profile.id}>{profile.name} · {profile.model||"model unspecified"}</option>)}</select></label>
      <small>When selected, the profile supplies missing estimates: explicit resident VRAM plus architecture-derived KV cache, and explicit host RAM. Job-level estimates take precedence. Incomplete profile data remains unknown.</small>
      <label className="scheduler-command">Execution command (one argv item per line)<textarea value={commandArgs} onChange={e=>setCommandArgs(e.target.value)} rows={3} placeholder={"python\n-m\nunittest\ndiscover\n-s\ntests"}/></label>
      <label>Execution timeout (seconds)<input type="number" min="1" max="900" value={timeout} onChange={e=>setTimeout(e.target.value)}/></label>
      <div className="inline-actions"><button className="quiet-button" type="submit" disabled={busy||!name.trim()}>{busy?"Working…":"Add to queue"}</button><button className="quiet-button" type="button" disabled={busy} onClick={()=>void action("/hardware/scheduler/dispatch?limit=5")}>Evaluate queue and reserve</button><button className="quiet-button" type="button" disabled={busy} onClick={()=>void refresh()}>Refresh</button></div>
    </form>
    <p className="policy-copy">Execution uses argv exactly as entered—never a shell string. It is accepted only when it matches a command prefix in workspace.allowed_commands. Launching requires a separate confirmation. Evo runs only its own child process group, captures bounded output, and enforces the timeout. This is not a sandbox: commands run with Evo's user permissions, so execute only commands you trust. It does not attach to your model server.</p>
    <div className="scheduler-counts">{["queued","reserved","running","completed","failed","cancelled"].map(key=><span key={key}><b>{data?.counts[key]||0}</b><small>{key}</small></span>)}</div>
    <details className="scheduler-decision-history">
      <summary>Admission decision history · {decisions.length} recent records</summary>
      <p className="policy-copy">Append-only record of why jobs were reserved, deferred, marked unknown, or expired. Capacity values are snapshots from dispatch time, not guarantees about current availability.</p>
      <div className="execution-list">{decisions.map(item=><article className="execution-card" key={item.id}>
        <div className="record-top"><span className={"run-status "+item.decision}>{item.decision}</span><span>{jobs.find(job=>job.id===item.job_id)?.name||("Job "+item.job_id.slice(0,8))}</span><span>{new Date(item.decided_at).toLocaleString()}</span></div>
        <small>Demand snapshot: VRAM {item.resource_estimates.estimated_vram_mib==null?"unknown":mib(Number(item.resource_estimates.estimated_vram_mib))} · RAM {item.resource_estimates.estimated_ram_mib==null?"unknown":mib(Number(item.resource_estimates.estimated_ram_mib))} · CPU {item.resource_estimates.estimated_cpu_cores==null?"not budgeted":Number(item.resource_estimates.estimated_cpu_cores).toFixed(1)+" cores"}</small>
        {item.reasons.map((reason,index)=><small key={index}>{reason}</small>)}
        {Object.keys(item.capacity_snapshot).length>0&&<small>Capacity at decision: CPU {item.capacity_snapshot.cpu_logical_cores==null?"unknown":item.capacity_snapshot.cpu_logical_cores+" logical cores, "+(item.capacity_snapshot.cpu_utilization_percent==null?"utilization unknown":Number(item.capacity_snapshot.cpu_utilization_percent).toFixed(1)+"% used")+", "+(item.capacity_snapshot.scheduler_reserved_cpu_cores==null?"0":Number(item.capacity_snapshot.scheduler_reserved_cpu_cores).toFixed(1))+" reserved"} · {item.capacity_snapshot.gpu_memory_used_mib==null?"GPU usage unknown":mib(Number(item.capacity_snapshot.gpu_memory_used_mib))+" GPU used"} · {item.capacity_snapshot.ram_available_bytes==null?"RAM availability unknown":mib(Number(item.capacity_snapshot.ram_available_bytes)/1048576)+" RAM available"} · existing reservations {mib(Number(item.capacity_snapshot.scheduler_reserved_vram_mib||0))} VRAM / {mib(Number(item.capacity_snapshot.scheduler_reserved_ram_mib||0))} RAM</small>}
        {item.profile_evidence?.profile_name&&<small>Profile evidence: {item.profile_evidence.profile_name} · updated {item.profile_evidence.profile_updated_at||"unknown"}</small>}
      </article>)}{!decisions.length&&<div className="empty-state">No admission decisions have been recorded yet. Evaluate the queue to create the first record.</div>}</div>
    </details>
    <div className="scheduler-jobs">{jobs.map(job=><article className="scheduler-job" key={job.id}>
      <div className="record-top"><span className={"run-status "+job.status}>{job.status}</span><span>{job.kind}</span><span>Priority {job.priority}</span></div>
      <strong>{job.name}</strong>
      <small>VRAM {job.estimated_vram_mib==null?"unknown":mib(job.estimated_vram_mib)} · RAM {job.estimated_ram_mib==null?"unknown":mib(job.estimated_ram_mib)} · GPU {job.gpu_heavy===false?"CPU-only":job.gpu_heavy===true?"yes":"assumed"}</small>
      {job.runtime_profile_id&&<small>Runtime profile: {profiles.find(profile=>profile.id===job.runtime_profile_id)?.name||"saved profile"} · resource estimates are a dispatch-time snapshot</small>}
      {job.last_decision?.reasons?.map((reason,index)=><small key={index}>{reason}</small>)}
      {job.status==="reserved"&&<small>Reservation expires: {job.lease_expires_at?new Date(job.lease_expires_at).toLocaleTimeString():"—"}</small>}
      {job.status==="running"&&<small>{executions.some(item=>item.job_id===job.id)?"Evo-managed command is supervised; completion is recorded automatically.":"External workload is user-confirmed; Evo does not monitor or control it."}</small>}
      <div className="inline-actions">
        {job.status==="reserved"&&<><button className="quiet-button" disabled={busy} onClick={()=>void execute(job)}>Execute allowlisted command</button><button className="quiet-button" disabled={busy} onClick={()=>void action("/hardware/scheduler/jobs/"+job.id+"/start")}>Confirm external start</button></>}
        {job.status==="running"&&!executions.some(item=>item.job_id===job.id)&&<><button className="quiet-button" disabled={busy} onClick={()=>void action("/hardware/scheduler/jobs/"+job.id+"/finish",{outcome:"completed"})}>Mark external job completed</button><button className="quiet-button" disabled={busy} onClick={()=>void action("/hardware/scheduler/jobs/"+job.id+"/finish",{outcome:"failed",note:"Marked failed by user"})}>Mark external job failed</button></>}
        {(job.status==="queued"||job.status==="reserved")&&<button className="quiet-button danger" disabled={busy} onClick={()=>void action("/hardware/scheduler/jobs/"+job.id+"/cancel")}>Cancel queued job</button>}
      </div>
    </article>)}
    {!jobs.length&&<div className="empty-state">No scheduled workloads yet. Add a workload above to begin building a persistent queue.</div>}</div>
    <div className="panel-toolbar execution-history-head"><div><h3>Managed execution history</h3><p>Commands started by Evo, including captured output and restart recovery.</p></div><span className="workspace-count">{executions.length} records</span></div>
    <div className="execution-list">{executions.map(item=><article className="execution-card" key={item.id}>
      <div className="record-top"><span className={"run-status "+item.status}>{item.status}</span><span>Job {item.job_id.slice(0,8)}</span><span>{item.elapsed_seconds==null?"—":item.elapsed_seconds+"s"}</span>{item.returncode!==null&&<span>Exit {item.returncode}</span>}</div>
      <code>{JSON.stringify(item.argv)}</code>
      <small>Workspace: {item.workspace} · PID: {item.pid??"—"} · Timeout: {item.timeout_seconds}s</small>
      {item.resource_measurements&&<div className="execution-measurements"><small>Host measurements · {item.resource_measurements.sample_count} successful samples · {item.resource_measurements.sample_errors} probe errors</small><small>Sampling quality: {({multi_sample_no_probe_errors:"multiple successful samples; no probe errors",single_sample:"only one successful sample",probe_errors:"one or more telemetry probes failed",no_samples:"no telemetry samples"} as Record<string,string>)[item.resource_measurements.sampling_quality||""]||"legacy summary without quality metadata"}{item.resource_measurements.sample_success_rate_percent==null?"":" · "+item.resource_measurements.sample_success_rate_percent+"% probe success"}</small>{item.resource_measurements.metric_sample_counts&&<small>Metric coverage: GPU VRAM {item.resource_measurements.metric_sample_counts.gpu_memory_used_mib??0}/{item.resource_measurements.sample_count} · RAM {item.resource_measurements.metric_sample_counts.ram_used_mib??0}/{item.resource_measurements.sample_count} · GPU utilization {item.resource_measurements.metric_sample_counts.gpu_utilization_percent??0}/{item.resource_measurements.sample_count} · CPU utilization {item.resource_measurements.metric_sample_counts.cpu_utilization_percent??0}/{item.resource_measurements.sample_count}</small>}<small>Scheduler estimate at admission: {(()=>{const decision=decisions.find(record=>record.job_id===item.job_id&&record.decision!=="expired");return decision?("VRAM "+(decision.resource_estimates.estimated_vram_mib==null?"unknown":mib(Number(decision.resource_estimates.estimated_vram_mib)))+" · RAM "+(decision.resource_estimates.estimated_ram_mib==null?"unknown":mib(Number(decision.resource_estimates.estimated_ram_mib)))):"No retained admission decision";})()} · Host peaks below include concurrent workloads and are not process-attributed.</small><small>Peak VRAM {item.resource_measurements.peaks.gpu_memory_used_mib==null?"unknown":mib(item.resource_measurements.peaks.gpu_memory_used_mib)} · Peak RAM {item.resource_measurements.peaks.ram_used_mib==null?"unknown":mib(item.resource_measurements.peaks.ram_used_mib)} · GPU {item.resource_measurements.peaks.gpu_utilization_percent==null?"unknown":fmt(item.resource_measurements.peaks.gpu_utilization_percent,0)+"%"} · CPU {item.resource_measurements.peaks.cpu_utilization_percent==null?"unknown":fmt(item.resource_measurements.peaks.cpu_utilization_percent,0)+"%"}</small><small>{item.resource_measurements.attribution}</small>{item.resource_measurements.process_memory_attribution&&<small>Process-group RAM (summed RSS): {item.resource_measurements.process_memory_attribution.peak_memory_used_mib==null?"unknown":mib(item.resource_measurements.process_memory_attribution.peak_memory_used_mib)} · {item.resource_measurements.process_memory_attribution.sample_count} complete samples · peak {item.resource_measurements.process_memory_attribution.peak_process_count==null?"unknown":item.resource_measurements.process_memory_attribution.peak_process_count+" processes"}. RSS may double-count shared pages; detached children and incomplete procfs samples are excluded. Host RAM remains shown separately above.</small>}{item.resource_measurements.process_cpu_attribution&&<small>Process-group CPU: {item.resource_measurements.process_cpu_attribution.peak_cpu_percent_of_host_capacity==null?"unknown":fmt(item.resource_measurements.process_cpu_attribution.peak_cpu_percent_of_host_capacity,1)+"% of total host CPU capacity"} · {item.resource_measurements.process_cpu_attribution.peak_core_equivalents==null?"unknown":fmt(item.resource_measurements.process_cpu_attribution.peak_core_equivalents,2)+" CPU cores"} · {item.resource_measurements.process_cpu_attribution.sample_count} measured samples. Tick deltas are normalized by logical CPU count; short-lived or detached children may be undercounted. Host CPU remains shown separately above.</small>}{item.resource_measurements.gpu_process_attribution&&<small>GPU memory attributed to Evo-owned process group: {item.resource_measurements.gpu_process_attribution.peak_memory_used_mib==null?"unknown":mib(item.resource_measurements.gpu_process_attribution.peak_memory_used_mib)} · {item.resource_measurements.gpu_process_attribution.sample_count} attributable samples · peak {item.resource_measurements.gpu_process_attribution.peak_process_count==null?"unknown":item.resource_measurements.gpu_process_attribution.peak_process_count+" NVIDIA processes"}. Only NVIDIA PIDs verified in the same owned process group are counted; detached children may be missed. RAM, CPU, GPU utilization, temperature, and power remain host-wide.</small>}<small>Short runs may have too few samples; concurrent workloads contribute to host-wide peaks.</small></div>}
      {item.status==="launch_uncertain"&&<p className="failed-note">Launch outcome unknown: Evo restarted after requesting this subprocess but before recording its PID. Evo did not terminate or retry it. Inspect the process manually before retrying.</p>}
      {item.error&&<p className="failed-note">{item.error}</p>}
      {item.stdout&&<details><summary>Standard output</summary><pre>{item.stdout}</pre></details>}
      {item.stderr&&<details><summary>Standard error</summary><pre>{item.stderr}</pre></details>}
    </article>)}{!executions.length&&<div className="empty-state">No Evo-managed commands have been executed.</div>}</div>
  </section>;
}

type AcquiredModel = {
  id:string;status:string;updated_at:string;
  manifest:{repository:string;revision:string;quantization:string};
  result:{destination:string;artifacts:Array<{path:string;size_bytes:number;sha256:string;status:string}>};
};
type ConfigurationCandidate = {
  id:string;name:string;kind:string;assumptions:string[];
  profile:{name:string;context_size:number|null;gpu_layers:string;kv_cache_k:string;kv_cache_v:string;kv_cache_placement:"gpu"|"host";batch_size:number|null;ubatch_size:number|null;allowed_arguments:string[]};
  estimate:{kv_cache_mib_estimate:number|null;estimated_vram_mib:number|null;estimated_ram_mib:number|null;fit_assessment:string;fit_assessment_reason:string};
};
type ConfigurationCandidatePlan = {
  baseline:{kv_cache_mib_estimate:number|null;estimated_vram_mib:number|null;estimated_ram_mib:number|null;fit_assessment:string};
  candidates:ConfigurationCandidate[];unknowns:string[];limitations:string[];
  safety:{profile_modified:boolean;runtime_launched:boolean;downloads_performed:boolean};
};
type RuntimeProfile = {
  id:string;name:string;model:string;model_file:string;runtime:string;
  executable_path:string;allowed_arguments:string[];
  context_size:number|null;layers:number|null;kv_heads:number|null;head_dim:number|null;
  key_bytes:number;value_bytes:number;resident_vram_mib:number|null;estimated_ram_mib:number|null;estimated_cpu_cores:number|null;
  gpu_layers:string;kv_cache_k:string;kv_cache_v:string;
  batch_size:number|null;ubatch_size:number|null;readiness_probe_port:number|null;notes:string;
  kv_cache_placement:"gpu"|"host";
};
type GgufInspection = {
  format:string; version:number; tensor_count:number; file_size_bytes:number;
  parameter_count:number; tensor_payload_bytes:number; tensor_payload_complete:boolean;
  tensor_payload_parameter_coverage_percent:number|null; unsupported_tensor_types:string[];
  tensor_types:{type:string;tensor_count:number;parameter_count:number;payload_bytes:number|null;parameter_share_percent:number|null}[];
  architecture:string; layers:number|null; kv_heads:number|null; head_dim:number|null;
  trained_context_length:number|null; metadata_bytes_read:number; alignment_bytes:number;
  tensor_data_offset_bytes:number|null; tensor_data_section_bytes:number|null; source:string; limitations:string[];
};
type RuntimeProfileEstimate = {
  profile: {id:string;name:string;model:string;runtime:string;kv_cache_placement:"gpu"|"host"};
  estimate: {model_file_mib:number|null;model_weights_mib:number|null;kv_cache_mib_estimate:number|null;kv_cache_method:string;kv_cache_placement:"gpu"|"host";gpu_kv_demand_mib:number|null;host_kv_demand_mib:number|null;estimated_vram_mib:number|null;estimated_ram_mib:number|null;vram_free_mib:number|null;ram_free_mib:number|null;fit_assessment:string;fit_assessment_reason:string;warnings:string[]};
  admission_estimate: {estimated_vram_mib:number|null;estimated_ram_mib:number|null;estimated_cpu_cores:number|null;resource_estimates_complete:boolean;ready_for_cpu_admission:boolean;basis:string};
  telemetry_error: string|null; assessment: string; limitations: string[];
};
const KV_CACHE_BLOCK_LAYOUTS: Record<string, [number, number]> = {
  f32:[1,4], f16:[1,2], bf16:[1,2], f8_e4m3:[1,1],
  q8_0:[32,34], q4_0:[32,18], q4_1:[32,20], q5_0:[32,22], q5_1:[32,24], iq4_nl:[32,18],
};
function kvCacheBytesPerHead(type:string,headDim:number,fallbackBytes:number):number|null {
  const label=type.trim().toLowerCase();
  const layout=label?KV_CACHE_BLOCK_LAYOUTS[label]:undefined;
  if(label&&!layout)return headDim*fallbackBytes;
  if(!layout)return headDim*fallbackBytes;
  if(headDim%layout[0]!==0)return null;
  return headDim/layout[0]*layout[1];
}
const optionalNumber = (value: string): number | null => value.trim() ? Number(value) : null;

function RuntimeProfilesPanel() {
  const [profiles,setProfiles]=useState<RuntimeProfile[]>([]);
  const [installedBackends,setInstalledBackends]=useState<InstalledBackend[]>([]);
  const [acquiredModels,setAcquiredModels]=useState<AcquiredModel[]>([]);
  const [selectedAcquiredArtifact,setSelectedAcquiredArtifact]=useState("");
  const [selectedInstalledBackend,setSelectedInstalledBackend]=useState("");
  const [selectedId,setSelectedId]=useState("");
  const [form,setForm]=useState({
    name:"",model:"",model_file:"",runtime:"llama.cpp",executable_path:"",allowed_arguments:"",context_size:"",layers:"",
    kv_heads:"",head_dim:"",key_bytes:"2",value_bytes:"2",resident_vram_mib:"",estimated_ram_mib:"",estimated_cpu_cores:"",gpu_layers:"",
    kv_cache_k:"",kv_cache_v:"",batch_size:"",ubatch_size:"",readiness_probe_port:"",notes:"",
    kv_cache_placement:"gpu",
  });
  const [estimate,setEstimate]=useState<RuntimeProfileEstimate|null>(null);
  const [candidatePlan,setCandidatePlan]=useState<ConfigurationCandidatePlan|null>(null);
  const [inspection,setInspection]=useState<GgufInspection|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const refresh=useCallback(async()=>{
    try {
      const [items,backends,models]=await Promise.all([
        api<RuntimeProfile[]>("/hardware/profiles"),
        api<{items:InstalledBackend[]}>("/hardware/backend-installations"),
        api<{items:AcquiredModel[]}>("/hardware/model-acquisitions")
      ]);
      setProfiles(items);setInstalledBackends(backends.items);setAcquiredModels(models.items);
      if(selectedId&&!items.some(item=>item.id===selectedId))setSelectedId("");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
  },[selectedId]);
  useEffect(()=>{void refresh();},[refresh]);
  function selectProfile(id:string) {
    setSelectedId(id);setSelectedInstalledBackend("");setSelectedAcquiredArtifact("");setEstimate(null);setInspection(null);setCandidatePlan(null);setError("");
    const profile=profiles.find(item=>item.id===id);
    if(!profile){setForm({name:"",model:"",model_file:"",runtime:"llama.cpp",executable_path:"",allowed_arguments:"",context_size:"",layers:"",
      kv_heads:"",head_dim:"",key_bytes:"2",value_bytes:"2",resident_vram_mib:"",estimated_ram_mib:"",estimated_cpu_cores:"",gpu_layers:"",
      kv_cache_k:"",kv_cache_v:"",batch_size:"",ubatch_size:"",readiness_probe_port:"",notes:"",
      kv_cache_placement:"gpu"});return;}
    setForm({
      name:profile.name,model:profile.model,model_file:profile.model_file,runtime:profile.runtime,
      executable_path:profile.executable_path||"",allowed_arguments:(profile.allowed_arguments||[]).join("\n"),
      context_size:profile.context_size==null?"":String(profile.context_size),
      layers:profile.layers==null?"":String(profile.layers),kv_heads:profile.kv_heads==null?"":String(profile.kv_heads),
      head_dim:profile.head_dim==null?"":String(profile.head_dim),key_bytes:String(profile.key_bytes),
      value_bytes:String(profile.value_bytes),resident_vram_mib:profile.resident_vram_mib==null?"":String(profile.resident_vram_mib),
      estimated_ram_mib:profile.estimated_ram_mib==null?"":String(profile.estimated_ram_mib),
      estimated_cpu_cores:profile.estimated_cpu_cores==null?"":String(profile.estimated_cpu_cores),
      gpu_layers:profile.gpu_layers,kv_cache_k:profile.kv_cache_k,
      kv_cache_v:profile.kv_cache_v,batch_size:profile.batch_size==null?"":String(profile.batch_size),
      ubatch_size:profile.ubatch_size==null?"":String(profile.ubatch_size),readiness_probe_port:profile.readiness_probe_port==null?"":String(profile.readiness_probe_port),notes:profile.notes,
      kv_cache_placement:profile.kv_cache_placement||"gpu",
    });
  }
  function update<K extends keyof typeof form>(key:K,value:string) {
    setForm(current=>({...current,[key]:value}));setEstimate(null);setInspection(null);setCandidatePlan(null);
  }
  async function save(event:FormEvent) {
    event.preventDefault();if(busy||!form.name.trim())return;
    const payload={
      name:form.name.trim(),model:form.model,model_file:form.model_file,runtime:form.runtime,
      executable_path:form.executable_path,allowed_arguments:form.allowed_arguments.split(/\r?\n/).filter(item=>item.length>0),
      context_size:optionalNumber(form.context_size),layers:optionalNumber(form.layers),
      kv_heads:optionalNumber(form.kv_heads),head_dim:optionalNumber(form.head_dim),
      key_bytes:Number(form.key_bytes),value_bytes:Number(form.value_bytes),
      resident_vram_mib:optionalNumber(form.resident_vram_mib),estimated_ram_mib:optionalNumber(form.estimated_ram_mib),
      estimated_cpu_cores:optionalNumber(form.estimated_cpu_cores),gpu_layers:form.gpu_layers,
      kv_cache_k:form.kv_cache_k,kv_cache_v:form.kv_cache_v,batch_size:optionalNumber(form.batch_size),
      ubatch_size:optionalNumber(form.ubatch_size),readiness_probe_port:optionalNumber(form.readiness_probe_port),notes:form.notes,
      kv_cache_placement:form.kv_cache_placement,
    };
    if(Object.values(payload).some(value=>typeof value==="number"&&!Number.isFinite(value))) {
      setError("Numeric profile fields must contain valid numbers.");return;
    }
    setBusy(true);setError("");
    try {
      const saved=await api<RuntimeProfile>(selectedId?"/hardware/profiles/"+encodeURIComponent(selectedId):"/hardware/profiles",
        {...json(payload),method:selectedId?"PUT":"POST"});
      await refresh();setSelectedId(saved.id);setEstimate(null);setInspection(null);
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function planCandidates(){
    if(!selectedId||busy)return;
    setBusy(true);setError("");
    try {
      setCandidatePlan(await api<ConfigurationCandidatePlan>(
        "/hardware/profiles/"+encodeURIComponent(selectedId)+"/experiment-candidates"
      ));
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  function loadCandidate(candidate:ConfigurationCandidate){
    setSelectedId("");setSelectedInstalledBackend("");setSelectedAcquiredArtifact("");
    setEstimate(null);setInspection(null);setCandidatePlan(null);setError("");
    setForm(current=>({...current,
      name:candidate.profile.name,
      context_size:candidate.profile.context_size==null?"":String(candidate.profile.context_size),
      gpu_layers:candidate.profile.gpu_layers==null?"":String(candidate.profile.gpu_layers),
      kv_cache_k:candidate.profile.kv_cache_k||"",
      kv_cache_v:candidate.profile.kv_cache_v||"",
      kv_cache_placement:candidate.profile.kv_cache_placement,
      batch_size:candidate.profile.batch_size==null?"":String(candidate.profile.batch_size),
      ubatch_size:candidate.profile.ubatch_size==null?"":String(candidate.profile.ubatch_size),
      allowed_arguments:candidate.profile.allowed_arguments.join("\n"),
    }));
  }
  async function runEstimate() {
    if(!selectedId||busy)return;
    setBusy(true);setError("");
    try {setEstimate(await api<RuntimeProfileEstimate>("/hardware/profiles/"+encodeURIComponent(selectedId)+"/estimate"));}
    catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function inspectModel() {
    if(!selectedId||busy)return;
    setBusy(true);setError("");setInspection(null);
    try {setInspection(await api<GgufInspection>("/hardware/profiles/"+encodeURIComponent(selectedId)+"/inspect"));}
    catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  function applyInspection() {
    if(!inspection)return;
    setForm(current=>({...current,
      model:current.model.trim()||inspection.architecture,
      layers:inspection.layers==null?current.layers:String(inspection.layers),
      kv_heads:inspection.kv_heads==null?current.kv_heads:String(inspection.kv_heads),
      head_dim:inspection.head_dim==null?current.head_dim:String(inspection.head_dim),
    }));
    setEstimate(null);
  }
  const numeric=(key:keyof typeof form,label:string,step="1")=><label>{label}<input type="number" min="1" step={step} value={form[key]} disabled={busy} onChange={event=>update(key,event.target.value)}/></label>;
  const projectionInputs=[form.layers,form.kv_heads,form.head_dim,form.key_bytes,form.value_bytes].map(value=>Number(value));
  const keyHeadBytes=kvCacheBytesPerHead(form.kv_cache_k,projectionInputs[2],projectionInputs[3]);
  const valueHeadBytes=kvCacheBytesPerHead(form.kv_cache_v,projectionInputs[2],projectionInputs[4]);
  const projectionIssue=keyHeadBytes===null?("K cache "+form.kv_cache_k+" requires a head dimension divisible by "+KV_CACHE_BLOCK_LAYOUTS[form.kv_cache_k.trim().toLowerCase()][0]+"."):valueHeadBytes===null?("V cache "+form.kv_cache_v+" requires a head dimension divisible by "+KV_CACHE_BLOCK_LAYOUTS[form.kv_cache_v.trim().toLowerCase()][0]+"."):"";
  const projectionValid=projectionInputs.every(value=>Number.isSafeInteger(value)&&value>0)&&keyHeadBytes!==null&&valueHeadBytes!==null&&Number.isSafeInteger(keyHeadBytes+valueHeadBytes);
  const projectionContexts=[8192,16384,32768,65536,102400,131072];
  const currentContext=Number(form.context_size);
  if(Number.isSafeInteger(currentContext)&&currentContext>0&&!projectionContexts.includes(currentContext))projectionContexts.push(currentContext);
  const residentVramMib=Number(form.resident_vram_mib);
  const residentVramValid=form.resident_vram_mib.trim()!==""&&Number.isSafeInteger(residentVramMib)&&residentVramMib>=0;
  const kvProjections=projectionValid?projectionContexts.sort((a,b)=>a-b).map(context=>{
    const bytes=BigInt(context)*BigInt(projectionInputs[0])*BigInt(projectionInputs[1])*BigInt(keyHeadBytes!+valueHeadBytes!);
    const mibValue=Number(bytes)/1048576*1.15;
    const kvMib=Number.isFinite(mibValue)?mibValue:null;
    let combinedMib: number|null = residentVramValid ? residentVramMib : null;
    if (form.kv_cache_placement === "gpu" && kvMib != null && residentVramValid) combinedMib = residentVramMib + kvMib;
    return {context,kvMib,combinedMib:Number.isFinite(combinedMib)?combinedMib:null};
  }):[];
  const budget=(key:"resident_vram_mib"|"estimated_ram_mib",label:string)=><label>{label}<input type="number" min="0" max="1000000" step="1" value={form[key]} disabled={busy} onChange={event=>update(key,event.target.value)} placeholder="Required for admission"/></label>;
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Runtime profiles</h2><p>Save model architecture and explicit memory budgets so resource estimates can be reused by the scheduler.</p></div><span className="run-status">ADVISORY ONLY</span></div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    <div className="inline-actions">
      <label>Saved profile<select value={selectedId} disabled={busy} onChange={event=>selectProfile(event.target.value)}><option value="">New profile…</option>{profiles.map(profile=><option key={profile.id} value={profile.id}>{profile.name} · {profile.model||"model unspecified"}</option>)}</select></label>
      {selectedId&&<><button className="quiet-button" type="button" disabled={busy} onClick={inspectModel}>Inspect GGUF metadata</button><button className="quiet-button" type="button" disabled={busy} onClick={runEstimate}>Estimate current fit</button><button className="quiet-button" type="button" disabled={busy||!selectedId} onClick={()=>void planCandidates()}>Plan configuration candidates</button></>}
      <button className="quiet-button" type="button" disabled={busy} onClick={()=>selectProfile("")}>New profile</button><button className="quiet-button" type="button" disabled={busy} onClick={()=>void refresh()}>Refresh profiles, models, and backends</button>
    </div>
    <form className="scheduler-form" onSubmit={save}>
      <label>Profile name<input value={form.name} disabled={busy} onChange={event=>update("name",event.target.value)} maxLength={100} required/></label>
      <label>Model<input value={form.model} disabled={busy} onChange={event=>update("model",event.target.value)} maxLength={200} placeholder="e.g. Qwen 27B"/></label>
      <label>Runtime<input value={form.runtime} disabled={busy} onChange={event=>update("runtime",event.target.value)} maxLength={100} placeholder="e.g. llama.cpp"/></label>
      <label>Approved executable path<input value={form.executable_path} disabled={busy} onChange={event=>update("executable_path",event.target.value)} maxLength={4096} placeholder="/usr/bin/llama-server"/></label>
      <label>Installed Evo-managed backend<select value={selectedInstalledBackend} disabled={busy||!installedBackends.length} onChange={event=>{const selected=installedBackends.find(item=>item.id===event.target.value);setSelectedInstalledBackend(event.target.value);if(selected?.result?.executable_path)update("executable_path",selected.result.executable_path);}}>
        <option value="">Choose an installed backend to fill executable path…</option>
        {installedBackends.map(item=><option key={item.id} value={item.id}>{item.manifest.repository} · {item.manifest.tag}</option>)}
      </select></label>
      <small>Selecting an installation only fills the executable field. The runtime profile changes only when you explicitly save it; activation still requires a separate managed-runtime approval.</small>
      <label className="scheduler-command">Exact allowed arguments (one argv item per line)<textarea value={form.allowed_arguments} disabled={busy} onChange={event=>update("allowed_arguments",event.target.value)} rows={4} maxLength={32768} placeholder={"--model\n/path/to/model.gguf\n--port\n19000"}/></label>
      <small>Managed launch proposals use only this saved executable and exact argument list. Each line is one argument; no shell expansion or interpolation occurs. Review the profile revision before approving a launch.</small>
      <label>Model file path<input value={form.model_file} disabled={busy} onChange={event=>update("model_file",event.target.value)} maxLength={1000} placeholder="Optional local model path"/></label>
      <label>Acquired Evo model artifact<select value={selectedAcquiredArtifact} disabled={busy||!acquiredModels.length} onChange={event=>{if(!event.target.value){setSelectedAcquiredArtifact("");return;}const [jobId,artifactPath]=JSON.parse(event.target.value) as [string,string];const model=acquiredModels.find(item=>item.id===jobId);if(model&&artifactPath){setSelectedAcquiredArtifact(event.target.value);update("model_file",model.result.destination+"/"+artifactPath);}}}>
        <option value="">Choose a verified acquired artifact to fill model path…</option>
        {acquiredModels.flatMap(model=>model.result.artifacts.map(artifact=><option key={model.id+"::"+artifact.path} value={JSON.stringify([model.id,artifact.path])}>{model.manifest.repository} · {model.manifest.quantization} · {artifact.path}</option>))}
      </select></label>
      <small>Selecting an artifact only fills the model path. The profile changes only when you explicitly save it; model acquisition itself never activates a runtime.</small>
      {numeric("context_size","Context tokens")}
      {numeric("layers","Model layers")}
      {numeric("kv_heads","KV heads")}
      {numeric("head_dim","Head dimension")}
      {numeric("key_bytes","KV key fallback bytes per element")}
      {numeric("value_bytes","KV value fallback bytes per element")}
      {budget("resident_vram_mib","Estimated resident model VRAM (MiB, excluding KV cache)")}
      {budget("estimated_ram_mib","Estimated base host RAM (MiB, excluding KV cache)")}
      <label>Estimated CPU demand (core equivalents)<input type="number" min="0" max="256" step="0.1" value={form.estimated_cpu_cores} disabled={busy} onChange={event=>update("estimated_cpu_cores",event.target.value)} placeholder="Optional; reused by scheduler"/></label>
      <label>GPU layers<input value={form.gpu_layers} disabled={busy} onChange={event=>update("gpu_layers",event.target.value)} maxLength={40} placeholder="e.g. all or 40"/></label>
      <label>KV cache K type<input value={form.kv_cache_k} disabled={busy} onChange={event=>update("kv_cache_k",event.target.value)} maxLength={40} placeholder="e.g. q8_0 or f16"/></label>
      <label>KV cache V type<input value={form.kv_cache_v} disabled={busy} onChange={event=>update("kv_cache_v",event.target.value)} maxLength={40} placeholder="e.g. q8_0 or f16"/></label>
      <label>KV cache placement<select value={form.kv_cache_placement} disabled={busy} onChange={event=>update("kv_cache_placement",event.target.value)}><option value="gpu">GPU-resident KV cache (default)</option><option value="host">Host-resident KV cache (--no-kv-offload; increases host RAM demand)</option></select></label>
      <small>GPU placement counts the KV cache toward VRAM admission. Host placement keeps the KV cache out of GPU VRAM (llama.cpp --no-kv-offload) so it does not count toward GPU admission; instead it increases host RAM demand by the KV-cache size. Host placement is only supported for llama.cpp and requires the approved arguments to include exactly --no-kv-offload. Evo validates this contract on save and again when you review a launch proposal. No launch arguments are rewritten automatically.</small>
      <small>Known llama.cpp cache types use their actual quantization-block overhead in projections. Unknown labels fall back to the configured bytes per element. Storage estimates do not guarantee backend/kernel support for a K/V combination.</small>
      {projectionIssue&&<small className="workspace-error">{projectionIssue}</small>}
      {numeric("batch_size","Batch size")}
      {numeric("ubatch_size","Micro-batch size")}
      <label>Optional llama.cpp readiness port<input type="number" min="1" max="65535" step="1" value={form.readiness_probe_port} disabled={busy} onChange={event=>update("readiness_probe_port",event.target.value)} placeholder="Blank = process-only startup check"/></label>
      <small>When configured, Evo requires the approved executable to be llama-server with exactly --host 127.0.0.1 and the matching --port. It polls the fixed /health endpoint for up to 60 seconds; no arbitrary host, path, or shell probe is accepted.</small>
      <label className="scheduler-command">Notes<textarea value={form.notes} disabled={busy} onChange={event=>update("notes",event.target.value)} rows={2} maxLength={4000}/></label>
      <div className="inline-actions"><button type="submit" disabled={busy||!form.name.trim()}>{busy?"Saving…":selectedId?"Save profile":"Save new profile"}</button></div>
    </form>
    {candidatePlan&&<div className="budget-recommendation">
      <strong>Bounded configuration candidates · not executed</strong>
      <span>Baseline KV: {candidatePlan.baseline.kv_cache_mib_estimate==null?"unknown":mib(candidatePlan.baseline.kv_cache_mib_estimate)} · estimated VRAM: {candidatePlan.baseline.estimated_vram_mib==null?"unknown":mib(candidatePlan.baseline.estimated_vram_mib)} · assessment: {candidatePlan.baseline.fit_assessment}</span>
      {candidatePlan.candidates.map(candidate=><div className="process-row" key={candidate.id}>
        <strong>{candidate.name}</strong>
        <span>KV {candidate.estimate.kv_cache_mib_estimate==null?"unknown":mib(candidate.estimate.kv_cache_mib_estimate)} · VRAM {candidate.estimate.estimated_vram_mib==null?"unknown":mib(candidate.estimate.estimated_vram_mib)} · RAM {candidate.estimate.estimated_ram_mib==null?"unknown":mib(candidate.estimate.estimated_ram_mib)} · {candidate.estimate.fit_assessment}</span>
        <button type="button" className="quiet-button" disabled={busy} onClick={()=>loadCandidate(candidate)}>Load into new profile</button>
        <details className="tensor-breakdown">
          <summary>Review exact argv tokens (not shell syntax)</summary>
          <code>{candidate.profile.allowed_arguments.map(value=>JSON.stringify(value)).join(" ")}</code>
        </details>
        <small>{candidate.assumptions.join(" ")}</small>
        <small>{candidate.estimate.fit_assessment_reason}</small>
      </div>)}
      {!candidatePlan.candidates.length&&<p>No candidates can be safely derived from this profile.</p>}
      {candidatePlan.unknowns.map((item,index)=><small key={"unknown-"+index}>{item}</small>)}
      {candidatePlan.limitations.map((item,index)=><small key={"limitation-"+index}>{item}</small>)}
      <small>Loading a candidate only fills the unsaved profile editor. Saving the profile and approving a managed-runtime launch are separate actions. These are estimates, not an optimizer or proof of fit.</small>
    </div>}
    {inspection&&<div className="budget-recommendation">
      <strong>GGUF metadata found: {inspection.architecture} · version {inspection.version}</strong>
      <span>Layers: {inspection.layers??"unknown"} · KV heads: {inspection.kv_heads??"unknown"} · Head dimension: {inspection.head_dim??"unknown"}</span>
      <small>Trained context length: {inspection.trained_context_length??"not present"} · {inspection.tensor_count.toLocaleString()} tensors · {(inspection.file_size_bytes/1073741824).toFixed(2)} GiB file · {(inspection.parameter_count/1e9).toFixed(2)}B parameters · {inspection.metadata_bytes_read.toLocaleString()} header bytes read · {inspection.alignment_bytes}-byte alignment · tensor data starts {inspection.tensor_data_offset_bytes==null?"not present":("at byte "+inspection.tensor_data_offset_bytes.toLocaleString())} · data section {inspection.tensor_data_section_bytes==null?"—":(inspection.tensor_data_section_bytes/1048576).toFixed(1)+" MiB"}</small>
      <small>Tensor type mix (parameter share): {inspection.tensor_types.map(item=>item.type+" "+(item.parameter_share_percent??0).toFixed(1)+"%").join(" · ")||"unavailable"}</small>
      <small>{inspection.tensor_payload_complete?"Calculated GGUF tensor payload":"Known GGUF tensor payload (partial)"}: {(inspection.tensor_payload_bytes/1048576).toFixed(1)} MiB · {inspection.tensor_payload_parameter_coverage_percent==null?"coverage unknown":inspection.tensor_payload_parameter_coverage_percent.toFixed(1)+"% of parameters covered"}</small>
      {inspection.unsupported_tensor_types.length>0&&<small>Unestimated tensor encodings or block shapes: {inspection.unsupported_tensor_types.join(", ")}</small>}
      <details className="tensor-breakdown">
        <summary>Per-encoding tensor storage (largest 16 groups)</summary>
        <div className="process-table">
          {inspection.tensor_types.map(item=><div className="process-row" key={item.type}>
            <strong>{item.type}</strong>
            <span>{item.tensor_count.toLocaleString()} tensors · {(item.parameter_count/1e9).toFixed(3)}B parameters · {(item.parameter_share_percent??0).toFixed(1)}% of parameters</span>
            <span>{item.payload_bytes==null?"Payload unestimated":(item.payload_bytes/1048576).toFixed(1)+" MiB calculated"}</span>
          </div>)}
        </div>
        <small>Groups are ordered by parameter count. A group's payload is shown only when every tensor in that encoding group has a supported, block-aligned layout. The list is limited to the 16 largest groups.</small>
      </details>
      <small>Tensor payload bytes account for supported GGML block layouts only; unknown/new encodings are left unestimated. This excludes alignment padding, metadata, runtime overhead, and GPU offload, so it is not a resident-VRAM estimate. These are suggestions only. Applying them updates the editor; save the profile to persist. Active context size and KV cache types are never inferred.</small>
      <button type="button" className="quiet-button" disabled={busy} onClick={applyInspection}>Apply detected architecture to editor</button>
      {inspection.limitations.map((item,index)=><small key={index}>{item}</small>)}
    </div>}
    {kvProjections.length>0&&<div className="budget-recommendation">
      <strong>KV cache context planner</strong>
      <span>Estimated cache allocation at common context lengths, using recognized K/V block layouts or the configured bytes-per-element fallback.</span>
      <div className="process-table">
        <div className="process-row process-header"><span>Context</span><span>KV cache</span><span>Profile VRAM budget{form.kv_cache_placement==="host"?" (KV to host RAM)":" + KV"}</span></div>
        {kvProjections.map(item=><div className="process-row" key={item.context}>
          <strong>{item.context.toLocaleString()} tokens{item.context===currentContext?" · current":""}</strong>
          <span>{item.kvMib==null?"Outside numeric range":mib(item.kvMib)}</span>
          <span>{item.combinedMib==null?"Set resident VRAM budget":mib(item.combinedMib)}</span>
        </div>)}
      </div>
      <small>KV cache uses the existing 15% safety margin. Recognized llama.cpp cache types include quantization-block overhead; unrecognized labels use the configured bytes-per-element fallback. “Profile budget + KV” adds the user-entered resident model VRAM estimate (excluding KV) to that projection; it is a planning sum, not a measured allocation or fit guarantee. Runtime buffers, CUDA allocations, fragmentation, and offload effects are excluded. Context lengths above the model's trained context may not be usable.</small>
    </div>}
    {estimate&&<div className="budget-recommendation">
      <strong>Memory fit assessment: {estimate.assessment==="fits_estimates"?"Fits configured memory estimates":estimate.assessment==="insufficient_headroom"?"Insufficient memory headroom":"Unknown"}</strong>
      <small>{estimate.estimate.fit_assessment_reason}</small>
      <span>KV cache estimate: {mib(estimate.estimate.kv_cache_mib_estimate)} · Model file: {mib(estimate.estimate.model_file_mib)}</span>
      <span>KV cache placement: {estimate.estimate.kv_cache_placement||"unknown"} · GPU KV demand: {mib(estimate.estimate.gpu_kv_demand_mib)} · host KV demand: {mib(estimate.estimate.host_kv_demand_mib)}</span>
      <small>Observed free VRAM: {mib(estimate.estimate.vram_free_mib)} · Available RAM: {mib(estimate.estimate.ram_free_mib)}</small>
      <small>{estimate.estimate.kv_cache_method}</small>
      <small>Admission estimate: VRAM {mib(estimate.admission_estimate.estimated_vram_mib)} · RAM {mib(estimate.admission_estimate.estimated_ram_mib)} · CPU {estimate.admission_estimate.estimated_cpu_cores==null?"not budgeted":estimate.admission_estimate.estimated_cpu_cores+" cores"} · {estimate.admission_estimate.resource_estimates_complete?"GPU estimate complete":"GPU admission unknown"} · {estimate.admission_estimate.ready_for_cpu_admission?"RAM estimate available for CPU-only work":"RAM estimate missing"}</small>
      <small>{estimate.admission_estimate.basis}</small>
      {estimate.telemetry_error&&<small>Telemetry warning: {estimate.telemetry_error}</small>}
      {[...estimate.estimate.warnings,...estimate.limitations].map((warning,index)=><small key={index}>{warning}</small>)}
      <small>A positive result means the supplied estimates fit the current snapshot after protected reserves; it is not a launch guarantee. Unknown means Evo lacks enough validated information to claim that the profile fits. No runtime is started or changed.</small>
    </div>}
    {!profiles.length&&<div className="empty-state">No saved runtime profiles. Add architecture details to enable KV-cache estimates.</div>}
  </section>;
}

type ManagedRuntimeMeasurementSummary = {
  scope?: string;
  sample_count?: number;
  sample_errors?: number;
  sampling_quality?: string;
  first_sampled_at?: string | null;
  last_sampled_at?: string | null;
  peaks?: Record<string, number | null>;
  gpu_process_attribution?: {sample_count?:number;peak_memory_used_mib?:number|null;status_counts?:Record<string,number>;limitations?:string[]};
  process_memory_attribution?: {sample_count?:number;peak_memory_used_mib?:number|null;status_counts?:Record<string,number>;limitations?:string[]};
  process_cpu_attribution?: {sample_count?:number;peak_cpu_percent_of_host_capacity?:number|null;peak_core_equivalents?:number|null;status_counts?:Record<string,number>;limitations?:string[]};
  limitations?: string[];
};
type ManagedRuntimeRecord = {id:string;name:string;command:string;status:string;pid:number|null;updated_at:string;error:string;readiness_status:string;readiness_checked_at:string|null;readiness_probe:{type:string;port:number}|Record<string,never>;resource_measurements?:ManagedRuntimeMeasurementSummary};
type ManagedRuntimeList = {items:ManagedRuntimeRecord[];resource_reservations:Array<{runtime_id:string;source_profile_id:string|null;status:string;estimated_vram_mib:number;estimated_ram_mib:number;estimated_cpu_cores:number|null}>};
type ManagedRuntimeModelIds = {runtime_id:string;profile_id:string;endpoint:string;discovery:string;model_ids:string[];provider_identity_guessed:boolean;profile_modified:boolean;runtime_modified:boolean};
type ManagedRuntimeProposal = {proposal_id:string;expires_at:string;name:string;command:string;executable_path:string;arguments:string[];working_directory:string;profile:{name:string;model:string;runtime:string;kv_cache_placement:"gpu"|"host"};resource_estimates:{estimated_vram_mib:number;estimated_ram_mib:number;estimated_cpu_cores:number|null};kv_cache_estimate_mib:number;readiness_probe:{type:string;port:number}|null;limitations:string[]};
function ManagedRuntimePanel() {
  const [profiles,setProfiles]=useState<RuntimeProfile[]>([]);
  const [data,setData]=useState<ManagedRuntimeList|null>(null);
  const [name,setName]=useState("");
  const [profileId,setProfileId]=useState("");
  const [workingDirectory,setWorkingDirectory]=useState("");
   const [proposal,setProposal]=useState<ManagedRuntimeProposal|null>(null);
  const [modelIds,setModelIds]=useState<Record<string,ManagedRuntimeModelIds>>({});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const refresh=useCallback(async()=>{
    try {
      const [managed,saved]=await Promise.all([
        api<ManagedRuntimeList>("/hardware/managed-runtimes"),
        api<RuntimeProfile[]>("/hardware/profiles"),
      ]);
      setData(managed);setProfiles(saved);
      if(!profileId&&saved.length)setProfileId(saved[0].id);
      setError("");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
  },[profileId]);
  useEffect(()=>{void refresh();const id=window.setInterval(()=>void refresh(),5000);return()=>window.clearInterval(id);},[refresh]);
  async function propose(event:FormEvent) {
    event.preventDefault();
    if(busy)return;
    const selectedProfile=profiles.find(item=>item.id===profileId);
    if(!selectedProfile?.executable_path){setError("Configure an approved executable and exact arguments in the selected runtime profile first.");return;}
    setBusy(true);setError("");setProposal(null);
    try {
      const result=await api<ManagedRuntimeProposal>("/hardware/managed-runtimes/proposals",json({
        name,working_directory:workingDirectory,profile_id:profileId,
      }));
      setProposal(result);
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function confirmProposal(approved:boolean) {
    if(!proposal||busy)return;
    if(approved&&!window.confirm(
      "Start this Evo-managed runtime?\n\n"+proposal.name+" · "+proposal.command+
      "\nVRAM estimate: "+mib(proposal.resource_estimates.estimated_vram_mib)+
      "\nRAM estimate: "+mib(proposal.resource_estimates.estimated_ram_mib)+
      "\nExecutable: "+proposal.executable_path+"\nArguments: "+(proposal.arguments.length?proposal.arguments.join(" · "):"(none)")+
      (proposal.readiness_probe?"\nReadiness: HTTP GET http://127.0.0.1:"+proposal.readiness_probe.port+"/health (60-second deadline)":"\nReadiness: not configured; process survival only")+
      "\n\nEvo will create and own a dedicated process group. The workload cannot create a new session/process group. It will not attach to an existing server."
    ))return;
    setBusy(true);setError("");
    try {
      await api("/hardware/managed-runtimes/confirm",json({proposal_id:proposal.proposal_id,approved}));
      setProposal(null);await refresh();
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function discoverModelIds(runtime:ManagedRuntimeRecord) {
    const reservation=data?.resource_reservations.find(item=>item.runtime_id===runtime.id);
    const sourceProfileId=reservation?.source_profile_id;
    if(!sourceProfileId||runtime.status!=="running"||runtime.readiness_status!=="ready")return;
    setBusy(true);setError("");
    try{
      const result=await api<ManagedRuntimeModelIds>(
        "/hardware/managed-runtimes/"+encodeURIComponent(runtime.id)+"/models?profile_id="+encodeURIComponent(sourceProfileId)
      );
      setModelIds(current=>({...current,[runtime.id]:result}));
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function stopRuntime(runtime:ManagedRuntimeRecord) {
    if(!window.confirm("Stop Evo-managed runtime '"+runtime.name+"' and its verified process group?"))return;
    setBusy(true);setError("");
    try {await api("/hardware/managed-runtimes/"+encodeURIComponent(runtime.id)+"/stop",json({}));await refresh();}
    catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function recover() {
    setBusy(true);setError("");
    try {await api("/hardware/managed-runtimes/recover",json({}));await refresh();}
    catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  const reservations=new Map<string, ManagedRuntimeList["resource_reservations"][number]>((data?.resource_reservations||[]).map(item=>[item.runtime_id,item] as const));
  const selectedProfile=profiles.find(item=>item.id===profileId);
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Evo-managed inference runtimes</h2><p>Launch, monitor, and stop only processes created and owned by Evo.</p></div><span className="run-status">EXPLICIT APPROVAL</span></div>
    <p className="policy-copy">This is separate from the active provider endpoint above. Externally started servers remain read-only and are never adopted or stopped here. A launch proposal does not start anything; confirmation rechecks resource admission using fresh telemetry.</p>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    <form className="scheduler-form" onSubmit={propose}>
      <label>Runtime name<input value={name} onChange={e=>setName(e.target.value)} maxLength={120} required placeholder="e.g. Local Qwen server"/></label>
      <label>Resource profile<select value={profileId} onChange={e=>setProfileId(e.target.value)} required><option value="">Select a saved profile</option>{profiles.map(item=><option key={item.id} value={item.id}>{item.name} · {item.model||"model unspecified"}</option>)}</select></label>
      <label>Working directory<input value={workingDirectory} onChange={e=>setWorkingDirectory(e.target.value)} required placeholder="/absolute/path/to/model-or-runtime"/></label>
      {selectedProfile&&<div className="budget-recommendation"><strong>Profile-bound launch policy</strong><small>Executable: {selectedProfile.executable_path||"Not configured"}</small><small>Exact arguments: {(selectedProfile.allowed_arguments||[]).length?(selectedProfile.allowed_arguments||[]).join(" · "):"(none)"}</small></div>}
      <small>The launch proposal uses only the executable and exact argument list saved in this profile. No caller-supplied executable or argument override is accepted.</small>
      <div className="inline-actions"><button className="quiet-button" type="submit" disabled={busy||!name.trim()||!profileId||!workingDirectory.trim()||!selectedProfile?.executable_path}>{busy?"Working…":"Review launch proposal"}</button><button className="quiet-button" type="button" disabled={busy} onClick={()=>void recover()}>Check recovery state</button><button className="quiet-button" type="button" disabled={busy} onClick={()=>void refresh()}>Refresh</button></div>
    </form>
    {proposal&&<div className="budget-recommendation">
      <strong>Review before starting: {proposal.name}</strong>
      <span>{proposal.profile.name} · {proposal.profile.model} · {proposal.command}</span>
      <span>VRAM reservation: {mib(proposal.resource_estimates.estimated_vram_mib)} · RAM reservation: {mib(proposal.resource_estimates.estimated_ram_mib)} · KV cache: {mib(proposal.kv_cache_estimate_mib)}</span>
      <small>Executable: {proposal.executable_path}</small>
      <small>Exact arguments: {proposal.arguments.length?proposal.arguments.join(" · "):"(none)"}</small>
      <small>Readiness: {proposal.readiness_probe?"Loopback /health on port "+proposal.readiness_probe.port+" · bounded 60-second startup deadline":"Not configured · process survival only"}</small>
      <small>Working directory: {proposal.working_directory}</small>
      <small>Proposal expires {new Date(proposal.expires_at).toLocaleTimeString()}. Fresh resource admission is checked again on confirmation.</small>
      {proposal.limitations.map((item,index)=><small key={index}>{item}</small>)}
      <div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void confirmProposal(true)}>Approve and start</button><button className="quiet-button danger" disabled={busy} onClick={()=>void confirmProposal(false)}>Decline</button></div>
    </div>}
    <div className="scheduler-jobs">{(data?.items||[]).map(runtime=>{
      const reservation=reservations.get(runtime.id);
      return <article className="scheduler-job" key={runtime.id}>
        <div className="record-top"><span className={"run-status "+runtime.status}>{runtime.status.replaceAll("_"," ")}</span><span>{runtime.command}</span><span>Updated {new Date(runtime.updated_at).toLocaleTimeString()}</span></div>
        <small>Application readiness: {runtime.readiness_status==="ready"?"Ready (startup probe passed)":runtime.readiness_status==="checking"?"Checking startup health":runtime.readiness_status==="failed"?"Startup probe failed": "Not configured · process survival only"}{runtime.readiness_checked_at?" · checked "+new Date(runtime.readiness_checked_at).toLocaleTimeString():""}</small>
        <strong>{runtime.name}</strong>
        {reservation&&<small>Durable reservation · VRAM {mib(reservation.estimated_vram_mib)} · RAM {mib(reservation.estimated_ram_mib)} · CPU {reservation.estimated_cpu_cores==null?"not budgeted":reservation.estimated_cpu_cores+" cores"}</small>}
        {runtime.resource_measurements&&runtime.resource_measurements.sample_count!=null&&runtime.resource_measurements.sample_count>0&&<div className="budget-recommendation">
          <strong>Observed resource summary</strong>
          <small>{runtime.resource_measurements.sample_count} samples · {runtime.resource_measurements.sampling_quality||"quality unknown"} · {runtime.resource_measurements.first_sampled_at?new Date(runtime.resource_measurements.first_sampled_at).toLocaleString():"start unknown"} to {runtime.resource_measurements.last_sampled_at?new Date(runtime.resource_measurements.last_sampled_at).toLocaleString():"end unknown"}</small>
          <small>Host-wide peaks (not attributable to this runtime): GPU VRAM {runtime.resource_measurements.peaks?.gpu_memory_used_mib==null?"unknown":mib(runtime.resource_measurements.peaks.gpu_memory_used_mib)} · RAM {runtime.resource_measurements.peaks?.ram_used_mib==null?"unknown":mib(runtime.resource_measurements.peaks.ram_used_mib)} · GPU {runtime.resource_measurements.peaks?.gpu_utilization_percent==null?"unknown":fmt(runtime.resource_measurements.peaks.gpu_utilization_percent,1)+"%"} · CPU {runtime.resource_measurements.peaks?.cpu_utilization_percent==null?"unknown":fmt(runtime.resource_measurements.peaks.cpu_utilization_percent,1)+"%"}</small>
          <small>Owned-process GPU memory peak: {runtime.resource_measurements.gpu_process_attribution?.peak_memory_used_mib==null?"unknown":mib(runtime.resource_measurements.gpu_process_attribution.peak_memory_used_mib)} ({runtime.resource_measurements.gpu_process_attribution?.sample_count??0} attributed samples)</small>
          <small>Owned-process RSS peak: {runtime.resource_measurements.process_memory_attribution?.peak_memory_used_mib==null?"unknown":mib(runtime.resource_measurements.process_memory_attribution.peak_memory_used_mib)} · CPU peak: {runtime.resource_measurements.process_cpu_attribution?.peak_core_equivalents==null?"unknown":fmt(runtime.resource_measurements.process_cpu_attribution.peak_core_equivalents,2)+" core-equivalents"}</small>
          <small>Attribution is limited to verified Evo-owned process-group members. Host-wide peaks include other workloads; RSS can double-count shared pages. Missing or incomplete samples remain unknown.</small>
          {(runtime.resource_measurements.limitations||[]).map((item,index)=><small key={index}>{item}</small>)}
        </div>}
        {runtime.error&&<p className="failed-note">{runtime.error}</p>}
        {runtime.status==="running"&&runtime.readiness_status==="ready"&&reservation?.source_profile_id&&<div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void discoverModelIds(runtime)}>Discover model API IDs</button></div>}
        {modelIds[runtime.id]&&<div className="budget-recommendation">
          <strong>Model IDs reported by this local runtime</strong>
          <small>Read-only result from {modelIds[runtime.id].endpoint}. These identifiers were returned by the endpoint, not inferred. The saved profile and runtime configuration are not changed by this probe; the health check may refresh lifecycle status.</small>
          {modelIds[runtime.id].model_ids.map(id=><code key={id}>{id}</code>)}
          <small>Use the exact identifier in the matching runtime profile's Model/API ID field before saving. Discovery does not change the profile.</small>
        </div>}
        {["running","recovery_required","stopping","starting"].includes(runtime.status)&&<div className="inline-actions"><button className="quiet-button danger" disabled={busy} onClick={()=>void stopRuntime(runtime)}>Stop owned runtime</button></div>}
      </article>;
    })}{!data?.items.length&&<div className="empty-state">No Evo-managed inference runtimes. External processes are not listed as managed or controllable here.</div>}</div>
    <small>Reservations remain held while a runtime is starting, running, stopping, or requires recovery. Evo releases capacity only after verifying that the managed process group is empty. Readiness is an opt-in startup check; it is not a continuous application-health guarantee.</small>
  </section>;
}


type ModelAcquisitionJob = {
  id:string; status:string; manifest_sha256:string; destination:string; progress_bytes:number; total_bytes:number; current_artifact:string|null; cancel_requested:boolean;
  manifest:{repository:string;revision:string;quantization:string;total_size_bytes:number;artifact_count:number;artifacts:Array<{path:string;size_bytes:number;sha256:string}>};
  result?:{destination?:string;artifact_count?:number;total_size_bytes?:number}|null;
  error?:string|null;
};
type ModelDiscoveryReport = {
  generated_at:string; repositories:Array<{repository:string;revision:string|null;status:string;error?:string}>;
  quantization_sets:Array<{repository:string;quantization:string;total_size_bytes:number;disk_assessment:string;set_completeness:string;shard_count:number}>;
  backend_catalog:Array<{repository:string;status:string;releases:Array<{tag:string;name:string;published_at:string|null;assets:Array<{name:string;size_bytes:number|null;digest:string|null}>}>}>;
  backends:Array<{path:string;sha256:string|null;hash_status:string;size_bytes:number;capabilities?:Record<string,{status:string}>}>;
};
const bytesLabel=(value:number|null|undefined)=>value==null?"Unknown":value>=1024**3?(value/1024**3).toFixed(2)+" GiB":(value/1024**2).toFixed(0)+" MiB";
// F3: stage-honesty labeling for acquisition. Only the states the job API
// actually reports are mapped (previewed / acquiring / completed / failed /
// cancelled / interrupted); downstream configure-activate-validate are NOT
// part of this workflow and are stated as such rather than implied.
type AcqStageState = "done" | "active" | "pending" | "failed" | "cancelled" | "interrupted";
function acquisitionStages(job:ModelAcquisitionJob):Array<{id:string;label:string;hint:string;state:AcqStageState}>{
  const s=job.status;
  const approved=s!=="previewed";
  const download:AcqStageState=s==="acquiring"?"active":s==="completed"?"done":s==="failed"?"failed":s==="cancelled"?"cancelled":s==="interrupted"?"interrupted":"pending";
  return [
    {id:"preview",label:"Preview",hint:"Pinned manifest stored; nothing downloaded and the destination is not created",state:"done"},
    {id:"approve",label:"Approval",hint:approved?"You authorized this exact manifest and destination":"You authorize the exact manifest and destination",state:approved?"done":"active"},
    {id:"download",label:"Download & verify",hint:"Transfer runs; each artifact is SHA-256 verified",state:download},
    {id:"verified",label:"Verified at destination",hint:"Files verified on disk; activation is a separate workflow",state:s==="completed"?"done":"pending"},
  ];
}
function AcquisitionStageTrack({job}:{job:ModelAcquisitionJob}){
  const stages=acquisitionStages(job);
  const nodes:Array<ReactElement>=[];
  stages.forEach((stage,i)=>{
    if(i>0)nodes.push(<span className="acq-connector" key={"c"+i} aria-hidden="true">→</span>);
    nodes.push(<span className={"acq-stage "+stage.state} key={stage.id} title={stage.hint}>
      <span className="acq-stage-dot" aria-hidden="true">{stage.state==="done"?"✓":stage.state==="active"?"●":"○"}</span>
      <strong>{stage.label}</strong>
    </span>);
  });
  return <div className="acq-stages">
    <div className="acq-stage-track" aria-label="Acquisition workflow stages">{nodes}</div>
    <p className="policy-note">API workflow status: <code>{job.status}</code>. Configuring a model, activating a runtime, and validating it are separate workflows — acquisition verifies files at the destination and stops; it never activates or launches the model.</p>
  </div>;
}
function ModelAcquisitionPanel() {
  const [destination,setDestination]=useState("/mnt/evo-ssd/evo/models");
  const [quantization,setQuantization]=useState("Q4_K_M");
  const [report,setReport]=useState<ModelDiscoveryReport|null>(null);
  const [job,setJob]=useState<ModelAcquisitionJob|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");

  const refresh=useCallback(async()=>{
    setBusy(true);setError("");setNotice("");
    try { setReport(await api<ModelDiscoveryReport>("/hardware/model-discovery?destination="+encodeURIComponent(destination))); }
    catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  },[destination]);
  useEffect(()=>{void refresh();},[refresh]);
  useEffect(()=>{
    if(!job||job.status!=="acquiring")return;
    const id=window.setInterval(()=>{
      void api<ModelAcquisitionJob>("/hardware/model-acquisitions/"+encodeURIComponent(job.id))
        .then(setJob).catch(e=>setError(e instanceof Error?e.message:String(e)));
    },1000);
    return()=>window.clearInterval(id);
  },[job?.id,job?.status]);
  async function cancel() {
    if(!job)return;
    setBusy(true);setError("");
    try {
      const result=await api<ModelAcquisitionJob>("/hardware/model-acquisitions/"+encodeURIComponent(job.id)+"/cancel",json({}));
      setJob(result);setNotice("Cancellation requested. Evo will stop at a safe transfer boundary and retain resumable partial files.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function preview() {
    setBusy(true);setError("");setNotice("");setJob(null);
    try {
      const result=await api<ModelAcquisitionJob>("/hardware/model-acquisitions/preview",json({destination,quantization}));
      setJob(result);setNotice("Preview stored. No model files have been downloaded and the destination has not been created.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function approve() {
    if(!job)return;
    const message=[
      "Approve downloading and verifying the model artifacts?",
      "Repository: "+job.manifest.repository,"Revision: "+job.manifest.revision,
      "Quantization: "+job.manifest.quantization,"Size: "+bytesLabel(job.manifest.total_size_bytes),
      "Destination: "+job.destination,"Manifest SHA-256: "+job.manifest_sha256,
      "This does not activate or launch the model."
    ].join("\n");
    if(!window.confirm(message))return;
    setBusy(true);setError("");setNotice("Acquisition request submitted. The transfer is running; this request may take some time.");
    try {
      const result=await api<ModelAcquisitionJob>("/hardware/model-acquisitions/"+encodeURIComponent(job.id)+"/approve",json({
        approved:true,manifest_sha256:job.manifest_sha256,destination:job.destination
      }));
      setJob(result);setNotice("Acquisition workflow returned status: "+result.status+". Model activation was not performed.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Qwen4 model acquisition</h2><p>Discover pinned artifacts, review the exact manifest, then explicitly authorize download. Acquisition never activates a model.</p></div><span className="workspace-count">APPROVAL GATED</span></div>
    <div className="runtime-details">
      <label>Model destination<input aria-label="Model destination" value={destination} onChange={e=>setDestination(e.target.value)} disabled={busy}/></label>
      <label>Quantization<select aria-label="Model quantization" value={quantization} onChange={e=>setQuantization(e.target.value)} disabled={busy}><option value="Q4_K_M">Q4_K_M</option><option value="Q3_K_M">Q3_K_M</option><option value="Q5_K_M">Q5_K_M</option><option value="Q4_0">Q4_0</option></select></label>
    </div>
    <div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void refresh()}>{busy?"Working…":"Refresh discovery"}</button><button className="quiet-button" disabled={busy||!destination.trim()} onClick={()=>void preview()}>Prepare acquisition preview</button></div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {notice&&<div className="policy-note" role="status">{notice}</div>}
    {report&&<details className="workflow-details">
      <summary>Discovery evidence <span>Repositories, local backends, and upstream release metadata</span></summary>
      <div className="runtime-details">
        <div><small>MODEL REPOSITORIES</small><strong>{report.repositories.map(x=>x.repository+": "+x.status).join(" · ")||"No repository results"}</strong></div>
        <div><small>LOCAL BACKEND CANDIDATES</small><strong>{report.backends.length?report.backends.map(x=>x.path.split("/").slice(-1)[0]+" ("+(x.sha256?"SHA-256 recorded":"hash unavailable")+")").join(" · "):"No candidate found"}</strong></div>
      </div>
      <div className="process-table">
        <div className="process-row process-header"><span>Backend release</span><span>Assets</span><span>Evidence</span></div>
        {report.backend_catalog.flatMap(c=>c.releases.slice(0,5).map(r=><div className="process-row" key={c.repository+":"+r.tag}><strong>{r.name||r.tag}</strong><span>{r.assets.length} · {r.assets.filter(a=>a.digest).length} with SHA-256</span><span>Upstream metadata only</span></div>))}
        {report.backend_catalog.every(c=>c.releases.length===0)&&<div className="empty-state">Backend release metadata is unavailable. Local compatibility remains unproven.</div>}
      </div>
    </details>}
    {job&&<div className="policy-note">
      <AcquisitionStageTrack job={job}/>
      <p>{job.manifest.repository} · {job.manifest.revision} · {job.manifest.quantization}</p>
      <p>{job.manifest.artifact_count} artifacts · {bytesLabel(job.manifest.total_size_bytes)} · destination {job.destination}</p>
      <p>Manifest SHA-256: <code>{job.manifest_sha256}</code></p>
      {job.error&&<div className="workspace-error" role="alert">{job.error}</div>}
      <details className="workflow-details">
        <summary>Review artifact manifest <span>{job.manifest.artifact_count} files · {bytesLabel(job.manifest.total_size_bytes)} · SHA-256 per artifact</span></summary>
        <div className="process-table"><div className="process-row process-header"><span>Artifact</span><span>Size</span><span>SHA-256</span></div>
          {job.manifest.artifacts.map(a=><div className="process-row" key={a.path}><strong>{a.path}</strong><span>{bytesLabel(a.size_bytes)}</span><code>{a.sha256.slice(0,16)}…</code></div>)}
        </div>
      </details>
      {job.status==="acquiring"&&<><p>Progress: {job.total_bytes>0?Math.min(100,job.progress_bytes/job.total_bytes*100).toFixed(1):"0.0"}% · {bytesLabel(job.progress_bytes)} of {bytesLabel(job.total_bytes)}</p><p>Current artifact: {job.current_artifact||"Preparing transfer"}{job.cancel_requested?" · cancellation requested":""}</p><div className="inline-actions"><button className="quiet-button" disabled={busy||job.cancel_requested} onClick={()=>void cancel()}>Cancel download</button></div></>}
      {["previewed","failed","interrupted","cancelled"].includes(job.status)&&<div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void approve()}>{job.status==="previewed"?"Approve download and verify":"Retry with approval"}</button></div>}
    </div>}
    <p className="policy-note">Backend releases shown here are discovery candidates, not installable compatibility decisions. Release assets without a verified digest are not treated as trusted binaries. Transfer progress is recorded per artifact and cooperative cancellation preserves resumable partial files.</p>
  </section>;
}


type BackendReleaseCatalog = {catalog:Array<{repository:string;status:string;releases:Array<{tag:string;name:string;release_url:string;published_at:string|null;assets:Array<{name:string;size_bytes:number|null;digest:string|null;download_url:string|null}>}>}>};
type InstalledBackend = {id:string;status:string;manifest:{repository:string;tag:string;asset_name:string;integrity_mode:string};manifest_sha256:string;result:{executable_path:string;archive_sha256:string;publisher_digest:string|null;runtime_activated:boolean}|null;updated_at:string};
type BackendInstallJob = {id:string;status:string;manifest_sha256:string;manifest:{repository:string;tag:string;asset_name:string;size_bytes:number;publisher_digest:string|null;integrity_mode:string;destination:string;destination_root:string};result?:{executable_path?:string;archive_sha256?:string;integrity_mode?:string;runtime_activated?:boolean}|null;error?:string|null;progress_bytes:number;total_bytes:number;current_stage:string;cancel_requested:boolean};
function BackendInstallPanel() {
  const [catalog,setCatalog]=useState<BackendReleaseCatalog|null>(null);
  const [installed,setInstalled]=useState<InstalledBackend[]>([]);
  const [releaseKey,setReleaseKey]=useState("");
  const [assetName,setAssetName]=useState("");
  const [job,setJob]=useState<BackendInstallJob|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [capabilityEvidence,setCapabilityEvidence]=useState<Record<string,{status:string;version_text:string;capabilities:Record<string,boolean>;dependency_status:string;limitations:string[]}>>({});
  const releases=(catalog?.catalog||[]).flatMap(c=>c.releases.map(r=>({...r,repository:c.repository})));
  const selected=releases.find(r=>r.repository+":"+r.tag===releaseKey);
  const assets=selected?.assets.filter(a=>a.download_url&&a.size_bytes&&a.name.toLowerCase().match(/\.(tar\.gz|tar\.xz|tgz|zip)$/))||[];
  const refresh=useCallback(async()=>{
    setBusy(true);setError("");setNotice("");
    try {
      const [result,inventory]=await Promise.all([
        api<BackendReleaseCatalog>("/hardware/backend-releases"),
        api<{items:InstalledBackend[]}>("/hardware/backend-installations")
      ]);
      setCatalog(result);setInstalled(inventory.items);
      const first=(result.catalog||[]).flatMap(c=>c.releases.map(r=>({...r,repository:c.repository})))[0];
      if(first){setReleaseKey(first.repository+":"+first.tag);setAssetName("");}
    } catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  },[]);
  useEffect(()=>{void refresh();},[refresh]);
  useEffect(()=>{
    if(!job||job.status!=="installing")return;
    const id=window.setInterval(()=>{
      void api<BackendInstallJob>("/hardware/backend-installations/"+encodeURIComponent(job.id))
        .then(value=>{setJob(value);if(value.status==="completed")void refresh();})
        .catch(e=>setError(e instanceof Error?e.message:String(e)));
    },1000);
    return()=>window.clearInterval(id);
  },[job?.id,job?.status,refresh]);
  async function preview(){
    if(!selected||!assetName)return;
    setBusy(true);setError("");setNotice("");setJob(null);
    try{
      const result=await api<BackendInstallJob>("/hardware/backend-installations/preview",json({
        repository:selected.repository,tag:selected.tag,asset_name:assetName
      }));
      setJob(result);setNotice("Backend preview stored. No release asset has been downloaded.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function cancel(){
    if(!job||job.status!=="installing"||job.cancel_requested)return;
    if(!window.confirm("Request cancellation of this backend download/install? The worker will stop at the next safe boundary."))return;
    setBusy(true);setError("");
    try{
      const result=await api<BackendInstallJob>("/hardware/backend-installations/"+encodeURIComponent(job.id)+"/cancel",{method:"POST"});
      setJob(result);setNotice("Backend installation cancellation requested.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function approve(){
    if(!job)return;
    const m=job.manifest;
    const message=[
      "Approve backend download and side-by-side installation?",
      "Release: "+m.repository+" @ "+m.tag,
      "Asset: "+m.asset_name,"Size: "+bytesLabel(m.size_bytes),
      "Integrity: "+m.integrity_mode,"Install path: "+m.destination,
      "No existing backend will be overwritten. The binary will not be executed and no runtime profile will be changed."
    ].join("\n");
    if(!window.confirm(message))return;
    setBusy(true);setError("");setNotice("Backend installation request submitted.");
    try{
      const result=await api<BackendInstallJob>("/hardware/backend-installations/"+encodeURIComponent(job.id)+"/approve",json({
        approved:true,manifest_sha256:job.manifest_sha256
      }));
      setJob(result);setNotice("Backend installation status: "+result.status+". It has not been activated.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function probeBackend(item:InstalledBackend){
    if(!window.confirm("Approve executing this exact integrity-verified backend installation with --version and --help?\\n\\n"+item.manifest.repository+" @ "+item.manifest.tag+"\\n"+(item.result?.executable_path||"Executable path unavailable")+"\\n\\nEvo will record the observed flags and whether the dynamic loader resolves dependencies for these invocations. This is not a model compatibility test."))return;
    setBusy(true);setError("");setNotice("");
    try{
      const result=await api<{status:string;version_text:string;capabilities:Record<string,boolean>;dependency_status:string;limitations:string[]}>(
        "/hardware/backend-installations/"+encodeURIComponent(item.id)+"/capability-probe",
        json({approved:true})
      );
      setCapabilityEvidence(current=>({...current,[item.id]:result}));
      setNotice("Backend capability probe recorded. This does not prove Qwen4 compatibility or CUDA execution.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Backend discovery and installation</h2><p>Curated llama.cpp releases can be installed side-by-side. Evo never overwrites an existing backend or activates an installation automatically.</p></div><span className="workspace-count">VERSIONED INSTALLS</span></div>
    <div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void refresh()}>{busy?"Working…":"Refresh release catalog"}</button></div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {notice&&<div className="policy-note" role="status">{notice}</div>}
    <section className="workspace-panel">
      <div className="panel-toolbar"><div><h3>Installed Evo-managed backends</h3><p>Verified side-by-side installations. Listing a backend does not execute or activate it.</p></div><span className="workspace-count">{installed.length} installed</span></div>
      {installed.length?<details className="workflow-details">
        <summary>Installed backend details <span>{installed.length} side-by-side installations · none activated automatically</span></summary>
        <div className="process-table">
          <div className="process-row process-header"><span>Release</span><span>Integrity</span><span>Executable</span></div>
          {installed.map(item=><div className="process-row" key={item.id}><strong>{item.manifest.repository} · {item.manifest.tag}<small>{item.result?.executable_path||"Path unavailable"}</small><button className="quiet-button" disabled={busy||!item.result?.executable_path} onClick={()=>void probeBackend(item)}>Approve capability probe</button></strong><span>{item.manifest.integrity_mode}</span><div>{capabilityEvidence[item.id]?<><strong>Probe: {capabilityEvidence[item.id].status} · dependencies: {capabilityEvidence[item.id].dependency_status}</strong><small>{Object.entries(capabilityEvidence[item.id].capabilities).filter(([,supported])=>supported).map(([flag])=>flag.replaceAll("_"," ")).join(" · ")||"No known flags observed"}</small></>:<span>Not probed</span>}</div></div>)}
        </div>
      </details>:<div className="empty-state">No completed Evo-managed backend installations are recorded.</div>}
    </section>
    {catalog&&<div className="runtime-details">
      <label>Release<select aria-label="Backend release" value={releaseKey} disabled={busy} onChange={e=>{setReleaseKey(e.target.value);setAssetName("");setJob(null);}}>
        {releases.map(r=><option key={r.repository+":"+r.tag} value={r.repository+":"+r.tag}>{r.repository} · {r.tag}</option>)}
      </select></label>
      <label>Linux archive<select aria-label="Backend archive" value={assetName} disabled={busy||!assets.length} onChange={e=>setAssetName(e.target.value)}>
        <option value="">Select a release archive…</option>
        {assets.map(a=><option key={a.name} value={a.name}>{a.name} · {bytesLabel(a.size_bytes)} · {a.digest?"publisher digest":"no publisher digest"}</option>)}
      </select></label>
    </div>}
    {selected&&<details className="workflow-details">
      <summary>Release information <span>{selected.name} · {selected.published_at||"Publication date unavailable"}</span></summary>
      <div className="policy-note">
        <p>Upstream release page: <a href={selected.release_url} target="_blank" rel="noreferrer">{selected.release_url}</a></p>
        {assets.length===0&&<p>No supported Linux archive with a known size is available for this release.</p>}
      </div>
    </details>}
    <div className="inline-actions"><button className="quiet-button" disabled={busy||!selected||!assetName} onClick={()=>void preview()}>Prepare backend installation</button></div>
    {job&&<div className="policy-note">
      <strong>Backend preview · {job.status}</strong>
      <p>{job.manifest.repository} · {job.manifest.tag} · {job.manifest.asset_name}</p>
      <p>{bytesLabel(job.manifest.size_bytes)} · {job.manifest.integrity_mode}</p>
      <p>Install destination: <code>{job.manifest.destination}</code></p>
      <p>Manifest SHA-256: <code>{job.manifest_sha256}</code></p>
      {job.manifest.publisher_digest===null&&<p className="workspace-error">The upstream release does not publish a SHA-256 digest. Evo will calculate a local archive hash over HTTPS, but this is not publisher-authenticated integrity evidence.</p>}
      {job.status==="previewed"&&<div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void approve()}>Approve side-by-side installation</button></div>}
      {job.status==="completed"&&<p>Installed executable: <code>{job.result?.executable_path||"Path not reported"}</code>. Runtime activation was not performed.</p>}
      {job.status==="installing"&&<>
        <p>Stage: {job.current_stage} · Downloaded: {bytesLabel(job.progress_bytes)} / {bytesLabel(job.total_bytes)}</p>
        <progress max={Math.max(1,job.total_bytes)} value={Math.min(job.progress_bytes,job.total_bytes)} />
        {job.cancel_requested?<p>Cancellation requested. Evo will stop at the next safe download or extraction boundary.</p>:<button className="quiet-button" disabled={busy} onClick={()=>void cancel()}>Request cancellation</button>}
      </>}
      {job.status!=="previewed"&&job.status!=="completed"&&<p>Installation status: {job.status}</p>}
    </div>}
    <p className="policy-note">Installation is limited to Linux x86-64 llama-server archives. Archives containing links, special files, unsafe paths, or an unexpected executable are rejected. Progress reports downloaded archive bytes; extraction is separately staged and cancellable at safe boundaries.</p>
  </section>;
}


type DeploymentPlan = {
  target:{model_repository:string;gguf_repository:string;model_revision:string|null;quantization:string;artifact_status:string};
  backend_assessments:Array<{path:string|null;classification:string;runtime_compatibility:string;limitation:string}>;
  resource_snapshot:{gpu_name:string|null;gpu_memory_free_mib:number|null;ram_available_bytes:number|null;destination_free_bytes:number|null;evidence:string};
  fit_assessment:{resident_vram:string;resident_host_ram:string;ple_placement:string;expert_placement:string;kv_cache_capacity:string;usable_context:string;throughput:string;stability:string;reason:string};
  proposal:{status:string;values_not_selected_reason:string};
  required_evidence_before_execution:string[];unknowns:string[];
};
function DeploymentPlanPanel() {
  const [quantization,setQuantization]=useState("Q4_K_M");
  const [plan,setPlan]=useState<DeploymentPlan|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function refresh() {
    setBusy(true);setError("");
    try {setPlan(await api<DeploymentPlan>("/hardware/model-deployment-plan?quantization="+encodeURIComponent(quantization)));}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Qwen4 deployment assessment</h2><p>Evidence-graded planning only. Unknown memory placement, context, and performance remain unknown until measured.</p></div><span className="workspace-count">READ ONLY</span></div>
    <div className="inline-actions"><label>Target quantization<select value={quantization} disabled={busy} onChange={e=>{setQuantization(e.target.value);setPlan(null);}}><option>Q4_K_M</option><option>Q3_K_M</option><option>Q5_K_M</option><option>Q4_0</option></select></label><button className="quiet-button" disabled={busy} onClick={()=>void refresh()}>{busy?"Assessing…":"Build deployment assessment"}</button></div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {plan&&<>
      <div className="runtime-details">
        <div><small>ARTIFACT STATUS</small><strong>{plan.target.artifact_status}</strong></div>
        <div><small>PLANNING DECISION</small><strong>{plan.proposal.status}</strong></div>
        <div><small>GPU FREE AT SNAPSHOT</small><strong>{bytesLabel(plan.resource_snapshot.gpu_memory_free_mib==null?null:plan.resource_snapshot.gpu_memory_free_mib*1024*1024)}</strong></div>
        <div><small>RAM AVAILABLE</small><strong>{bytesLabel(plan.resource_snapshot.ram_available_bytes)}</strong></div>
      </div>
      <div className="process-table"><div className="process-row process-header"><span>Backend candidate</span><span>Classification</span><span>Runtime proof</span></div>
        {plan.backend_assessments.map((b,i)=><div className="process-row" key={(b.path||"unknown")+i}><strong>{b.path||"Path unknown"}</strong><span>{b.classification}</span><span>{b.runtime_compatibility}</span></div>)}
        {!plan.backend_assessments.length&&<div className="empty-state">No backend candidates were identified.</div>}
      </div>
      <div className="runtime-details">{Object.entries(plan.fit_assessment).filter(([key])=>key!=="reason").map(([key,value])=><div key={key}><small>{key.replaceAll("_"," ").toUpperCase()}</small><strong>{String(value)}</strong></div>)}</div>
      <p className="policy-note">{plan.fit_assessment.reason}</p>
      <p className="policy-note">{plan.proposal.values_not_selected_reason}</p>
      <div><strong>Evidence required before execution</strong><ul>{plan.required_evidence_before_execution.map((item,i)=><li key={i}>{item}</li>)}</ul></div>
      <div><strong>Unresolved unknowns</strong><ul>{plan.unknowns.map((item,i)=><li key={i}>{item}</li>)}</ul></div>
    </>}
  </section>;
}

type BenchmarkProfile = {id:string;name:string;model:string;profile_fingerprint:string;updated_at:string};
type ManagedRuntimeOverview = {items:Array<{id:string;name:string;status:string;readiness_status:string}>;resource_reservations:Array<{runtime_id:string;source_profile_id:string|null;status:string}>};
type RuntimeBenchmarkResult = {status:string;runtime_id:string;profile_id:string;deployment_profile_id:string;experiment_ids:number[];measurements:Array<{experiment_id:number;status:string;finish_reason?:string|null;elapsed_seconds?:number|null;time_to_first_token_seconds?:number|null;prompt_tokens?:number|null;completion_tokens?:number|null;tokens_per_second?:number|null;peak_system_vram_mib?:number|null;peak_system_ram_mib?:number|null;peak_owned_process_gpu_mib?:number|null;peak_owned_process_pss_mib?:number|null;error?:string}>;resource_sample_scope:string;note:string};
type RuntimeContextSweepResult = {run_id:string;status:string;runtime_id:string;profile_id:string;deployment_profile_id:string;experiment_ids:number[];approved_prompt_char_targets:number[];maximum_requests:number;actual_prompt_token_counts:Array<number|null>;runtime_configuration_modified:boolean;runtime_process_control_used:boolean;profile_modified:boolean;measurements:Array<{experiment_id:number;prompt_char_target:number;repetition:number;status:string;prompt_tokens?:number|null;tokens_per_second?:number|null;time_to_first_token_seconds?:number|null;peak_system_vram_mib?:number|null;peak_owned_process_gpu_mib?:number|null;error?:string}>;note:string};
type DeploymentProfileSummary = {id:string;source_profile_id:string;runtime_id:string;model_api_id:string;status:string;created_at:string};
function RuntimeBenchmarkPanel() {
  const [profiles,setProfiles]=useState<BenchmarkProfile[]>([]);
  const [snapshots,setSnapshots]=useState<DeploymentProfileSummary[]>([]);
  const [runtimes,setRuntimes]=useState<ManagedRuntimeOverview|null>(null);
  const [profileId,setProfileId]=useState("");
  const [runtimeId,setRuntimeId]=useState("");
  const [prompt,setPrompt]=useState("Reply with exactly: EVO BENCHMARK OK");
  const [repetitions,setRepetitions]=useState("1");
  const [maxTokens,setMaxTokens]=useState("128");
  const [result,setResult]=useState<RuntimeBenchmarkResult|null>(null);
  const [sweepTargets,setSweepTargets]=useState("512,2048,8192");
  const [sweepResult,setSweepResult]=useState<RuntimeContextSweepResult|null>(null);
  const [snapshotDetail,setSnapshotDetail]=useState<Record<string,unknown>|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const refresh=useCallback(async()=>{
    setBusy(true);setError("");
    try{
      const [p,r,d]=await Promise.all([
        api<BenchmarkProfile[]>("/hardware/profiles"),
        api<ManagedRuntimeOverview>("/hardware/managed-runtimes"),
        api<{items:DeploymentProfileSummary[]}>("/hardware/deployment-profiles")
      ]);
      setProfiles(p);setRuntimes(r);setSnapshots(d.items);
      const first=p[0];
      const chosen=profileId&&p.some(x=>x.id===profileId)?profileId:(first?.id||"");
      setProfileId(chosen);
      const reservation=r.resource_reservations.find(x=>x.source_profile_id===chosen&&x.status==="active");
      const active=r.items.find(x=>x.id===reservation?.runtime_id&&x.status==="running"&&x.readiness_status==="ready");
      setRuntimeId(active?.id||"");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  },[profileId]);
  useEffect(()=>{void refresh();},[]);
  const profile=profiles.find(x=>x.id===profileId);
  const eligible=(runtimes?.items||[]).filter(r=>{
    const reservation=runtimes?.resource_reservations.find(x=>x.runtime_id===r.id);
    return r.status==="running"&&r.readiness_status==="ready"&&reservation?.status==="active"&&reservation.source_profile_id===profileId;
  });
  async function inspectSnapshot(id:string) {
    setBusy(true);setError("");setSnapshotDetail(null);
    try {setSnapshotDetail(await api<Record<string,unknown>>("/hardware/deployment-profiles/"+encodeURIComponent(id)));}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function run(){
    if(!profile||!runtimeId||!prompt.trim())return;
    const message=[
      "Run an approved smoke benchmark against this Evo-managed runtime?",
      "Profile: "+profile.name+" · "+profile.model,
      "Runtime: "+runtimeId,
      "Repetitions: "+repetitions+" · maximum output tokens: "+maxTokens,
      "The prompt will be sent to the running model and host-wide plus verified owned-process resource telemetry will be saved in Evo Lab."
    ].join("\n");
    if(!window.confirm(message))return;
    setBusy(true);setError("");setResult(null);
    try{
      const value=await api<RuntimeBenchmarkResult>("/hardware/managed-runtimes/"+encodeURIComponent(runtimeId)+"/benchmark",json({
        profile_id:profile.id,profile_fingerprint:profile.profile_fingerprint,approved:true,
        prompt,repetitions:Number(repetitions),max_tokens:Number(maxTokens),temperature:0,timeout_seconds:120
      }));
      setResult(value);
      const saved=await api<{items:DeploymentProfileSummary[]}>("/hardware/deployment-profiles");
      setSnapshots(saved.items);
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  async function runContextSweep(){
    if(!profile||!runtimeId||!prompt.trim())return;
    const targets=sweepTargets.split(",").map(value=>Number(value.trim()));
    if(!targets.length||targets.length>4||targets.some(value=>!Number.isInteger(value)||value<256||value>20000)||targets.some((value,index)=>index>0&&value<=targets[index-1])){
      setError("Enter one to four ascending prompt character targets between 256 and 20000, separated by commas.");return;
    }
    if(!window.confirm("Run an approved context-pressure sweep against the already-running runtime?\\n\\nProfile: "+profile.name+" · "+profile.model+"\\nRuntime: "+runtimeId+"\\nPrompt character targets: "+targets.join(", ")+"\\n\\nEvo sends repeated versions of the prompt seed to the verified loopback runtime. It will not change the profile, runtime configuration, or process."))return;
    setBusy(true);setError("");setSweepResult(null);
    try{
      const value=await api<RuntimeContextSweepResult>("/hardware/managed-runtimes/"+encodeURIComponent(runtimeId)+"/context-sweep",json({
        profile_id:profile.id,profile_fingerprint:profile.profile_fingerprint,approved:true,
        prompt_seed:prompt,prompt_char_targets:targets,repetitions:1,max_tokens:64,timeout_seconds:90
      }));
      setSweepResult(value);
      const saved=await api<{items:DeploymentProfileSummary[]}>("/hardware/deployment-profiles");
      setSnapshots(saved.items);
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Managed runtime benchmark</h2><p>Run a small, explicitly approved inference check and record TTFT, generation throughput, and system resource samples in Evo Lab.</p></div><span className="workspace-count">EXPLICIT APPROVAL</span></div>
    <div className="runtime-details">
      <label>Runtime profile<select aria-label="Runtime profile" value={profileId} disabled={busy} onChange={e=>{setProfileId(e.target.value);setRuntimeId("");setResult(null);}}>{profiles.map(p=><option key={p.id} value={p.id}>{p.name} · {p.model}</option>)}</select></label>
      <label>Ready managed runtime<select aria-label="Ready managed runtime" value={runtimeId} disabled={busy||!eligible.length} onChange={e=>setRuntimeId(e.target.value)}><option value="">Select a ready runtime…</option>{eligible.map(r=><option key={r.id} value={r.id}>{r.name} · {r.id.slice(0,8)}</option>)}</select></label>
    </div>
    <label>Benchmark prompt<textarea aria-label="Benchmark prompt" value={prompt} onChange={e=>setPrompt(e.target.value)} rows={3} disabled={busy}/></label>
    <div className="runtime-details">
      <label>Repetitions<select aria-label="Benchmark repetitions" value={repetitions} onChange={e=>setRepetitions(e.target.value)} disabled={busy}><option value="1">1</option><option value="2">2</option><option value="3">3</option></select></label>
      <label>Maximum output tokens<select aria-label="Maximum output tokens" value={maxTokens} onChange={e=>setMaxTokens(e.target.value)} disabled={busy}><option value="128">128</option><option value="256">256</option><option value="512">512</option></select></label>
    </div>
    <div className="inline-actions"><button className="quiet-button" disabled={busy} onClick={()=>void refresh()}>{busy?"Working…":"Refresh runtime status"}</button><button className="quiet-button" disabled={busy||!profile||!runtimeId||!prompt.trim()} onClick={()=>void run()}>Approve and run benchmark</button></div>
    <div className="runtime-details">
      <label>Context-pressure prompt character targets<input aria-label="Context pressure targets" value={sweepTargets} onChange={e=>setSweepTargets(e.target.value)} disabled={busy}/></label>
      <div><small>1–4 ascending targets, 256–20,000 characters each. Actual prompt tokens are reported by the backend.</small></div>
    </div>
    <div className="inline-actions"><button className="quiet-button" disabled={busy||!profile||!runtimeId||!prompt.trim()} onClick={()=>void runContextSweep()}>Approve and run context sweep</button></div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {sweepResult&&<div className="policy-note">
      <strong>Context-pressure sweep · {sweepResult.status}</strong>
      <p>Evidence profile: <code>{sweepResult.deployment_profile_id}</code> · Experiments: {sweepResult.experiment_ids.join(", ")||"None"}</p>
      <p>Targets: {sweepResult.approved_prompt_char_targets.join(", ")} characters · backend-reported tokens: {sweepResult.actual_prompt_token_counts.map(value=>value==null?"unknown":value).join(", ")}</p>
      <div className="process-table"><div className="process-row process-header"><span>Load level</span><span>Prompt tokens</span><span>Generation</span></div>
        {sweepResult.measurements.map(item=><div className="process-row" key={item.experiment_id}><strong>{item.prompt_char_target} chars · {item.status}</strong><span>{item.prompt_tokens??"Unknown"}</span><span>{item.tokens_per_second==null?"Unknown":item.tokens_per_second.toFixed(2)+" tok/s"}<small>TTFT {item.time_to_first_token_seconds==null?"Unknown":item.time_to_first_token_seconds.toFixed(3)+" s"}</small></span></div>)}
      </div>
      <p>{sweepResult.note}</p>
    </div>}
    {!eligible.length&&<div className="empty-state">No ready Evo-managed runtime is currently reserved by this profile. Launch it through the managed runtime controls first.</div>}
    {result&&<div className="policy-note">
      <strong>Benchmark result · {result.status}</strong>
      <p>Experiment records: {result.experiment_ids.join(", ")||"None"} · Deployment evidence profile: <code>{result.deployment_profile_id}</code></p>
      <div className="process-table"><div className="process-row process-header"><span>Run</span><span>TTFT</span><span>Generation</span></div>
        {result.measurements.map(m=><div className="process-row" key={m.experiment_id}><strong>#{m.experiment_id} · {m.status}</strong><span>{m.time_to_first_token_seconds==null?"Unknown":m.time_to_first_token_seconds.toFixed(3)+" s"}</span><span>{m.tokens_per_second==null?"Unknown":m.tokens_per_second.toFixed(2)+" tok/s"}<small>Owned GPU {m.peak_owned_process_gpu_mib==null?"Unknown":mib(m.peak_owned_process_gpu_mib)} · Owned PSS {m.peak_owned_process_pss_mib==null?"Unknown":mib(m.peak_owned_process_pss_mib)}</small></span></div>)}
      </div>
      <p>Resource samples: {result.resource_sample_scope}. {result.note}</p>
    </div>}
    {snapshots.length>0&&<section className="workspace-panel"><div className="panel-toolbar"><div><h3>Saved deployment evidence</h3><p>Immutable profile snapshots linked to benchmark results.</p></div><span className="workspace-count">{snapshots.length} recent</span></div><div className="process-table"><div className="process-row process-header"><span>Model</span><span>Status</span><span>Created</span></div>{snapshots.slice(0,5).map(p=><div className="process-row" key={p.id}><strong>{p.model_api_id} · {p.id.slice(0,8)}</strong><span>{p.status}</span><span>{new Date(p.created_at).toLocaleString()} <button className="quiet-button" disabled={busy} onClick={()=>void inspectSnapshot(p.id)}>Inspect evidence</button></span></div>)}</div></section>}
    {snapshotDetail&&<section className="workspace-panel"><div className="panel-toolbar"><div><h3>Deployment evidence detail</h3><p>Immutable configuration, artifact identity, launch arguments, and recorded measurements.</p></div><button className="quiet-button" onClick={()=>setSnapshotDetail(null)}>Close detail</button></div><pre className="policy-note">{JSON.stringify(snapshotDetail,null,2)}</pre></section>}
    <p className="policy-note">This benchmark does not change runtime configuration or stop the runtime. Samples include host-wide telemetry and GPU/PSS readings attributed only to a verified Evo-owned process group. Unavailable or unverifiable attribution remains unknown.</p>
  </section>;
}

type BasaltHostPreflight = {eligible:boolean;evidence:Record<string,any>;reasons:string[]};
type BasaltInstallState = {id:string;status:string;stage:string;manifest_sha256:string;manifest?:{version:string;size_bytes:number;sha256:string;destination_root:string};result?:{destination:string;binary:string;expert_profile:string;venv_python:string}|null;error?:string|null;progress_bytes?:number};
type BasaltModelState = {id:string;status:string;manifest_sha256:string;destination:string;manifest:{repository:string;revision:string;quantization:string;total_size_bytes:number;artifacts:Array<{path:string;sha256:string;size_bytes:number}>};result?:{destination:string}|null;error?:string|null;progress_bytes:number;total_bytes:number};
type BasaltDeploymentPreview = {status:string;proposal_id:string;fingerprint:string;expires_at:string;model:string;model_sha256:string;backend:string;configuration:Record<string,any>;host:Record<string,any>;resource_gate:Record<string,any>};
type BasaltLaunchResult = {status:string;model_id?:string;base_url?:string;active_in_chat?:boolean;evidence?:Record<string,any>;runtime?:{id:string};};

function BasaltQwen4Panel() {
  const [host,setHost]=useState<BasaltHostPreflight|null>(null);
  const [backendPreview,setBackendPreview]=useState<BasaltInstallState|null>(null);
  const [backendJob,setBackendJob]=useState<BasaltInstallState|null>(null);
  const [modelJob,setModelJob]=useState<BasaltModelState|null>(null);
  const [deployment,setDeployment]=useState<BasaltDeploymentPreview|null>(null);
  const [launch,setLaunch]=useState<BasaltLaunchResult|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");

  async function refreshHost() {
    const value=await api<{host:BasaltHostPreflight}>("/hardware/basalt/preflight");
    setHost(value.host);
  }
  async function refreshInstalledArtifacts() {
    const [backends,models]=await Promise.all([
      api<{items:BasaltInstallState[]}>("/hardware/basalt/installations"),
      api<{items:BasaltModelState[]}>("/hardware/basalt/model-acquisitions"),
    ]);
    const installedBackend=backends.items.find(item=>item.status==="completed")
      ||backends.items.find(item=>item.status==="installing")||null;
    const acquiredModel=models.items.find(item=>item.status==="completed")
      ||models.items.find(item=>item.status==="acquiring")||null;
    setBackendJob(installedBackend);
    setModelJob(acquiredModel);
    if(installedBackend?.status==="completed"&&acquiredModel?.status==="completed") {
      setNotice("Evo found your existing Basalt installation and SHA-verified Qwen4 model. You can prepare a fresh deployment preview.");
    } else if(installedBackend?.status==="completed") {
      setNotice("Evo found your existing Basalt 0.7.0 installation.");
    }
  }
  useEffect(()=>{
    void refreshHost().catch(e=>setError(e instanceof Error?e.message:String(e)));
    void refreshInstalledArtifacts().catch(e=>setError(e instanceof Error?e.message:String(e)));
  },[]);
  useEffect(()=>{
    if(!backendJob||!["installing"].includes(backendJob.status))return;
    const timer=window.setInterval(()=>void api<BasaltInstallState>("/hardware/backend-installations/basalt/"+encodeURIComponent(backendJob.id)).then(setBackendJob).catch(e=>setError(e instanceof Error?e.message:String(e))),1500);
    return()=>window.clearInterval(timer);
  },[backendJob?.id,backendJob?.status]);
  useEffect(()=>{
    if(!modelJob||modelJob.status!=="acquiring")return;
    const timer=window.setInterval(()=>void api<BasaltModelState>("/hardware/model-acquisitions/basalt/"+encodeURIComponent(modelJob.id)).then(setModelJob).catch(e=>setError(e instanceof Error?e.message:String(e))),1500);
    return()=>window.clearInterval(timer);
  },[modelJob?.id,modelJob?.status]);

  async function prepareBackend() {
    setBusy(true);setError("");setNotice("");
    try {
      const value=await api<BasaltInstallState>("/hardware/backend-installations/basalt/preview",json({}));
      setBackendPreview(value);setNotice("Basalt 0.7.0 is ready for review. Nothing has been downloaded.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function installBackend() {
    if(!backendPreview)return;
    const m=backendPreview.manifest;
    if(!m||!window.confirm("Install the pinned Basalt 0.7.0 Linux x64 backend?\n\nArchive: "+bytesLabel(m.size_bytes)+"\nSHA-256: "+m.sha256+"\nDestination: "+m.destination_root+"\n\nThis creates an isolated Python environment and does not launch a model."))return;
    setBusy(true);setError("");
    try {
      const result=await api<BasaltInstallState>("/hardware/backend-installations/basalt/"+encodeURIComponent(backendPreview.id)+"/approve",json({approved:true,manifest_sha256:backendPreview.manifest_sha256}));
      setBackendJob({...backendPreview,...result,status:"installing"});
      setNotice("Basalt installation started. Evo is verifying the archive and building its isolated Python environment.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function prepareModel() {
    setBusy(true);setError("");setNotice("");
    try {
      const result=await api<BasaltModelState>("/hardware/model-acquisitions/basalt/preview",json({}));
      setModelJob(result);
      setNotice("The exact Qwen4 NVFP4 pack is pinned and verified. No model bytes have been downloaded.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function downloadModel() {
    if(!modelJob)return;
    const file=modelJob.manifest.artifacts[0];
    if(!window.confirm("Download the official Qwen4-35B-A3B Basalt pack?\n\nSize: "+bytesLabel(file.size_bytes)+"\nSHA-256: "+file.sha256+"\nRevision: "+modelJob.manifest.revision+"\nDestination: "+modelJob.destination+"\n\nThis is a native .basalt pack, not GGUF."))return;
    setBusy(true);setError("");
    try {
      const result=await api<BasaltModelState>("/hardware/model-acquisitions/basalt/"+encodeURIComponent(modelJob.id)+"/approve",json({approved:true,manifest_sha256:modelJob.manifest_sha256}));
      setModelJob({...modelJob,...result,status:"acquiring"});
      setNotice("Qwen4 download started. Evo will verify the complete file against its pinned SHA-256.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function prepareDeployment() {
    if(!modelJob||!backendJob)return;
    setBusy(true);setError("");setNotice("");
    try {
      const result=await api<BasaltDeploymentPreview>(
        "/hardware/basalt/deployment/preview?model_acquisition_job_id="+encodeURIComponent(modelJob.id)+"&backend_install_job_id="+encodeURIComponent(backendJob.id),
        {method:"POST"}
      );
      setDeployment(result);
      setNotice("Evo verified the model, backend, expert profile, and current resource gate. Review the launch configuration.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }
  async function launchModel() {
    if(!deployment)return;
    if(!window.confirm("Launch Qwen4 under Evo's managed runtime and activate it for Evo chat?\n\nBackend: "+deployment.backend+"\nModel SHA-256: "+deployment.model_sha256+"\nContext: 8192 · one request · int8 KV · SSD-backed PLE\n\nEvo will require a real response, a long-prompt tail test, and attributable GPU memory before activation. Existing inference services will not be stopped."))return;
    setBusy(true);setError("");setNotice("Evo is starting Qwen4 and will not activate it unless every verification passes.");
    try {
      const result=await api<BasaltLaunchResult>("/hardware/basalt/deployment/"+encodeURIComponent(deployment.proposal_id)+"/launch",json({approved:true,fingerprint:deployment.fingerprint}));
      setLaunch(result);
      if(result.active_in_chat)setNotice("Qwen4 passed inference, long-prompt, process-identity, and GPU checks. It is now active in Evo chat.");
      else setError("Qwen4 did not reach verified activation.");
    } catch(e) {setError(e instanceof Error?e.message:String(e));}
    finally {setBusy(false);}
  }

  const hostEvidence=host?.evidence||{};
  const fmt=(v:any)=>v==null?"Unknown":String(v);
  return <section className="workspace-panel basalt-qwen4-panel">
    <div className="panel-toolbar"><div><div className="eyebrow">NATIVE BLACKWELL DEPLOYMENT</div><h2>Qwen4 35B A3B · Basalt</h2><p>Dedicated native model package and backend path. Separate from the GGUF library.</p></div><div className="inline-actions"><span className="workspace-count">QWEN4</span><button type="button" className="quiet-button" disabled={busy} onClick={()=>void refreshInstalledArtifacts().catch(e=>setError(e instanceof Error?e.message:String(e)))}>Refresh installed files</button></div></div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {notice&&<div className="policy-note" role="status">{notice}</div>}
    <div className="model-library-selection">
      <div className="model-library-section-heading"><strong>1 · Hardware compatibility</strong><button type="button" className="quiet-button" disabled={busy} onClick={()=>void refreshHost()}>Refresh check</button></div>
      {host?<><div className="model-library-meta"><span>GPU: {fmt(hostEvidence.gpu)}</span><span>Compute: {fmt(hostEvidence.compute_capability)}</span><span>VRAM: {fmt(hostEvidence.vram_total_mib)} MiB</span><span>Available RAM: {fmt(hostEvidence.ram_available_mib)} MiB</span><span>Driver: {fmt(hostEvidence.driver)}</span></div>
        {host.eligible?<p className="policy-note">Host compatibility gate passed. Runtime resource fit is checked again immediately before launch.</p>:<div className="workspace-error">{host.reasons.join(" · ")}</div>}</>:<p>Checking the host…</p>}
    </div>
    <div className="model-library-selection">
      <div className="model-library-section-heading"><strong>2 · Install the backend</strong><span>{backendJob?.status||"Not installed"}</span></div>
      {backendJob?.status==="completed"?<p className="policy-note">Basalt 0.7.0 is already installed and recognized by Evo. Executable: {backendJob.result?.binary||"verified install record"}</p>:!backendPreview?<button type="button" className="quiet-button" disabled={busy||!host?.eligible||backendJob?.status==="installing"} onClick={()=>void prepareBackend()}>Prepare Basalt 0.7.0 install</button>:<><p>Basalt 0.7.0 · Linux x86-64 · pinned release archive · SHA-256 verified</p><p className="policy-note">{backendPreview.manifest?.destination_root}</p><button type="button" className="primary-button" disabled={busy||backendJob?.status==="installing"||backendJob?.status==="completed"} onClick={()=>void installBackend()}>{busy?"Working…":"Approve and install Basalt"}</button></>}
      {backendJob&&<p className="policy-note">Backend status: {backendJob.status} · {backendJob.stage}{backendJob.error?" · "+backendJob.error:""}</p>}
    </div>
    <div className="model-library-selection">
      <div className="model-library-section-heading"><strong>3 · Acquire the model</strong><span>{modelJob?.status||"Not downloaded"}</span></div>
      {modelJob?.status==="completed"?<p className="policy-note">Qwen4 is already acquired and SHA-256 verified. Model: {modelJob.result?.destination||modelJob.destination}</p>:!modelJob?<button type="button" className="quiet-button" disabled={busy||!host?.eligible} onClick={()=>void prepareModel()}>Prepare Qwen4 model download</button>:<><p>{modelJob.manifest?.repository} · {modelJob.manifest?.revision} · {bytesLabel(modelJob.manifest?.total_size_bytes)}</p><p className="policy-note">Destination: {modelJob.destination}<br/>SHA-256: {modelJob.manifest?.artifacts?.[0]?.sha256}</p><button type="button" className="primary-button" disabled={busy||!["previewed","failed","interrupted","cancelled"].includes(modelJob.status)} onClick={()=>void downloadModel()}>{modelJob.status==="acquiring"?"Downloading…":"Approve and download Qwen4"}</button></>}
      {modelJob&&<p className="policy-note">Model status: {modelJob.status} · {bytesLabel(modelJob.progress_bytes)} / {bytesLabel(modelJob.total_bytes)}{modelJob.error?" · "+modelJob.error:""}</p>}
    </div>
    <div className="model-library-selection">
      <div className="model-library-section-heading"><strong>4 · Review and launch</strong><span>{deployment?"Ready for approval":"Waiting for verified artifacts"}</span></div>
      <button type="button" className="quiet-button" disabled={busy||backendJob?.status!=="completed"||modelJob?.status!=="completed"} onClick={()=>void prepareDeployment()}>Prepare deployment preview</button>
      {deployment&&<><p className="policy-note">Configuration: 8K context · one request · int8 KV · PLE direct from SSD · dynamic vision · 2 GiB RAM reserve</p><p className="policy-note">Resource gate: {JSON.stringify(deployment.resource_gate)}</p><button type="button" className="primary-button" disabled={busy} onClick={()=>void launchModel()}>Approve launch and test Qwen4</button></>}
      {launch&&<p className="policy-note">Launch result: {launch.status} · {launch.model_id||""} · {launch.base_url||""}</p>}
    </div>
  </section>;
}
function BasaltBackendStatusCard() {
  const [items,setItems]=useState<BasaltInstallState[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const refresh=useCallback(async()=>{
    setBusy(true);setError("");
    try { const result=await api<{items:BasaltInstallState[]}>("/hardware/basalt/installations"); setItems(result.items||[]); }
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  },[]);
  useEffect(()=>{void refresh();},[refresh]);
  const installed=items.find(item=>item.status==="completed");
  return <section className="workspace-panel">
    <div className="panel-toolbar"><div><h2>Basalt inference backend</h2><p>Native backend used by the Qwen4 35B A3B model package.</p></div><span className="workspace-count">{installed?"INSTALLED":"STATUS UNKNOWN"}</span></div>
    {installed?<div className="policy-note"><strong>Basalt 0.7.0 is installed.</strong><p>It is available for a deployment. It is not currently running.</p></div>:<p className="policy-note">Evo has no completed Basalt installation record yet. This does not install or launch anything.</p>}
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    <div className="inline-actions"><button type="button" className="quiet-button" disabled={busy} onClick={()=>void refresh()}>{busy?"Checking…":"Refresh status"}</button></div>
  </section>;
}

type ModelManagementTab = "models" | "backends" | "runtime";

export function ModelManagementWorkspace() {
  const [tab,setTab]=useState<ModelManagementTab>("models");
  const [runtimeTab,setRuntimeTab]=useState<"plan"|"managed"|"profiles"|"benchmarks"|"scheduler"|"evidence">("plan");
  const tabs: Array<{id:ModelManagementTab;label:string;description:string}> = [
    {id:"models",label:"Models",description:"Discover compatible models, inspect files, and acquire approved downloads."},
    {id:"backends",label:"Backends",description:"Find inference engines, review release assets, and install approved backends."},
    {id:"runtime",label:"Runtime",description:"Fit a model to available resources, review launch plans, and manage Evo-owned runtimes."},
  ];
  const runtimeTabs = [
    {id:"plan",label:"Fit & launch",description:"Review resource fit and deployment candidates"},
    {id:"managed",label:"Managed runtime",description:"Start, inspect, and stop Evo-owned runtimes"},
    {id:"profiles",label:"Profiles",description:"Save and select runtime configurations"},
    {id:"benchmarks",label:"Benchmarks",description:"Measure performance and compare approved candidates"},
    {id:"scheduler",label:"Workload",description:"Review workload scheduling and resource admission"},
    {id:"evidence",label:"Evidence",description:"Reconcile execution records and runtime evidence"},
  ] as const;
  const active=tabs.find(item=>item.id===tab)!;
  return <div className="workspace-page model-management-page">
    <DemoDataBanner/>
    <div className="workspace-heading"><div><div className="eyebrow">LOCAL MODEL WORKFLOW</div><h1>Models</h1><p>One place to prepare, install, configure, and run local models. Each step keeps its existing review and approval gates.</p></div><span className="workspace-count">LOCAL-FIRST</span></div>
    <nav className="model-workflow-nav" aria-label="Model workflow">
      {tabs.map((item,index)=><button type="button" key={item.id} className={"model-workflow-step "+(tab===item.id?"active":"")} aria-current={tab===item.id?"step":undefined} onClick={()=>setTab(item.id)}><span className="model-workflow-number">{index+1}</span><span><strong>{item.label}</strong><small>{item.description}</small></span></button>)}
    </nav>
    <div className="model-workflow-intro"><div><span className="eyebrow">WORKSPACE</span><h2>{active.label}</h2><p>{active.description}</p></div><div className="model-workflow-actions">{tab!=="models"&&<button type="button" className="quiet-button" onClick={()=>setTab(tab==="runtime"?"backends":"models")}>Back to {tab==="runtime"?"Backends":"Models"}</button>}{tab!=="runtime"&&<button type="button" className="quiet-button" onClick={()=>setTab(tab==="models"?"backends":"runtime")}>Open {tab==="models"?"Backends":"Runtime"} →</button>}</div></div>
    {tab==="models"?<><BasaltQwen4Panel/><details className="runtime-advanced-tools"><summary>Other model acquisition tools</summary><ModelAcquisitionPanel/></details></>:tab==="backends"?<><BasaltBackendStatusCard/><BackendInstallPanel/></>:<div className="model-runtime-stack">
      <nav className="runtime-workflow-nav" aria-label="Runtime tools">{runtimeTabs.slice(0,2).map(item=><button type="button" key={item.id} className={runtimeTab===item.id?"active":""} aria-pressed={runtimeTab===item.id} onClick={()=>setRuntimeTab(item.id)}>{item.label}</button>)}</nav>
      <details className="runtime-advanced-tools" open={runtimeTabs.slice(2).some(item=>item.id===runtimeTab)}>
        <summary>Advanced tools <span>Profiles · Benchmarks · Workload · Evidence</span></summary>
        <nav className="runtime-workflow-nav advanced" aria-label="Advanced runtime tools">{runtimeTabs.slice(2).map(item=><button type="button" key={item.id} className={runtimeTab===item.id?"active":""} aria-pressed={runtimeTab===item.id} onClick={()=>setRuntimeTab(item.id)}>{item.label}</button>)}</nav>
      </details>
      <p className="runtime-workflow-description">{runtimeTabs.find(item=>item.id===runtimeTab)?.description}</p>
      {runtimeTab==="plan"?<DeploymentPlanPanel/>:runtimeTab==="managed"?<ManagedRuntimePanel/>:runtimeTab==="profiles"?<RuntimeProfilesPanel/>:runtimeTab==="benchmarks"?<RuntimeBenchmarkPanel/>:runtimeTab==="scheduler"?<WorkloadSchedulerPanel/>:<ExecutionReconciliationPanel/>}
    </div>}
    <div className="policy-note">Evo does not silently replace models, activate newly installed backends, or change existing inference services. Review and approve each consequential action in its workflow.</div>
  </div>;
}

export function HardwareWorkspace() {
  const [data,setData]=useState<HardwareResponse|null>(null);
  const [history,setHistory]=useState<HardwareHistory[]>([]);
  const [error,setError]=useState("");
  const [historyError,setHistoryError]=useState("");
  const [now,setNow]=useState(()=>Date.now());
  const refreshing=useRef(false);
  const refresh=useCallback(async()=>{
    if(refreshing.current)return;
    refreshing.current=true;
    try {
      const [current,series]=await Promise.allSettled([
        api<HardwareResponse>("/hardware/current"),
        api<HardwareHistory[]>("/hardware/history?limit=180"),
      ]);
      if(current.status==="fulfilled"){setData(current.value);setError("");}
      else setError(current.reason instanceof Error?current.reason.message:String(current.reason));
      if(series.status==="fulfilled"){setHistory(series.value);setHistoryError("");}
      else setHistoryError(series.reason instanceof Error?series.reason.message:String(series.reason));
    } finally {refreshing.current=false;}
  },[]);
  useEffect(()=>{void refresh();const changed=()=>void refresh();window.addEventListener("evo-demo-data-changed",changed);const id=window.setInterval(()=>void refresh(),3000);return()=>{window.clearInterval(id);window.removeEventListener("evo-demo-data-changed",changed);};},[refresh]);
  // F3: a 1s ticker keeps the displayed sample's age honest even when a refresh
  // fails and `data` stops changing; freshness is derived from this clock.
  useEffect(()=>{const id=window.setInterval(()=>setNow(Date.now()),1000);return()=>window.clearInterval(id);},[]);
  const s=data?.sample;
  const ageSeconds=sampleAgeSeconds(s?.sampled_at,now);
  const fresh=freshness(ageSeconds);
  const sampledLabel=s?.sampled_at&&Number.isFinite(Date.parse(s.sampled_at))?new Date(s.sampled_at).toLocaleTimeString():"—";
  return <div className="workspace-page telemetry-page">
    <DemoDataBanner/>
    <div className="workspace-heading"><div><div className="eyebrow">LIVE SYSTEM OBSERVABILITY</div><h1>Hardware</h1><p>Live resource telemetry, GPU workloads, and conservative pressure warnings.</p></div><div className="telemetry-heading-right"><span className={"live-indicator freshness-"+fresh.state} title={"Last successful probe sampled at "+sampledLabel}>{fresh.text}</span><span className="telemetry-sampled">sampled {sampledLabel}</span><button className="quiet-button" onClick={()=>void refresh()}>Refresh</button></div></div>
    {error&&<div className="workspace-error" role="alert">Hardware API request failed: {error}. Check that the backend serving this page is the current Evo build and is listening on 127.0.0.1:8765.</div>}
    {historyError&&<div className="workspace-error" role="alert">Historical telemetry is unavailable: {historyError}. Live hardware metrics can still be used.</div>}
    {data?.telemetry_error&&<div className="workspace-error" role="alert">A hardware probe failed: {data.telemetry_error}. Other available metrics are still shown.</div>}
    {!data&&!error&&<div className="empty-state">Connecting to Evo local hardware API…</div>}
    <div className="telemetry-grid">
      <Metric label="GPU utilization" value={s?.gpu_utilization_percent==null?"—":fmt(s.gpu_utilization_percent,0)+"%"} detail={s?.gpu_name||"NVIDIA telemetry unavailable"} percent={s?.gpu_utilization_percent} source="nvidia-smi"/>
      <Metric label="VRAM in use" value={s?.gpu_memory_used_mib==null?"—":mib(s.gpu_memory_used_mib)} detail={s?.gpu_memory_total_mib==null?"No GPU detected":mib(s.gpu_memory_total_mib)+" total"} percent={s?.gpu_memory_used_percent} source="nvidia-smi"/>
      <Metric label="GPU temperature" value={s?.gpu_temperature_c==null?"—":fmt(s.gpu_temperature_c,0)+"°C"} detail={s?.gpu_power_w==null?"Power unavailable":fmt(s.gpu_power_w,0)+" W board draw"} source="nvidia-smi"/>
      <Metric label="GPU clocks" value={s?.gpu_graphics_clock_mhz==null?"—":fmt(s.gpu_graphics_clock_mhz,0)+" MHz"} detail={"SM "+(s?.gpu_sm_clock_mhz==null?"—":fmt(s.gpu_sm_clock_mhz,0)+" MHz")+" · memory "+(s?.gpu_memory_clock_mhz==null?"—":fmt(s.gpu_memory_clock_mhz,0)+" MHz")} source="nvidia-smi"/>
      <Metric label="GPU power limit" value={s?.gpu_power_limit_w==null?"—":fmt(s.gpu_power_limit_w,0)+" W"} detail={s?.gpu_clock_event_reasons||"No clock event reported"} source="nvidia-smi"/>
      <Metric label="GPU fan speed" value={s?.gpu_fan_speed_percent==null?"—":fmt(s.gpu_fan_speed_percent,0)+"%"} detail="Reported fan duty cycle; unavailable on passively cooled GPUs" percent={s?.gpu_fan_speed_percent} source="nvidia-smi"/>
      <Metric label="GPU memory activity" value={s?.gpu_memory_controller_utilization_percent==null?"—":fmt(s.gpu_memory_controller_utilization_percent,0)+"%"} detail="Time global memory was read or written" percent={s?.gpu_memory_controller_utilization_percent} source="nvidia-smi"/>
      <Metric label="CPU utilization" value={s?.cpu_utilization_percent==null?"Sampling…":fmt(s.cpu_utilization_percent,0)+"%"} detail={(s?.cpu_logical_cores??"—")+" logical cores · sampled delta"} source="/proc/stat"/>
      <Metric label="CPU frequency" value={s?.cpu_frequency_avg_mhz==null?"—":fmt(s.cpu_frequency_avg_mhz,0)+" MHz"} detail={s?.cpu_frequency_max_mhz==null?"Current policy frequency unavailable":"Policy max observed "+fmt(s.cpu_frequency_max_mhz,0)+" MHz"} source="sysfs cpufreq"/>
      <Metric label="System RAM" value={s?.ram_used_mib==null?"—":mib(s.ram_used_mib)} detail={s?.ram_used_percent==null?"Memory unavailable":fmt(s.ram_used_percent,0)+"% used"} percent={s?.ram_used_percent} source="/proc/meminfo"/>
      <Metric label="Swap in use" value={s?.swap_used_mib==null?"—":mib(s.swap_used_mib)} detail={s?.swap_total_bytes==null?"Swap telemetry unavailable":mib(s.swap_total_bytes/1048576)+" total · "+(s.swap_available_bytes==null?"available unknown":mib(s.swap_available_bytes/1048576)+" available")} percent={s?.swap_used_percent} source="/proc/meminfo"/>
      <Metric label="Swap activity" value={s?.swap_in_mib_per_second==null&&s?.swap_out_mib_per_second==null?"—":"↑ "+fmt(s?.swap_in_mib_per_second,2)+" / ↓ "+fmt(s?.swap_out_mib_per_second,2)+" MiB/s"} detail="Estimated rate between probes; first sample establishes baseline" source="/proc/vmstat · derived"/>
      <Metric label="Memory stall (10s)" value={s?.memory_psi_some_10==null?"—":fmt(s.memory_psi_some_10,2)+"%"} detail={s?.memory_psi_full_10==null?"Full stall unavailable":"Full stall "+fmt(s.memory_psi_full_10,2)+"% · 60s some "+fmt(s.memory_psi_some_60,2)+"%"} source="PSI /proc/pressure"/>
      <Metric label="Load average" value={fmt(s?.load_average_1m,2)} detail={"5m "+fmt(s?.load_average_5m,2)+" · 15m "+fmt(s?.load_average_15m,2)} source="/proc/loadavg"/>
      <Metric label="Probe duration" value={s?.collection_duration_seconds==null?"—":fmt(s.collection_duration_seconds*1000,0)+" ms"} detail="Complete hardware snapshot collection time" source="sampler timing"/>
    </div>
    <section className="workspace-panel"><div className="panel-toolbar"><div><h2>Active inference runtime</h2><p>Provider identity from Evo configuration; endpoint shown without credentials.</p></div><span className="workspace-count">{data?.runtime.provider||"—"}</span></div><div className="runtime-details"><div><small>MODEL</small><strong>{data?.runtime.model||"—"}</strong></div><div><small>ENDPOINT</small><strong>{data?.runtime.endpoint||"—"}</strong></div></div></section>
    <section className="workspace-panel"><div className="panel-toolbar"><div><h2>Resource policy</h2><p>Observe-first guardrails. No process control is enabled in this milestone.</p></div><span className="run-status">ADVISORY ONLY</span></div><p className="policy-copy">{data?.policy.description||"Waiting for telemetry…"}</p><div className="budget-recommendation"><strong>{data?.budget.background_work==="defer"?"Defer background work":"Limited background work"}</strong><span>{data?.budget.reason||"Waiting for telemetry…"}</span><small>Free VRAM: {mib(data?.budget.vram_free_mib)} · Available RAM: {mib(data?.budget.ram_free_mib)} — a point-in-time estimate from the last probe, not a reservation or guarantee.</small></div>{data?.warnings.length?<div className="warning-list">{data.warnings.map(w=><div className={"resource-warning "+w.level} key={w.code}><strong>{w.level.toUpperCase()}</strong><span>{w.message}</span></div>)}</div>:<div className="healthy-state">No resource pressure thresholds currently triggered.</div>}</section>
    <div className="history-grid"><HistoryLine samples={history} field="gpu_utilization_percent" label="GPU utilization"/><HistoryLine samples={history} field="gpu_memory_used_mib" label="VRAM allocation"/><HistoryLine samples={history} field="ram_used_mib" label="System RAM"/><HistoryLine samples={history} field="cpu_utilization_percent" label="CPU utilization"/><HistoryLine samples={history} field="cpu_frequency_avg_mhz" label="CPU frequency average"/><HistoryLine samples={history} field="cpu_frequency_max_mhz" label="CPU frequency maximum"/><HistoryLine samples={history} field="gpu_temperature_c" label="GPU temperature"/><HistoryLine samples={history} field="memory_psi_some_10" label="Memory stall · some (10s)"/><HistoryLine samples={history} field="memory_psi_full_10" label="Memory stall · full (10s)"/><HistoryLine samples={history} field="swap_used_mib" label="Swap in use"/><HistoryLine samples={history} field="swap_in_mib_per_second" label="Swap-in rate"/><HistoryLine samples={history} field="swap_out_mib_per_second" label="Swap-out rate"/><HistoryLine samples={history} field="gpu_graphics_clock_mhz" label="GPU graphics clock"/><HistoryLine samples={history} field="gpu_sm_clock_mhz" label="GPU SM clock"/><HistoryLine samples={history} field="gpu_memory_clock_mhz" label="GPU memory clock"/><HistoryLine samples={history} field="gpu_memory_controller_utilization_percent" label="GPU memory activity"/><HistoryLine samples={history} field="gpu_fan_speed_percent" label="GPU fan speed"/></div>
    <section className="workspace-panel"><div className="panel-toolbar"><div><h2>GPU compute processes</h2><p>Process identity, PID, and VRAM reported by NVIDIA's driver. Command-line arguments are intentionally hidden.</p></div><span className="workspace-count">{s?.gpu_processes_available?`${s.gpu_processes.length} processes`:"Process count unknown"}</span></div><div className="process-table"><div className="process-row process-header"><span>Process</span><span>PID</span><span>VRAM</span></div>{s?.gpu_processes.map(p=><div className="process-row" key={p.pid}><strong>{p.process_name}</strong><span>{p.pid}</span><span>{mib(p.memory_used_mib)}</span></div>)}{s?.gpu_processes.length===0&&<div className="empty-state">{!s?.gpu_available?"NVIDIA telemetry unavailable; install/use nvidia-smi to expose GPU processes.":s?.gpu_processes_available?"No compute processes reported.":"GPU process telemetry unavailable; the process count is unknown."}</div>}</div></section>
    <div className="policy-note">Live metrics come from this machine. Historical charts may include clearly labeled sample experiment data until you run your own Evo Lab experiments.</div>
  </div>;
}

export function ExperimentsWorkspace() {
  const [runs,setRuns]=useState<ExperimentRun[]>([]);
  const [aggregates,setAggregates]=useState<ExperimentAggregate[]>([]);
  const [available,setAvailable]=useState(false);
  const [message,setMessage]=useState("");
  const [error,setError]=useState("");
  const refreshing=useRef(false);
  const refresh=useCallback(async()=>{
    if(refreshing.current)return;
    refreshing.current=true;
    try {const result=await api<{available:boolean;runs:ExperimentRun[];aggregates:ExperimentAggregate[];message?:string}>("/experiments?limit=100");setRuns(result.runs);setAggregates(result.aggregates);setAvailable(result.available);setMessage(result.message||"");setError("");}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{refreshing.current=false;}
  },[]);
  useEffect(()=>{void refresh();const changed=()=>void refresh();window.addEventListener("evo-demo-data-changed",changed);const id=window.setInterval(()=>void refresh(),10000);return()=>{window.clearInterval(id);window.removeEventListener("evo-demo-data-changed",changed);};},[refresh]);
  return <div className="workspace-page">
    <DemoDataBanner/>
    <div className="workspace-heading"><div><div className="eyebrow">REPRODUCIBLE PERFORMANCE</div><h1>Experiments</h1><p>Compare model configurations using measured speed, latency, evaluation outcomes, and resource peaks.</p></div><button className="quiet-button" onClick={()=>void refresh()}>Refresh</button></div>
    {error&&<div className="workspace-error" role="alert">{error}</div>}
    {!available&&<section className="workspace-panel"><div className="empty-state">{message||"No experiment database found."} Use the Evo Lab CLI to initialize the database and run a task suite; this screen only displays recorded results.</div></section>}
    {available&&<><section className="workspace-panel"><div className="panel-toolbar"><div><h2>Configuration comparisons</h2><p>Aggregated by configuration label, model, and task category.</p></div><span className="workspace-count">{aggregates.length} groups</span></div>{aggregates.length?<div className="aggregate-grid">{aggregates.map((a,i)=><article className="aggregate-card" key={a.configuration+"-"+a.category+"-"+i}><div className="record-top"><span className="record-category">{a.category}</span><span>{a.runs} runs</span>{a.is_demo&&<span className="demo-tag">SAMPLE</span>}</div><strong>{a.configuration}</strong><small>{a.model}</small><div className="aggregate-metrics"><span><b>{fmt(a.avg_tokens_per_second,1)}</b><small>tok/s avg</small></span><span><b>{fmt(a.avg_ttft_seconds,2)}s</b><small>TTFT avg</small></span><span><b>{a.completed}/{a.runs}</b><small>completed</small></span><span><b>{mib(a.peak_vram_mib)}</b><small>peak VRAM</small></span></div>{a.failed>0&&<div className="failed-note">{a.failed} failed runs</div>}</article>)}</div>:<div className="empty-state">No aggregate results yet.</div>}</section>
    <section className="workspace-panel"><div className="panel-toolbar"><div><h2>Recent runs</h2><p>Individual experiment records from the shared Evo Lab database.</p></div><span className="workspace-count">{runs.length} runs</span></div><div className="experiment-list">{runs.map(run=><article className="experiment-row" key={run.id}><div className="experiment-main"><div className="record-top"><span className={"run-status "+run.status}>{run.status}</span><span>{run.category}</span><span>#{run.id}</span>{run.is_demo&&<span className="demo-tag">SAMPLE</span>}</div><strong>{run.task_id}</strong><small>{run.run_label||run.model} · repetition {run.repetition} · {new Date(run.started_at).toLocaleString()}</small>{run.error&&<p className="failed-note">{run.error}</p>}</div><div className="experiment-stats"><span><b>{fmt(run.tokens_per_second,1)}</b><small>tok/s</small></span><span><b>{fmt(run.time_to_first_token_seconds,2)}s</b><small>TTFT</small></span><span><b>{run.evaluation_passed==null?"—":run.evaluation_passed+"/"+run.evaluation_total}</b><small>checks</small></span></div></article>)}{runs.length===0&&<div className="empty-state">No experiment runs recorded yet.</div>}</div></section></>}
  </div>;
}
