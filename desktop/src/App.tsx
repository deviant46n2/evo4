import { Children, isValidElement, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import "./style.css";
import { AgentsWorkspace, ConversationTaskReview, MemoryWorkspace, HardwareWorkspace, ExperimentsWorkspace, ModelManagementWorkspace } from "./Workspaces";
import { SettingsWorkspace } from "./SettingsWorkspace";
import { ConfigurationsWorkspace } from "./ConfigurationsWorkspace";
import { WorkspaceRegistryWorkspace } from "./WorkspaceRegistryWorkspace";

type Conversation = { id: string; title: string; updated_at?: string; message_count?: number; project_id?: string | null; workspace_id?: string | null; archived_at?: string | null };
type ConversationScope = { projectId: string | null; workspaceId: string | null };
type Project = { project_id: string; name: string; status: string };
type Workspace = { workspace_id: string; name: string; project_id: string; status: string };
type TurnCompletion = { elapsed_seconds: number | null; ttft_seconds: number | null; prompt_tokens: number | null; completion_tokens: number | null; tokens_per_second: number | null; finish_reason: string | null; truncated: boolean };
type Message = { id?: number; client_id?: string; role: "user" | "assistant"; content: string; created_at?: string | null; completion?: TurnCompletion };

function messageKey(message: Message, index: number): string {
  return message.id !== undefined ? `message:${message.id}` : message.client_id ? `client:${message.client_id}` : `fallback:${message.created_at || "unknown"}:${index}`;
}
type ConversationRun = { id: string; kind: string; status: string; started_at: string; finished_at?: string | null; summary?: string | null; metadata: Record<string, unknown>; pending_approval?: { id: string; tool_name: string; arguments: Record<string, unknown> } | null; background_task?: { status: string; cancel_requested: boolean } | null; events?: Array<{ id: number; tool_name: string; output: string | null; status: string; created_at: string }>; background_events?: Array<{ id: number; type: string; payload: Record<string, unknown>; created_at: string }>; background_events_omitted?: number };
type Health = { status: string; provider: string; model: string; endpoint: string; backend_started_at?: string; backend_revision?: string; backend_build_id?: string | null; backend_dirty?: boolean | null; build?: { backend_started_at?: string; backend_revision?: string; backend_build_id?: string | null; backend_dirty?: boolean | null } };
type ModelConnections = {active:{provider:string;model:string;endpoint:string};candidates:Array<{endpoint:string;model_id:string;label:string;source:string;owned:boolean;kind:string;note:string}>;scope:string;note:string};
type StreamEvent = { event: string; data: unknown };

function validateCreatedConversation(conversation: Conversation, scope: ConversationScope): Conversation {
  if (
    typeof conversation?.id !== "string" || !conversation.id.trim() ||
    typeof conversation.title !== "string" || !conversation.title.trim() ||
    (conversation.project_id ?? null) !== scope.projectId ||
    (conversation.workspace_id ?? null) !== scope.workspaceId
  ) {
    throw new Error("Conversation creation returned a mismatched conversation identity or scope.");
  }
  return conversation;
}

function assertConversationList(value: unknown, scope: ConversationScope, allowAnyScope = false): asserts value is Conversation[] {
  if (
    !Array.isArray(value) ||
    value.some(conversation =>
      !conversation || typeof conversation.id !== "string" || !conversation.id.trim() ||
      typeof conversation.title !== "string" || !isTimestamp(conversation.created_at) ||
      !isTimestamp(conversation.updated_at) ||
      !Number.isInteger(conversation.message_count) || (conversation.message_count as number) < 0 ||
      (conversation.archived_at !== undefined && conversation.archived_at !== null && !isTimestamp(conversation.archived_at)) ||
      (!allowAnyScope && (conversation.project_id ?? null) !== scope.projectId) ||
      (!allowAnyScope && (conversation.workspace_id ?? null) !== null && (conversation.workspace_id ?? null) !== scope.workspaceId)
    ) ||
    new Set(value.map(conversation => conversation.id)).size !== value.length
  ) {
    throw new Error("Conversation history returned invalid or out-of-scope items.");
  }
}

function isTimestamp(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0 && Number.isFinite(Date.parse(value));
}

function assertMessageList(value: unknown): asserts value is Message[] {
  if (!Array.isArray(value) || value.some(message =>
    !message || !Number.isInteger(message.id) || (message.id as number) < 1 ||
    (message.role !== "user" && message.role !== "assistant") || typeof message.content !== "string" ||
    (typeof message.created_at !== "string" || !isTimestamp(message.created_at))
  )) {
    throw new Error("Conversation messages returned an invalid item list.");
  }
  const ids = value.map(message => (message as Message).id as number);
  if (new Set(ids).size !== ids.length || ids.some((id, index) => index > 0 && id <= ids[index - 1])) {
    throw new Error("Conversation messages returned duplicate or out-of-order message IDs.");
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function assertProjectRegistry(value: unknown): asserts value is { items: Project[] } {
  if (!isRecord(value) || !Array.isArray(value.items) ||
    value.items.some(item => !isRecord(item) || typeof item.project_id !== "string" || !item.project_id.trim() ||
      typeof item.name !== "string" || !item.name.trim() || item.status !== "active") ||
    new Set(value.items.map(item => (item as Project).project_id)).size !== value.items.length
  ) {
    throw new Error("Project selector returned invalid or duplicate active projects.");
  }
}

function assertWorkspaceRegistry(value: unknown, projectId: string): asserts value is { items: Workspace[] } {
  if (!isRecord(value) || !Array.isArray(value.items) ||
    value.items.some(item => !isRecord(item) || typeof item.workspace_id !== "string" || !item.workspace_id.trim() ||
      typeof item.name !== "string" || !item.name.trim() || item.project_id !== projectId || item.status !== "active") ||
    new Set(value.items.map(item => (item as Workspace).workspace_id)).size !== value.items.length
  ) {
    throw new Error("Workspace selector returned invalid, duplicate, or out-of-project workspaces.");
  }
}

function assertConversationRunList(value: unknown): asserts value is ConversationRun[] {
  if (!Array.isArray(value) || value.some(run => !isRecord(run) ||
    typeof run.id !== "string" || !run.id.trim() || typeof run.kind !== "string" || !run.kind.trim() ||
    typeof run.status !== "string" || !run.status.trim() || !isTimestamp(run.started_at) || !isRecord(run.metadata) ||
    (run.finished_at !== undefined && run.finished_at !== null && !isTimestamp(run.finished_at)) ||
    (run.summary !== undefined && run.summary !== null && typeof run.summary !== "string")
  ) || new Set(value.map(run => (run as ConversationRun).id)).size !== value.length) {
    throw new Error("Conversation task activity returned invalid or duplicate runs.");
  }
}

type ConversationRunDetail = Pick<ConversationRun, "id" | "metadata" | "pending_approval" | "background_task" | "events" | "background_events" | "background_events_omitted">;

function assertConversationRunDetail(value: unknown, runId: string, conversationId: string): asserts value is ConversationRunDetail {
  if (!isRecord(value) || value.id !== runId || !isRecord(value.metadata) ||
    value.metadata.conversation_id !== conversationId ||
    (value.background_events_omitted !== undefined &&
      (!Number.isInteger(value.background_events_omitted) || (value.background_events_omitted as number) < 0)) ||
    (value.events !== undefined && (!Array.isArray(value.events) || value.events.some(event =>
      !isRecord(event) || !Number.isInteger(event.id) || typeof event.tool_name !== "string" || !event.tool_name.trim() ||
      (typeof event.output !== "string" && event.output !== null) || typeof event.status !== "string" || !event.status.trim() || !isTimestamp(event.created_at)
    ) || new Set(value.events.map(event => (event as { id: number }).id)).size !== value.events.length)) ||
    (value.background_events !== undefined && (!Array.isArray(value.background_events) || value.background_events.some(event =>
      !isRecord(event) || !Number.isInteger(event.id) || typeof event.type !== "string" || !event.type.trim() ||
      !isRecord(event.payload) || !isTimestamp(event.created_at)
    ) || new Set(value.background_events.map(event => (event as { id: number }).id)).size !== value.background_events.length)) ||
    (value.pending_approval !== undefined && value.pending_approval !== null &&
      (!isRecord(value.pending_approval) || typeof value.pending_approval.id !== "string" || !value.pending_approval.id.trim() ||
        typeof value.pending_approval.tool_name !== "string" || !value.pending_approval.tool_name.trim() || !isRecord(value.pending_approval.arguments))) ||
    (value.background_task !== undefined && value.background_task !== null && (!isRecord(value.background_task) ||
      typeof value.background_task.status !== "string" || !value.background_task.status.trim() ||
      typeof value.background_task.cancel_requested !== "boolean"))
  ) {
    throw new Error("Conversation task detail returned invalid approval or event data.");
  }
}

function assertConversationRenameResult(value: unknown, conversationId: string, title: string): void {
  if (!isRecord(value) || value.id !== conversationId || value.title !== title) {
    throw new Error("Conversation rename returned an unexpected identity or title.");
  }
}

function assertConversationArchiveResult(value: unknown, conversationId: string, archived: boolean): void {
  if (!isRecord(value) || value.id !== conversationId || value.archived !== archived) {
    throw new Error("Conversation archive action returned an unexpected identity or status.");
  }
}

function assertConversationApprovalResult(value: unknown, approved: boolean): void {
  if (!isRecord(value) || value.decided !== true || value.approved !== approved) {
    throw new Error("Conversation approval returned an unexpected decision.");
  }
}
const API = (import.meta.env.VITE_EVO_API_BASE || "http://127.0.0.1:8765/api/v1").replace(/\/$/, "");
const FRONTEND_BUILD_TIME = __BUILD_TIME__;
const FRONTEND_BUILD_COMMIT = __BUILD_COMMIT__;

const TURN_RECOVERY_STORAGE_KEY = "evo.desktop.interrupted-turn.v1";
const TURN_RECOVERY_RETENTION_MS = 24 * 60 * 60 * 1000;

const TURN_RECOVERY_MAX_ENTRIES = 50;

const SIDEBAR_MORE_TOOLS = ["experiments", "configurations", "workspaces"];

function loadInterruptedTurns(): Record<string, number> {
  try {
    const raw = localStorage.getItem(TURN_RECOVERY_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as { version?: unknown; conversation_id?: unknown; updated_at?: unknown; turns?: unknown };
    const now = Date.now();
    const candidates: Array<[string, number]> = [];
    if (parsed.version === 1 && typeof parsed.conversation_id === "string" && typeof parsed.updated_at === "number") {
      candidates.push([parsed.conversation_id, parsed.updated_at]);
    } else if (parsed.version === 2 && isRecord(parsed.turns)) {
      for (const [conversationId, updatedAt] of Object.entries(parsed.turns)) {
        if (typeof updatedAt === "number") candidates.push([conversationId, updatedAt]);
      }
    } else {
      localStorage.removeItem(TURN_RECOVERY_STORAGE_KEY);
      return {};
    }
    return Object.fromEntries(candidates
      .filter(([conversationId, updatedAt]) => conversationId.trim().length > 0 &&
        Number.isFinite(updatedAt) && updatedAt <= now + 60_000 &&
        now - updatedAt <= TURN_RECOVERY_RETENTION_MS)
      .sort((left, right) => right[1] - left[1])
      .slice(0, TURN_RECOVERY_MAX_ENTRIES));
  } catch {
    return {};
  }
}

const DRAFT_STORAGE_KEY = "evo.desktop.drafts.v1";
const DRAFT_RETENTION_MS = 30 * 24 * 60 * 60 * 1000;
const DRAFT_MAX_ENTRIES = 100;
const DRAFT_MAX_CHARS = 100_000;
const DRAFT_MAX_STORAGE_CHARS = 1_000_000;

function loadPersistedDrafts(): Record<string, string> {
  try {
    const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as { version?: unknown; drafts?: unknown };
    if (parsed.version !== 1 || !parsed.drafts || typeof parsed.drafts !== "object" || Array.isArray(parsed.drafts)) return {};
    const now = Date.now();
    const entries = Object.entries(parsed.drafts as Record<string, unknown>)
      .filter(([key, value]) => {
        if (!(key.startsWith("conversation:") || key.startsWith("scope:")) || !value || typeof value !== "object") return false;
        const item = value as { content?: unknown; updatedAt?: unknown };
        return typeof item.content === "string" && item.content.length > 0 &&
          item.content.length <= DRAFT_MAX_CHARS && typeof item.updatedAt === "number" &&
          Number.isFinite(item.updatedAt) && item.updatedAt <= now + 60_000 &&
          now - item.updatedAt <= DRAFT_RETENTION_MS;
      })
      .sort((a, b) => Number((b[1] as { updatedAt: number }).updatedAt) - Number((a[1] as { updatedAt: number }).updatedAt))
      .slice(0, DRAFT_MAX_ENTRIES);
    const result: Record<string, string> = {};
    let total = 0;
    for (const [key, value] of entries) {
      const content = (value as { content: string }).content;
      if (total + content.length > DRAFT_MAX_STORAGE_CHARS) continue;
      result[key] = content;
      total += content.length;
    }
    return result;
  } catch {
    return {};
  }
}

function persistDrafts(drafts: Record<string, string>, updatedKey?: string): void {
  try {
    const now = Date.now();
    let previous: Record<string, { content?: unknown; updatedAt?: unknown }> = {};
    try {
      const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) as { version?: unknown; drafts?: unknown } : null;
      if (parsed?.version === 1 && parsed.drafts && typeof parsed.drafts === "object" && !Array.isArray(parsed.drafts)) {
        previous = parsed.drafts as Record<string, { content?: unknown; updatedAt?: unknown }>;
      }
    } catch { /* Replace malformed storage with the current in-memory drafts. */ }
    const entries = Object.entries(drafts)
      .filter(([key, content]) => (key.startsWith("conversation:") || key.startsWith("scope:")) &&
        typeof content === "string" && content.length > 0 && content.length <= DRAFT_MAX_CHARS)
      .map(([key, content]) => {
        const prior = previous[key];
        const updatedAt = key !== updatedKey && prior?.content === content &&
          typeof prior.updatedAt === "number" && Number.isFinite(prior.updatedAt)
          ? prior.updatedAt : now;
        return [key, { content, updatedAt }] as const;
      })
      .filter(([, value]) => now - value.updatedAt <= DRAFT_RETENTION_MS)
      .sort((a, b) => b[1].updatedAt - a[1].updatedAt)
      .slice(0, DRAFT_MAX_ENTRIES);
    let total = 0;
    const bounded: Record<string, { content: string; updatedAt: number }> = {};
    for (const [key, value] of entries) {
      if (total + value.content.length > DRAFT_MAX_STORAGE_CHARS) continue;
      bounded[key] = value;
      total += value.content.length;
    }
    localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify({ version: 1, drafts: bounded }));
  } catch {
    // Drafts remain available in memory when browser storage is unavailable or full.
  }
}

function formatBuildTime(value: string): string {
  if (!value) return "unknown";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "unknown";
  return date.toLocaleString();
}


async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  headers.set("X-Evo-Request", "1");
  const response = await fetch(API + path, { ...init, headers });
  if (!response.ok) {
    let detail = response.statusText || "Request failed";
    try { const body = await response.json(); detail = body.detail || detail; } catch { /* non-JSON error */ }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function parseSseFrame(frame: string): StreamEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of frame.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  if (!data.length) return null;
  const raw = data.join("\n");
  try { return { event, data: JSON.parse(raw) }; }
  catch { return { event, data: raw }; }
}


function lifecycleEventSummary(payload: Record<string, unknown>): string {
  const preferred = ["message", "title", "step", "stage", "description", "reason", "error", "tool_name", "path", "outcome", "status"];
  const entries = Object.entries(payload || {});
  const selected = preferred
    .map(key => entries.find(([name]) => name === key))
    .filter((entry): entry is [string, unknown] => Boolean(entry))
    .filter(([, value]) => ["string", "number", "boolean"].includes(typeof value))
    .slice(0, 2);
  if (!selected.length) return entries.length ? `${entries.length} additional detail fields` : "No additional details recorded";
  const summary = selected.map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`).join(" · ");
  return summary.length > 240 ? `${summary.slice(0, 237)}…` : summary;
}

function recentBackgroundEvents(events: NonNullable<ConversationRun["background_events"]>, limit = 8) {
  return [...events]
    .sort((left, right) => {
      const timeOrder = Date.parse(left.created_at) - Date.parse(right.created_at);
      return timeOrder || left.id - right.id;
    })
    .slice(-limit);
}

function recentToolEvents(events: NonNullable<ConversationRun["events"]>, limit = 8) {
  return [...events]
    .sort((left, right) => {
      const timeOrder = Date.parse(left.created_at) - Date.parse(right.created_at);
      return timeOrder || left.id - right.id;
    })
    .slice(-limit);
}

function terminalTaskOutcome(status: string): { label: string; description: string } | null {
  switch (status) {
    case "completed":
      return { label: "Completed", description: "The task recorded a completed terminal outcome." };
    case "failed":
      return { label: "Failed", description: "The task recorded a failed terminal outcome. Inspect its execution evidence for the reported cause." };
    case "cancelled":
      return { label: "Cancelled", description: "The task reached a cancelled terminal outcome." };
    case "interrupted":
      return { label: "Interrupted", description: "The task stopped without recording a completed outcome. Review its lifecycle and execution evidence before retrying." };
    default:
      return null;
  }
}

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

function conversationActivitySummary(runs: ConversationRun[]): string {
  const statuses = runs.map(run => run.background_task?.status || run.status);
  const approvals = runs.filter((run, index) =>
    Boolean(run.pending_approval) || statuses[index] === "awaiting_approval",
  ).length;
  const active = statuses.filter(status =>
    ["queued", "running", "awaiting_approval", "cancel_requested"].includes(status),
  ).length;
  const label = approvals > 0
    ? `Action needs approval · ${approvals}`
    : active > 0
      ? `Tasks in progress · ${active}`
      : `Recent task activity · ${runs.length}`;
  const events = runs.flatMap(run => run.background_events ?? []);
  const latestEvent = events.reduce((latest, event) =>
    !latest || Date.parse(event.created_at) > Date.parse(latest.created_at) ||
      (event.created_at === latest.created_at && event.id > latest.id) ? event : latest,
  null as (typeof events)[number] | null);
  const progress = latestEvent ? lifecycleEventSummary(latestEvent.payload) : "";
  return progress ? `${label} · ${progress}` : label;
}

function formatConversationTime(value?: string): string {
  if (!value) return "Recently updated";
  const timestamp = new Date(value).getTime();
  if (Number.isNaN(timestamp)) return "Recently updated";
  const elapsed = Math.max(0, Date.now() - timestamp);
  if (elapsed < 60_000) return "Just now";
  if (elapsed < 3_600_000) return `${Math.floor(elapsed / 60_000)}m ago`;
  if (elapsed < 86_400_000) return `${Math.floor(elapsed / 3_600_000)}h ago`;
  if (elapsed < 604_800_000) return `${Math.floor(elapsed / 86_400_000)}d ago`;
  return new Date(timestamp).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function markdownNodeText(node: ReactNode): string {
  return Children.toArray(node).map(child => {
    if (typeof child === "string" || typeof child === "number") return String(child);
    if (isValidElement<{ children?: ReactNode }>(child)) return markdownNodeText(child.props.children);
    return "";
  }).join("");
}

function CodeBlock({ children }: { children: ReactNode }) {
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const code = markdownNodeText(children);
  async function copyCode() {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard access is unavailable");
      await navigator.clipboard.writeText(code);
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
  }
  const label = copyState === "copied" ? "Copied" : copyState === "failed" ? "Copy unavailable" : "Copy code";
  return <div className="code-block-wrap">
    <button type="button" className="code-copy-button" onClick={() => void copyCode()} disabled={!code.trim()}
      aria-label={label} title={label}>{label}</button>
    <pre className="code-block">{children}</pre>
  </div>;
}

function Markdown({ content }: { content: string }) {
  return <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
    a: ({ href, children, ...props }) => <a href={href} target="_blank" rel="noreferrer" {...props}>{children}</a>,
    pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
    code: ({ className, children, ...props }) => {
      const block = Boolean(className);
      return block
        ? <code className={className} {...props}>{children}</code>
        : <code className="inline-code" {...props}>{children}</code>;
    },
    table: ({ children }) => <div className="table-wrap"><table>{children}</table></div>,
  }}>{content}</ReactMarkdown>;
}

export default function App() {
  const [view, setView] = useState<"chat" | "agents" | "memory" | "models" | "hardware" | "experiments" | "configurations" | "workspaces" | "settings">("chat");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try { return localStorage.getItem("evo.desktop.sidebar-collapsed.v1") === "true"; }
    catch { return false; }
  });
  useEffect(() => {
    try { localStorage.setItem("evo.desktop.sidebar-collapsed.v1", String(sidebarCollapsed)); }
    catch { /* A blocked preference store must not prevent navigation. */ }
  }, [sidebarCollapsed]);
  const [expandedProjectId, setExpandedProjectId] = useState<string | null>(() => {
    try { return localStorage.getItem("evo.desktop.expanded-project.v1"); }
    catch { return null; }
  });
  useEffect(() => {
    try {
      if (expandedProjectId) localStorage.setItem("evo.desktop.expanded-project.v1", expandedProjectId);
      else localStorage.removeItem("evo.desktop.expanded-project.v1");
    } catch { /* Project navigation remains usable when preferences cannot be stored. */ }
  }, [expandedProjectId]);
  const [projectWizardOpen, setProjectWizardOpen] = useState(false);
  const [projectWizardSource, setProjectWizardSource] = useState<"git" | "folder">("git");
  const [projectWizardName, setProjectWizardName] = useState("");
  const [projectWizardGitRemote, setProjectWizardGitRemote] = useState("");
  const [projectWizardFolderPath, setProjectWizardFolderPath] = useState("");
  const [projectWizardBusy, setProjectWizardBusy] = useState(false);
  const [projectWizardError, setProjectWizardError] = useState("");
  const [projectActionDialog, setProjectActionDialog] = useState<{projectId:string;projectName:string;kind:"folder"|"github";path:string;remote:string;busy:boolean;error:string}|null>(null);
  const [projectActionMenu, setProjectActionMenu] = useState<{projectId:string;top:number;left:number}|null>(null);
  // V2 (user directive): delete-project confirmation. count is the best-effort
  // conversation tally for honest copy; the server is the source of truth.
  const [projectDeleteDialog, setProjectDeleteDialog] = useState<{project:Project;count:number|null;alsoDelete:boolean;busy:boolean;error:string}|null>(null);
  const projectActionMenuTriggerRef = useRef<HTMLButtonElement | null>(null);
  const projectActionMenuPopoverRef = useRef<HTMLDivElement | null>(null);
  const [conversationActionMenu, setConversationActionMenu] = useState<{conversationId:string;top:number;left:number;showProjects:boolean}|null>(null);
  const conversationActionMenuTriggerRef = useRef<HTMLButtonElement | null>(null);
  const conversationActionMenuPopoverRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!projectActionMenu) return;
    const dismiss = (event: PointerEvent) => {
      const target = event.target as Node;
      if (projectActionMenuTriggerRef.current?.contains(target) || projectActionMenuPopoverRef.current?.contains(target)) return;
      setProjectActionMenu(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setProjectActionMenu(null);
        projectActionMenuTriggerRef.current?.focus();
      }
    };
    const dismissOnLayoutChange = () => setProjectActionMenu(null);
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", dismissOnLayoutChange);
    window.addEventListener("scroll", dismissOnLayoutChange, true);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", dismissOnLayoutChange);
      window.removeEventListener("scroll", dismissOnLayoutChange, true);
    };
  }, [projectActionMenu]);
  useEffect(() => {
    if (!conversationActionMenu) return;
    const dismiss = (event: PointerEvent) => {
      const target = event.target as Node;
      if (conversationActionMenuTriggerRef.current?.contains(target) || conversationActionMenuPopoverRef.current?.contains(target)) return;
      setConversationActionMenu(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setConversationActionMenu(null);
        conversationActionMenuTriggerRef.current?.focus();
      }
    };
    const dismissOnLayoutChange = () => setConversationActionMenu(null);
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", dismissOnLayoutChange);
    window.addEventListener("scroll", dismissOnLayoutChange, true);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", dismissOnLayoutChange);
      window.removeEventListener("scroll", dismissOnLayoutChange, true);
    };
  }, [conversationActionMenu]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversation, setActiveConversation] = useState<Conversation | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectNames, setProjectNames] = useState<Record<string, string>>({});
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceNames, setWorkspaceNames] = useState<Record<string, string>>({});
  const [scopeProjectId, setScopeProjectId] = useState<string | null>(null);
  const [scopeWorkspaceId, setScopeWorkspaceId] = useState<string | null>(null);
  const [activeConversationScope, setActiveConversationScope] = useState<ConversationScope | null>(null);
  const [scopeLoading, setScopeLoading] = useState(false);
  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [hasMoreMessages, setHasMoreMessages] = useState(false);
  const [loadingOlderMessages, setLoadingOlderMessages] = useState(false);
  const loadingOlderRequestRef = useRef<number | null>(null);
  const [showJumpToLatest, setShowJumpToLatest] = useState(false);
  const preserveTranscriptPositionRef = useRef(false);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const transcriptAnchorRef = useRef<{ scrollTop: number; scrollHeight: number } | null>(null);
  const shouldAutoScrollRef = useRef(true);
  const [conversationRuns, setConversationRuns] = useState<ConversationRun[]>([]);
  const [activityError, setActivityError] = useState("");
  const [approvalBusy, setApprovalBusy] = useState<string | null>(null);
  const [cancellingRunId, setCancellingRunId] = useState<string | null>(null);
  const [focusedAgentRun, setFocusedAgentRun] = useState<string | null>(null);
  const [taskStatusAnnouncement, setTaskStatusAnnouncement] = useState("");
  const taskStatusSnapshotRef = useRef<{ conversationId: string | null; statuses: Map<string, string> }>({
    conversationId: null,
    statuses: new Map(),
  });
  const resolvedApprovalIds = useRef(new Set<string>());
  const [draft, setDraft] = useState("");
  const [initialDraftCache] = useState(() => loadPersistedDrafts());
  const draftsByKeyRef = useRef<Record<string, string>>(initialDraftCache);
  const [busy, setBusy] = useState(false);
  const [turnPhase, setTurnPhase] = useState<"idle" | "sending" | "waiting" | "streaming">("idle");
  const [turnRecoveryConversationIds, setTurnRecoveryConversationIds] = useState<Record<string, number>>(() => loadInterruptedTurns());
  const [turnRecoveryBusy, setTurnRecoveryBusy] = useState(false);
  function markTurnRecovery(conversationId: string, interrupted: boolean) {
    setTurnRecoveryConversationIds(current => {
      const next = { ...current };
      if (interrupted) next[conversationId] = Date.now();
      else delete next[conversationId];
      return Object.fromEntries(Object.entries(next)
        .sort((left, right) => right[1] - left[1])
        .slice(0, TURN_RECOVERY_MAX_ENTRIES));
    });
  }
  useEffect(() => {
    try {
      if (Object.keys(turnRecoveryConversationIds).length) {
        localStorage.setItem(TURN_RECOVERY_STORAGE_KEY, JSON.stringify({
          version: 2, turns: turnRecoveryConversationIds,
        }));
      } else {
        localStorage.removeItem(TURN_RECOVERY_STORAGE_KEY);
      }
    } catch {
      // Recovery remains available in memory when local storage is unavailable.
    }
  }, [turnRecoveryConversationIds]);

  const [creatingConversation, setCreatingConversation] = useState(false);
  const [status, setStatus] = useState<"connecting" | "connected" | "offline">("connecting");
  const [health, setHealth] = useState<Health | null>(null);
  const [connections, setConnections] = useState<ModelConnections | null>(null);
  const [connectionBusy, setConnectionBusy] = useState(false);
  const [connectionError, setConnectionError] = useState("");
  const [search, setSearch] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [hasMoreConversations, setHasMoreConversations] = useState(false);
  const [loadingConversations, setLoadingConversations] = useState(false);
  const [loadingMoreConversations, setLoadingMoreConversations] = useState(false);
  const conversationCursorRef = useRef<{ updated_at: string; id: string } | null>(null);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState<string | null>(null);
  const [conversationDialog, setConversationDialog] = useState<{ kind: "rename" | "delete"; conversation: Conversation; title: string } | null>(null);
  const [conversationActionBusy, setConversationActionBusy] = useState(false);
  const [exportingConversation, setExportingConversation] = useState(false);
  const conversationActionBusyRef = useRef(false);
  conversationActionBusyRef.current = conversationActionBusy;
  const conversationDialogOpen = conversationDialog !== null;
  const endRef = useRef<HTMLDivElement>(null);
  const draftRef = useRef<HTMLTextAreaElement>(null);
  const mobileNavRef = useRef<HTMLElement>(null);
  const mobileNavToggleRef = useRef<HTMLButtonElement>(null);
  const newConversationButtonRef = useRef<HTMLButtonElement>(null);
  const conversationDialogRef = useRef<HTMLFormElement>(null);
  const conversationDialogOpenerRef = useRef<HTMLElement | null>(null);
  const activeRef = useRef<string | null>(null);
  const activeConversationScopeRef = useRef<ConversationScope | null>(null);
  const scopeKey = `${scopeProjectId || "global"}:${scopeWorkspaceId || ""}`;
  const activeScopeKeyRef = useRef(scopeKey);
  const conversationListRequestRef = useRef(0);
  const conversationOpenRequestRef = useRef(0);
  const projectConversationStartRef = useRef(false);
  const conversationCreateInFlightRef = useRef(false);

  const scopeKeyFor = useCallback((scope: ConversationScope) => `${scope.projectId || "global"}:${scope.workspaceId || ""}`, []);
  const setConversationScope = useCallback((scope: ConversationScope | null) => {
    activeConversationScopeRef.current = scope;
    setActiveConversationScope(scope);
  }, []);
  const scopeParamsFor = useCallback((scope: ConversationScope) => {
    const params = new URLSearchParams();
    if (scope.projectId) params.set("project_id", scope.projectId);
    if (scope.workspaceId) params.set("workspace_id", scope.workspaceId);
    return params;
  }, []);
  const scopeBodyFor = useCallback((scope: ConversationScope) => ({
    ...(scope.projectId ? { project_id: scope.projectId } : {}),
    ...(scope.workspaceId ? { workspace_id: scope.workspaceId } : {}),
  }), []);
  const scopeParams = useCallback(() => scopeParamsFor({ projectId: scopeProjectId, workspaceId: scopeWorkspaceId }), [scopeProjectId, scopeWorkspaceId, scopeParamsFor]);
  const scopeBody = useCallback(() => scopeBodyFor({ projectId: scopeProjectId, workspaceId: scopeWorkspaceId }), [scopeProjectId, scopeWorkspaceId, scopeBodyFor]);

  const switchScope = useCallback((projectId: string | null, workspaceId: string | null = null) => {
    // While an existing conversation is generating, changing the destination
    // for future conversations is safe: the active turn retains its own scope.
    // A first turn with no durable conversation must keep its destination fixed.
    if (busy && !activeRef.current) return;
    setMobileNavOpen(false);
    const nextKey = `${projectId || "global"}:${workspaceId || ""}`;
    if (nextKey === activeScopeKeyRef.current) return;
    // Selection is the destination for the next conversation, not a command to
    // discard or re-scope the conversation currently open.
    activeScopeKeyRef.current = nextKey;
    conversationListRequestRef.current += 1;
    setLoadingMoreConversations(false);
    conversationOpenRequestRef.current += 1;
    setLoadingOlderMessages(false);
    // With no open conversation, changing the destination also changes which
    // unsent draft belongs in the composer. An open conversation keeps its own
    // draft regardless of the selected destination for future conversations.
    if (!activeRef.current) setDraft(draftsByKeyRef.current[`scope:${nextKey}`] || "");
    setScopeProjectId(projectId);
    setScopeWorkspaceId(workspaceId);
    setConversations([]);
    setLoadingMessages(false);
    setError("");
  }, [busy]);

  const refreshConversations = useCallback(async (query = search) => {
    const requestId = ++conversationListRequestRef.current;
    const requestedScope = `${scopeProjectId || "global"}:${scopeWorkspaceId || ""}`;
    const params = new URLSearchParams({ limit: "100" });
    if (query.trim()) params.set("q", query.trim());
    if (showArchived) params.set("archived_only", "true");
    // Fetch the scope that the sidebar is actually displaying. A project scope
    // must request that project's conversations; an empty search must not pull
    // every conversation into a project-filtered view. Searching stays unscoped
    // so matches can come from any project or global history.
    if (!query.trim() && scopeProjectId) params.set("project_id", scopeProjectId);
    setLoadingConversations(true);
    try {
      const items = await request<Conversation[]>(`/conversations?${params.toString()}`);
      assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId }, true);
      if (requestId === conversationListRequestRef.current && activeScopeKeyRef.current === requestedScope) {
        setConversations(items);
        const lastItem = items[items.length - 1];
        conversationCursorRef.current = lastItem ? { updated_at: lastItem.updated_at!, id: lastItem.id } : null;
        setHasMoreConversations(items.length === 100);
        setLoadingMoreConversations(false);
        const openItem = items.find(item => item.id === activeRef.current);
        if (openItem) setActiveConversation(openItem);
      }
    } catch (error) {
      // A superseded search/scope request must not surface an error over newer results.
      if (requestId !== conversationListRequestRef.current || activeScopeKeyRef.current !== requestedScope) return;
      throw error;
    } finally {
      if (requestId === conversationListRequestRef.current) setLoadingConversations(false);
    }
  }, [search, showArchived, scopeProjectId, scopeWorkspaceId]);

  const loadMoreConversations = useCallback(async () => {
    if (loadingConversations || loadingMoreConversations || !hasMoreConversations) return;
    const cursor = conversationCursorRef.current;
    if (!cursor) return;
    const requestId = conversationListRequestRef.current;
    const requestedScope = `${scopeProjectId || "global"}:${scopeWorkspaceId || ""}`;
    const params = new URLSearchParams({
      limit: "100",
      before_updated_at: cursor.updated_at,
      before_id: cursor.id,
    });
    if (search.trim()) params.set("q", search.trim());
    if (showArchived) params.set("archived_only", "true");
    if (!search.trim() && scopeProjectId) params.set("project_id", scopeProjectId);
    setLoadingMoreConversations(true);
    try {
      const items = await request<Conversation[]>(`/conversations?${params.toString()}`);
      assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId }, true);
      if (requestId !== conversationListRequestRef.current || activeScopeKeyRef.current !== requestedScope) return;
      setConversations(current => {
        const known = new Set(current.map(item => item.id));
        return [...current, ...items.filter(item => !known.has(item.id))];
      });
      const lastItem = items[items.length - 1];
      if (lastItem) conversationCursorRef.current = { updated_at: lastItem.updated_at!, id: lastItem.id };
      setHasMoreConversations(items.length === 100);
    } catch (e) {
      if (requestId === conversationListRequestRef.current && activeScopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      // A stale page must not clear the loading state of a newer request.
      if (requestId === conversationListRequestRef.current) setLoadingMoreConversations(false);
    }
  }, [loadingConversations, loadingMoreConversations, hasMoreConversations, scopeProjectId, scopeWorkspaceId, search, showArchived, scopeParams]);

  const openConversation = useCallback(async (conversation: Conversation) => {
    setMobileNavOpen(false);
    setView("chat");
    shouldAutoScrollRef.current = true;
    setShowJumpToLatest(false);
    const requestId = ++conversationOpenRequestRef.current;
    const requestedScope = `${scopeProjectId || "global"}:${scopeWorkspaceId || ""}`;
    setLoadingOlderMessages(false);
    const conversationScope: ConversationScope = {
      projectId: conversation.project_id !== undefined ? conversation.project_id : scopeProjectId,
      workspaceId: conversation.workspace_id !== undefined ? conversation.workspace_id : scopeWorkspaceId,
    };
    setLoadingMessages(true);
    setError("");
    try {
      const params = scopeParamsFor(conversationScope);
      params.set("limit", "100");
      params.set("offset", "0");
      const suffix = `?${params.toString()}`;
      const rows = await request<Message[]>(`/conversations/${encodeURIComponent(conversation.id)}/messages${suffix}`);
      assertMessageList(rows);
      if (requestId !== conversationOpenRequestRef.current || activeScopeKeyRef.current !== requestedScope) return;
      activeRef.current = conversation.id;
      setConversationScope(conversationScope);
      setActiveConversation(conversation);
      setActive(conversation.id);
      setMessages(rows);
      setHasMoreMessages(rows.length === 100);
      setLoadingOlderMessages(false);
      setDraft(draftsByKeyRef.current[`conversation:${conversation.id}`] || "");
    } catch (e) {
      if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) {
        setLoadingMessages(false);
      }
    }
  }, [scopeProjectId, scopeWorkspaceId, scopeParamsFor, setConversationScope]);

  const oldestMessageId = messages[0]?.id;
  const loadOlderMessages = useCallback(async () => {
    const conversationId = activeRef.current;
    const conversationScope = activeConversationScopeRef.current;
    if (!conversationId || !conversationScope || !hasMoreMessages) return;
    const openRequestId = conversationOpenRequestRef.current;
    if (loadingOlderRequestRef.current === openRequestId) return;
    if (!Number.isInteger(oldestMessageId) || (oldestMessageId as number) < 1) {
      setError("Cannot load earlier messages because the transcript has no stable message cursor.");
      return;
    }
    loadingOlderRequestRef.current = openRequestId;
    const params = scopeParamsFor(conversationScope);
    params.set("limit", "100");
    params.set("before_id", String(oldestMessageId));
    setLoadingOlderMessages(true);
    try {
      const rows = await request<Message[]>(`/conversations/${encodeURIComponent(conversationId)}/messages?${params.toString()}`);
      assertMessageList(rows);
      if (rows.length > 100) throw new Error("Conversation history returned more messages than the requested page size.");
      if (activeRef.current !== conversationId || openRequestId !== conversationOpenRequestRef.current) return;
      if (rows.length > 0) {
        const transcript = transcriptRef.current;
        if (transcript) {
          transcriptAnchorRef.current = { scrollTop: transcript.scrollTop, scrollHeight: transcript.scrollHeight };
        }
        preserveTranscriptPositionRef.current = true;
        setMessages(current => [...rows, ...current]);
      }
      setHasMoreMessages(rows.length === 100);
    } catch (e) {
      if (activeRef.current === conversationId && openRequestId === conversationOpenRequestRef.current) {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      if (loadingOlderRequestRef.current === openRequestId) loadingOlderRequestRef.current = null;
      if (activeRef.current === conversationId && openRequestId === conversationOpenRequestRef.current) {
        setLoadingOlderMessages(false);
      }
    }
  }, [hasMoreMessages, oldestMessageId, scopeParamsFor]);

  useEffect(() => {
    if (view !== "chat" || !active) {
      setConversationRuns([]);
      setActivityError("");
      return;
    }
    let alive = true;
    let refreshing = false;
    const refresh = async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        const conversationScope = activeConversationScope || { projectId: scopeProjectId, workspaceId: scopeWorkspaceId };
        const params = new URLSearchParams({ limit: "100" });
        if (conversationScope.projectId) params.set("project_id", conversationScope.projectId);
        // Fetch the full project scope: isolated runs belong to child workspaces,
        // while their originating conversation may remain in the parent scope.
        const rows = await request<unknown>(`/agents?${params.toString()}`);
        assertConversationRunList(rows);
        if (!alive) return;
        const linked = rows.filter(run => run.metadata.conversation_id === active).slice(0, 20);
        const detailed = await Promise.all(linked.map(async run => {
          const detail = await request<unknown>(`/agents/${encodeURIComponent(run.id)}?${params.toString()}`);
          assertConversationRunDetail(detail, run.id, active);
          const pending = detail.pending_approval || null;
          return { ...run, pending_approval: pending && resolvedApprovalIds.current.has(pending.id) ? null : pending, background_task: detail.background_task, events: detail.events || [], background_events: detail.background_events || [], background_events_omitted: detail.background_events_omitted ?? 0 };
        }));
        if (!alive) return;
        setConversationRuns(detailed);
        setActivityError("");
      } catch (e) {
        if (alive) setActivityError(e instanceof Error ? e.message : String(e));
      } finally {
        refreshing = false;
      }
    };
    void refresh();
    const interval = window.setInterval(() => void refresh(), 5000);
    return () => {
      alive = false;
      window.clearInterval(interval);
    };
  }, [view, active, activeConversationScope, scopeProjectId, scopeWorkspaceId]);

  // Announce only real task-state transitions. The five-second activity refresh
  // must not repeatedly speak unchanged status to assistive-technology users.
  useEffect(() => {
    if (!active) {
      taskStatusSnapshotRef.current = { conversationId: null, statuses: new Map() };
      setTaskStatusAnnouncement("");
      return;
    }
    const currentStatuses = new Map(conversationRuns.map(run => [
      run.id,
      run.background_task?.status || run.status,
    ]));
    const previous = taskStatusSnapshotRef.current;
    if (previous.conversationId !== active) {
      taskStatusSnapshotRef.current = { conversationId: active, statuses: currentStatuses };
      setTaskStatusAnnouncement("");
      return;
    }
    const changes = conversationRuns.filter(run => {
      const previousStatus = previous.statuses.get(run.id);
      const currentStatus = run.background_task?.status || run.status;
      return previousStatus !== undefined && previousStatus !== currentStatus;
    }).slice(0, 3);
    if (changes.length) {
      const messages = changes.map(run => {
        const requestLabel = String(run.metadata.request || run.summary || run.kind).trim().slice(0, 100);
        const status = taskStatusLabel(run.background_task?.status || run.status);
        return requestLabel ? `Task ${requestLabel}: ${status}.` : `Task status: ${status}.`;
      });
      setTaskStatusAnnouncement(messages.join(" "));
    }
    taskStatusSnapshotRef.current = { conversationId: active, statuses: currentStatuses };
  }, [active, conversationRuns]);

  async function cancelConversationRun(runId: string) {
    const run = conversationRuns.find(item => item.id === runId);
    const task = run?.background_task;
    if (!task || !["queued", "running", "awaiting_approval", "cancel_requested"].includes(task.status) || cancellingRunId) return;
    if (!window.confirm("Request cancellation? Evo will stop at the next safe boundary. An active model request or tool action may need to finish or time out first.")) return;
    const conversationAtAction = activeRef.current;
    setCancellingRunId(runId);
    setActivityError("");
    try {
      const cancellationScope = activeConversationScopeRef.current || { projectId: scopeProjectId, workspaceId: scopeWorkspaceId };
      const params = scopeParamsFor(cancellationScope);
      const suffix = params.toString() ? `?${params.toString()}` : "";
      const result = await request<unknown>(`/agents/${encodeURIComponent(runId)}/cancel${suffix}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}),
      });
      if (!isRecord(result) || typeof result.cancelled !== "boolean" || typeof result.status !== "string" || !result.status.trim()) {
        throw new Error("Task cancellation returned invalid status evidence.");
      }
      if (activeRef.current === conversationAtAction) {
        setConversationRuns(current => current.map(item => item.id === runId
          ? { ...item, background_task: { status: result.status as string, cancel_requested: result.status === "cancel_requested" } }
          : item));
      }
    } catch (e) {
      if (activeRef.current === conversationAtAction) setActivityError(e instanceof Error ? e.message : String(e));
    } finally {
      setCancellingRunId(null);
    }
  }

  async function resolveConversationApproval(runId: string, approved: boolean) {
    const run = conversationRuns.find(item => item.id === runId);
    const approval = run?.pending_approval;
    if (!approval || approvalBusy) return;
    const conversationAtAction = activeRef.current;
    setApprovalBusy(runId);
    setActivityError("");
    try {
      const approvalScope = activeConversationScopeRef.current || { projectId: scopeProjectId, workspaceId: scopeWorkspaceId };
      const params = scopeParamsFor(approvalScope);
      const suffix = params.toString() ? `?${params.toString()}` : "";
      const result = await request<unknown>(`/agents/${encodeURIComponent(runId)}/approval${suffix}`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ approved }),
      });
      assertConversationApprovalResult(result, approved);
      resolvedApprovalIds.current.add(approval.id);
      if (activeRef.current === conversationAtAction) {
        setConversationRuns(current => current.map(item => item.id === runId ? { ...item, pending_approval: null } : item));
      }
    } catch (e) {
      if (activeRef.current === conversationAtAction) setActivityError(e instanceof Error ? e.message : String(e));
    } finally {
      setApprovalBusy(null);
    }
  }

  function openProjectAction(project: Project, kind: "folder" | "github") {
    setProjectActionDialog({ projectId: project.project_id, projectName: project.name, kind, path: "", remote: "", busy: false, error: "" });
  }

  function openProjectDeleteDialog(project: Project) {
    setProjectDeleteDialog({ project, count: null, alsoDelete: false, busy: false, error: "" });
    void (async () => {
      try {
        const result = await request<unknown[]>(
          `/conversations?project_id=${encodeURIComponent(project.project_id)}&include_archived=true&limit=100`);
        setProjectDeleteDialog(current => current && current.project.project_id === project.project_id
          ? { ...current, count: Array.isArray(result) ? result.length : null }
          : current);
      } catch {
        // The count stays unknown; the dialog remains usable and the DELETE
        // gate reports the truth at submit time.
      }
    })();
  }

  async function submitProjectDeleteDialog() {
    const dialog = projectDeleteDialog;
    if (!dialog || dialog.busy) return;
    setProjectDeleteDialog(current => current ? { ...current, busy: true, error: "" } : current);
    try {
      const record = await request<{ version?: unknown }>(`/projects/${encodeURIComponent(dialog.project.project_id)}`);
      const expected = typeof record?.version === "number" ? record.version : 1;
      await request(`/projects/${encodeURIComponent(dialog.project.project_id)}`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_version: expected, delete_conversations: dialog.alsoDelete }),
      });
      const deletedId = dialog.project.project_id;
      setProjectDeleteDialog(null);
      const refreshed = await request<{ items?: Project[] }>("/projects?status=active");
      setProjects(Array.isArray(refreshed?.items) ? refreshed.items : []);
      setProjectNames(previous => {
        const next = { ...previous };
        delete next[deletedId];
        return next;
      });
      if (activeConversation && activeConversation.project_id === deletedId) {
        // The open conversation was deleted with the project; clear its state.
        markTurnRecovery(activeConversation.id, false);
        activeRef.current = null;
        conversationOpenRequestRef.current += 1;
        setLoadingMessages(false);
        setActiveConversation(null);
        setActive(null);
        setMessages([]);
        setHasMoreMessages(false);
        setLoadingOlderMessages(false);
        setCopied(null);
      }
      if (scopeProjectId === deletedId) {
        switchScope(null, null);
        setExpandedProjectId(null);
      }
      await refreshConversations();
    } catch (e) {
      setProjectDeleteDialog(current => current ? { ...current, busy: false, error: e instanceof Error ? e.message : String(e) } : current);
    }
  }

  async function browseProjectFolder() {
    if (!projectActionDialog || projectActionDialog.busy) return;
    try {
      const result = await request<{ path?: string | null; cancelled?: boolean }>("/system/select-directory", { method: "POST" });
      if (result.path) setProjectActionDialog(current => current ? { ...current, path: result.path as string, error: "" } : null);
    } catch (e) {
      setProjectActionDialog(current => current ? { ...current, error: e instanceof Error ? e.message : String(e) } : null);
    }
  }

  async function submitProjectAction() {
    const dialog = projectActionDialog;
    if (!dialog || dialog.busy) return;
    if (dialog.kind === "folder" && !dialog.path.trim()) {
      setProjectActionDialog(current => current ? { ...current, error: "Choose an existing local folder first." } : null);
      return;
    }
    const remote = dialog.remote.trim();
    if (dialog.kind === "github") {
      const validSsh = remote.startsWith("git@github.com:") && remote.split("/").length === 2;
      let validHttps = false;
      try { const parsed = new URL(remote); validHttps = parsed.protocol === "https:" && parsed.hostname === "github.com" && parsed.pathname.split("/").filter(Boolean).length === 2; } catch { /* invalid URL */ }
      if (!validSsh && !validHttps) {
        setProjectActionDialog(current => current ? { ...current, error: "Enter a GitHub repository URL." } : null);
        return;
      }
    }
    setProjectActionDialog(current => current ? { ...current, busy: true, error: "" } : null);
    try {
      if (dialog.kind === "folder") {
        const checkout = await request<unknown>("/projects/" + encodeURIComponent(dialog.projectId) + "/checkouts", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: dialog.path.trim(), branch_or_ref: null, last_known_commit: null }),
        });
        if (!isRecord(checkout) || checkout.project_id !== dialog.projectId || typeof checkout.checkout_id !== "string") throw new Error("Folder registration returned an unexpected project or checkout.");
        setError("Connected local folder to " + dialog.projectName + ". Evo registered it without changing its files.");
      } else {
        const project = await request<unknown>("/projects/" + encodeURIComponent(dialog.projectId));
        if (!isRecord(project) || !Number.isInteger(project.version)) throw new Error("Could not verify the current project version.");
        const updated = await request<unknown>("/projects/" + encodeURIComponent(dialog.projectId), {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ git_remote: remote, expected_version: project.version }),
        });
        if (!isRecord(updated) || updated.project_id !== dialog.projectId || updated.git_remote !== remote) throw new Error("GitHub connection returned an unexpected project record.");
        setError("Linked " + dialog.projectName + " to " + remote + ". This records the repository reference; it does not clone, push, or change local files.");
      }
      setProjectActionDialog(null);
    } catch (e) {
      setProjectActionDialog(current => current ? { ...current, busy: false, error: e instanceof Error ? e.message : String(e) } : null);
    }
  }
  async function submitProjectWizard() {
    if (projectWizardBusy || !projectWizardName.trim()) return;
    if (projectWizardSource === "git" && !projectWizardGitRemote.trim()) {
      setProjectWizardError("Enter a Git repository URL.");
      return;
    }
    if (projectWizardSource === "folder" && !projectWizardFolderPath.trim()) {
      setProjectWizardError("Enter the full path to an existing local folder.");
      return;
    }
    setProjectWizardBusy(true);
    setProjectWizardError("");
    try {
      const created = await request<unknown>("/projects", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: projectWizardName.trim(), description: "",
          git_remote: projectWizardSource === "git" ? projectWizardGitRemote.trim() : null,
          default_ref: null, project_type: null,
        }),
      });
      if (!isRecord(created) || typeof created.project_id !== "string" || !created.project_id.trim() ||
          created.name !== projectWizardName.trim() || created.status !== "active") {
        throw new Error("Project creation returned an invalid project record.");
      }
      const projectId = created.project_id;
      let folderError = "";
      if (projectWizardSource === "folder") {
        try {
          const checkout = await request<unknown>(`/projects/${encodeURIComponent(projectId)}/checkouts`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: projectWizardFolderPath.trim(), branch_or_ref: null, last_known_commit: null }),
          });
          if (!isRecord(checkout) || checkout.project_id !== projectId || typeof checkout.checkout_id !== "string" || !checkout.checkout_id.trim()) {
            throw new Error("The folder registration response did not match the new project.");
          }
        } catch (error) {
          folderError = error instanceof Error ? error.message : String(error);
        }
      }
      const refreshed = await request<unknown>("/projects?status=active");
      assertProjectRegistry(refreshed);
      setProjects(refreshed.items);
      setProjectNames(previous => ({ ...previous, ...Object.fromEntries(refreshed.items.map(project => [project.project_id, project.name])) }));
      setExpandedProjectId(projectId);
      switchScope(projectId, null);
      setView("chat");
      setProjectWizardOpen(false);
      setProjectWizardName("");
      setProjectWizardGitRemote("");
      setProjectWizardFolderPath("");
      if (folderError) setError(`Project created, but the folder could not be registered: ${folderError}`);
    } catch (error) {
      setProjectWizardError(error instanceof Error ? error.message : String(error));
    } finally {
      setProjectWizardBusy(false);
    }
  }

  const createConversation = useCallback(async (targetScope: ConversationScope = { projectId: scopeProjectId, workspaceId: scopeWorkspaceId }) => {
    if (conversationCreateInFlightRef.current || projectConversationStartRef.current || busy) return;
    shouldAutoScrollRef.current = true;
    setShowJumpToLatest(false);
    conversationCreateInFlightRef.current = true;
    setCreatingConversation(true);
    setMobileNavOpen(false);
    setShowArchived(false);
    const requestedScope = `${targetScope.projectId || "global"}:${targetScope.workspaceId || ""}`;
    const requestId = ++conversationOpenRequestRef.current;
    // The pending open request is now stale; do not leave its loading state stuck
    // if creation fails before a replacement conversation is opened.
    setLoadingMessages(false);
    setLoadingOlderMessages(false);
    try {
      const conversation = validateCreatedConversation(await request<Conversation>("/conversations", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(scopeBodyFor(targetScope)),
      }), targetScope);
      if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) {
        activeRef.current = conversation.id;
        setConversationScope({
          projectId: conversation.project_id !== undefined ? conversation.project_id : targetScope.projectId,
          workspaceId: conversation.workspace_id !== undefined ? conversation.workspace_id : targetScope.workspaceId,
        });
        setActiveConversation(conversation);
        setActive(conversation.id);
        setMessages([]);
        setHasMoreMessages(false);
        setLoadingOlderMessages(false);
        setDraft(draftsByKeyRef.current[`conversation:${conversation.id}`] || "");
        draftRef.current?.focus();
      }
      // Refresh only while the original destination is still selected. If the
      // archive view was active, the state change above triggers its own refresh
      // with the new active-history filter after React commits the update.
      if (activeScopeKeyRef.current === requestedScope && !showArchived) {
        await refreshConversations();
      }
    } catch (e) {
      if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      conversationCreateInFlightRef.current = false;
      setCreatingConversation(false);
    }
  }, [busy, showArchived, scopeProjectId, scopeWorkspaceId, scopeBodyFor, refreshConversations, setConversationScope]);

  async function startProjectConversation(projectId: string) {
    setMobileNavOpen(false);
    setShowArchived(false);
    if (busy || projectConversationStartRef.current || conversationCreateInFlightRef.current) return;
    shouldAutoScrollRef.current = true;
    setShowJumpToLatest(false);
    projectConversationStartRef.current = true;
    setCreatingConversation(true);
    const requestedScope = `${projectId}:`;
    activeScopeKeyRef.current = requestedScope;
    conversationListRequestRef.current += 1;
    setLoadingMoreConversations(false);
    conversationOpenRequestRef.current += 1;
    setScopeProjectId(projectId);
    setScopeWorkspaceId(null);
    setConversationScope({ projectId, workspaceId: null });
    setActiveConversation(null);
    setActive(null);
    activeRef.current = null;
    setMessages([]);
      setHasMoreMessages(false);
      setLoadingOlderMessages(false);
    setConversations([]);
    setLoadingMessages(false);
    setError("");
    setSearch("");
    setView("chat");
    try {
      const conversation = validateCreatedConversation(await request<Conversation>("/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: projectId }),
      }), { projectId, workspaceId: null });
      if (activeScopeKeyRef.current !== requestedScope) return;
      activeRef.current = conversation.id;
      setConversationScope({
        projectId: conversation.project_id !== undefined ? conversation.project_id : projectId,
        workspaceId: conversation.workspace_id ?? null,
      });
      setActiveConversation(conversation);
      setActive(conversation.id);
      setMessages([]);
      setHasMoreMessages(false);
      setLoadingOlderMessages(false);
      setDraft(draftsByKeyRef.current[`conversation:${conversation.id}`] || "");
      const params = new URLSearchParams({ limit: "100", project_id: projectId });
      const items = await request<Conversation[]>(`/conversations?${params.toString()}`);
      assertConversationList(items, { projectId, workspaceId: null });
      if (activeScopeKeyRef.current === requestedScope) setConversations(items);
      draftRef.current?.focus();
    } catch (e) {
      if (activeScopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      projectConversationStartRef.current = false;
      setCreatingConversation(false);
    }
  }

  function openProjectRun(projectId: string, runId: string) {
    setMobileNavOpen(false);
    conversationOpenRequestRef.current += 1;
    conversationListRequestRef.current += 1;
    activeScopeKeyRef.current = `${projectId}:`;
    activeRef.current = null;
    setActive(null);
    setActiveConversation(null);
    setConversationScope(null);
    setMessages([]);
    setHasMoreMessages(false);
    setLoadingMessages(false);
    setLoadingOlderMessages(false);
    setScopeProjectId(projectId);
    setScopeWorkspaceId(null);
    setDraft(draftsByKeyRef.current[`scope:${projectId}:`] || "");
    setConversations([]);
    setLoadingMoreConversations(false);
    setShowArchived(false);
    setFocusedAgentRun(runId);
    setView("agents");
  }

  async function openProjectConversation(projectId: string, projectName: string, conversation: { id: string; title: string; updated_at?: string; workspace_id?: string | null }) {
    setMobileNavOpen(false);
    if (busy) return;
    shouldAutoScrollRef.current = true;
    setShowJumpToLatest(false);
    if (projectName) setProjectNames(previous => ({ ...previous, [projectId]: projectName }));
    const workspaceId = conversation.workspace_id ?? null;
    const requestedScope = `${projectId}:${workspaceId || ""}`;
    activeScopeKeyRef.current = requestedScope;
    conversationListRequestRef.current += 1;
    setLoadingMoreConversations(false);
    const requestId = ++conversationOpenRequestRef.current;
    setScopeProjectId(projectId);
    setScopeWorkspaceId(workspaceId);
    setConversationScope({ projectId, workspaceId });
    activeRef.current = conversation.id;
    setActiveConversation({ ...conversation, project_id: projectId, workspace_id: workspaceId });
    setActive(conversation.id);
    setMessages([]);
      setHasMoreMessages(false);
      setLoadingOlderMessages(false);
    setConversations([]);
    setLoadingMessages(true);
    setError("");
    setSearch("");
    setView("chat");
    try {
      const params = new URLSearchParams({ limit: "100", project_id: projectId });
      if (workspaceId) params.set("workspace_id", workspaceId);
      const rows = await request<Message[]>(`/conversations/${encodeURIComponent(conversation.id)}/messages?${params.toString()}`);
      assertMessageList(rows);
      if (requestId !== conversationOpenRequestRef.current || activeScopeKeyRef.current !== requestedScope) return;
      setMessages(rows);
      setHasMoreMessages(rows.length === 100);
      setLoadingOlderMessages(false);
      setDraft(draftsByKeyRef.current[`conversation:${conversation.id}`] || "");
      const listParams = new URLSearchParams({ limit: "100", project_id: projectId });
      if (workspaceId) listParams.set("workspace_id", workspaceId);
      const items = await request<Conversation[]>(`/conversations?${listParams.toString()}`);
      assertConversationList(items, { projectId, workspaceId });
      if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) setConversations(items);
    } catch (e) {
      if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) {
        setError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) setLoadingMessages(false);
    }
  }

  async function applyConversationalActions(actions: Array<Record<string, unknown>>) {
    for (const action of actions) {
      if (action.type === "open_url" && action.url === "https://github.com/new") {
        window.open("https://github.com/new", "_blank", "noopener,noreferrer");
        continue;
      }
      if (action.type === "select_project") {
        if (typeof action.project_id !== "string" || !action.project_id.trim()) continue;
        switchScope(action.project_id, null);
        setExpandedProjectId(action.project_id);
        setView("chat");
        try {
          const registry = await request<unknown>("/projects?status=active");
          assertProjectRegistry(registry);
          setProjects(registry.items);
          setProjectNames(previous => ({
            ...previous,
            ...Object.fromEntries(registry.items.map(project => [project.project_id, project.name])),
          }));
        } catch (e) {
          setError(e instanceof Error ? e.message : String(e));
        }
        continue;
      }
      if (action.type !== "open_conversation" ||
          typeof action.conversation_id !== "string" || !action.conversation_id.trim()) continue;
      const projectId = typeof action.project_id === "string" && action.project_id ? action.project_id : null;
      const workspaceId = typeof action.workspace_id === "string" && action.workspace_id ? action.workspace_id : null;
      if (workspaceId && !projectId) {
        setError("Evo returned a workspace conversation without its project scope.");
        continue;
      }
      const scope: ConversationScope = { projectId, workspaceId };
      const requestedScope = `${projectId || "global"}:${workspaceId || ""}`;
      activeScopeKeyRef.current = requestedScope;
      conversationListRequestRef.current += 1;
      const requestId = ++conversationOpenRequestRef.current;
      setScopeProjectId(projectId);
      setScopeWorkspaceId(workspaceId);
      setConversationScope(scope);
      activeRef.current = action.conversation_id;
      setActive(action.conversation_id);
      setActiveConversation({
        id: action.conversation_id,
        title: typeof action.title === "string" && action.title.trim() ? action.title : "Conversation",
        project_id: projectId,
        workspace_id: workspaceId,
      });
      setMessages([]);
      setConversations([]);
      setLoadingMessages(true);
      setView("chat");
      setSearch("");
      setError("");
      try {
        const params = new URLSearchParams({ limit: "100", offset: "0" });
        if (projectId) params.set("project_id", projectId);
        if (workspaceId) params.set("workspace_id", workspaceId);
        const rows = await request<Message[]>(`/conversations/${encodeURIComponent(action.conversation_id)}/messages?${params.toString()}`);
        assertMessageList(rows);
        if (requestId !== conversationOpenRequestRef.current || activeScopeKeyRef.current !== requestedScope) continue;
        setMessages(rows);
        setHasMoreMessages(rows.length === 100);
        const listParams = new URLSearchParams({ limit: "100" });
        if (projectId) listParams.set("project_id", projectId);
        if (workspaceId) listParams.set("workspace_id", workspaceId);
        const items = await request<Conversation[]>(`/conversations?${listParams.toString()}`);
        assertConversationList(items, scope);
        if (requestId !== conversationOpenRequestRef.current || activeScopeKeyRef.current !== requestedScope) continue;
        setConversations(items);
        const selected = items.find(item => item.id === action.conversation_id);
        if (selected) setActiveConversation(selected);
        setDraft(draftsByKeyRef.current[`conversation:${action.conversation_id}`] || "");
        setMobileNavOpen(false);
      } catch (e) {
        if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) {
          setError(e instanceof Error ? e.message : String(e));
        }
      } finally {
        if (requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope) setLoadingMessages(false);
      }
    }
  }

  async function openOriginatingConversation(projectId: string, conversationId: string) {
    if (busy) {
      setError("Wait for the current chat response to finish before returning to its originating conversation.");
      return;
    }
    try {
      const workspaceResult = await request<unknown>(`/workspaces?project_id=${encodeURIComponent(projectId)}`);
      const workspaceItems = workspaceResult && typeof workspaceResult === "object" && !Array.isArray(workspaceResult)
        ? (workspaceResult as Record<string, unknown>).items
        : null;
      if (!Array.isArray(workspaceItems) || workspaceItems.some(item =>
        !item || typeof item !== "object" || Array.isArray(item) ||
        typeof (item as Record<string, unknown>).workspace_id !== "string" ||
        (item as Record<string, unknown>).project_id !== projectId) ||
        new Set(workspaceItems.map(item => (item as Record<string, unknown>).workspace_id)).size !== workspaceItems.length) {
        throw new Error("Project workspace lookup returned invalid, duplicate, or out-of-scope records.");
      }
      const workspaceIds: Array<string | null> = [
        null,
        ...workspaceItems.map(item => (item as Record<string, string>).workspace_id),
      ];
      const conversationResults = await Promise.allSettled(workspaceIds.map(async workspaceId => {
        const query = new URLSearchParams({ limit: "100", project_id: projectId, include_archived: "true" });
        if (workspaceId) query.set("workspace_id", workspaceId);
        const items = await request<Conversation[]>(`/conversations?${query.toString()}`);
        assertConversationList(items, { projectId, workspaceId });
        return items;
      }));
      const matches = conversationResults.flatMap(result =>
        result.status === "fulfilled" ? result.value.filter(item => item.id === conversationId) : [],
      );
      if (matches.length > 1) {
        throw new Error("The originating conversation appeared in multiple project scopes; refusing to guess its owner.");
      }
      if (matches.length === 0) {
        const failedScopes = conversationResults.filter(result => result.status === "rejected").length;
        throw new Error(failedScopes > 0
          ? "The originating conversation could not be resolved because one or more project scopes could not be loaded."
          : "The originating conversation is not available in the project's current conversation history.");
      }
      const conversation = matches[0];
      const projectName = projectNames[projectId] || projects.find(item => item.project_id === projectId)?.name || "Project";
      await openProjectConversation(projectId, projectName, conversation);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  const healthInFlight = useRef(false);
  const refreshHealth = useCallback(async () => {
    if (healthInFlight.current) return;
    healthInFlight.current = true;
    try {
      const info = await request<Health>("/health");
      setHealth(info);
      setStatus("connected");
      return info;
    } catch {
      setHealth(null);
      setStatus("offline");
      return null;
    } finally {
      healthInFlight.current = false;
    }
  }, []);

  const refreshConnections = useCallback(async () => {
    try {
      setConnections(await request<ModelConnections>("/hardware/model-connections"));
      setConnectionError("");
    } catch (e) {
      setConnectionError(e instanceof Error ? e.message : String(e));
    }
  }, []);
  const connectModel = useCallback(async (endpoint: string, modelId: string) => {
    if (!window.confirm("Connect Evo chat to " + modelId + "?\n\nEndpoint: " + endpoint +
      "\n\nThis changes the active model for this backend session only; restarting the backend restores its configured provider.")) return;
    setConnectionBusy(true);setConnectionError("");
    try {
      await request("/hardware/model-connections/connect", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ endpoint, model_id: modelId, confirmed: true }),
      });
      await refreshHealth();
      await refreshConnections();
    } catch (e) {
      setConnectionError(e instanceof Error ? e.message : String(e));
    } finally {
      setConnectionBusy(false);
    }
  }, [refreshHealth, refreshConnections]);

  useEffect(() => {
    void refreshHealth();
    const interval = window.setInterval(() => { void refreshHealth(); }, 15000);
    const onFocus = () => { void refreshHealth(); };
    window.addEventListener("focus", onFocus);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", onFocus);
    };
  }, [refreshHealth]);

  useEffect(() => {
    let alive = true;
    let debounce: number | undefined;
    const requestedScope = `${scopeProjectId || "global"}:${scopeWorkspaceId || ""}`;
    const onFocus = () => {
      if (debounce !== undefined) {
        window.clearTimeout(debounce);
        debounce = undefined;
      }
      void refreshConversations().catch(error => {
        if (alive && activeScopeKeyRef.current === requestedScope) {
          setError(error instanceof Error ? error.message : String(error));
        }
      });
    };
    window.addEventListener("focus", onFocus);
    if (search.trim()) {
      debounce = window.setTimeout(() => {
        if (!alive) return;
        debounce = undefined;
        refreshConversations().catch(error => {
          if (alive && activeScopeKeyRef.current === requestedScope) {
            setError(error instanceof Error ? error.message : String(error));
          }
        });
      }, 180);
    } else {
      // Scope changes must refresh immediately; a zero-delay timeout can be
      // dropped when React re-runs this effect during the same update batch.
      void refreshConversations().catch(error => {
        if (alive && activeScopeKeyRef.current === requestedScope) {
          setError(error instanceof Error ? error.message : String(error));
        }
      });
    }
    return () => {
      alive = false;
      if (debounce !== undefined) window.clearTimeout(debounce);
      window.removeEventListener("focus", onFocus);
      // Invalidate in-flight requests immediately when search or scope changes,
      // not only after the replacement request's debounce expires.
      conversationListRequestRef.current += 1;
      setLoadingMoreConversations(false);
    };
  }, [refreshConversations, search, scopeProjectId, scopeWorkspaceId]);

  useEffect(() => {
    let alive = true;
    setScopeLoading(true);
    request<unknown>("/projects?status=active")
      .then(result => {
        assertProjectRegistry(result);
        if (!alive) return;
        const available = result.items;
        setProjects(available);
        // Keep names for projects that disappear from the active list so an
        // already-open conversation can continue to identify its original scope.
        setProjectNames(previous => ({ ...previous, ...Object.fromEntries(available.map(project => [project.project_id, project.name])) }));
        if (scopeProjectId && !available.some(project => project.project_id === scopeProjectId)) {
          activeScopeKeyRef.current = "global:";
          conversationListRequestRef.current += 1;
          setLoadingMoreConversations(false);
          setScopeProjectId(null);
          setScopeWorkspaceId(null);
          setConversations([]);
        }
      })
      .catch(e => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (alive) setScopeLoading(false);
      });
    return () => { alive = false; };
  }, [scopeProjectId]);

  useEffect(() => {
    let alive = true;
    if (!scopeProjectId) {
      setWorkspaces([]);
      setScopeWorkspaceId(null);
      setWorkspaceLoading(false);
      return () => { alive = false; };
    }
    setWorkspaceLoading(true);
    request<unknown>(`/workspaces?project_id=${encodeURIComponent(scopeProjectId)}&status=active`)
      .then(result => {
        assertWorkspaceRegistry(result, scopeProjectId);
        if (!alive) return;
        const available = result.items;
        setWorkspaces(available);
        setWorkspaceNames(previous => ({ ...previous, ...Object.fromEntries(available.map(workspace => [workspace.workspace_id, workspace.name])) }));
        if (scopeWorkspaceId && !available.some(item => item.workspace_id === scopeWorkspaceId)) {
          setScopeWorkspaceId(null);
          activeScopeKeyRef.current = `${scopeProjectId}:`;
          conversationListRequestRef.current += 1;
          setLoadingMoreConversations(false);
        }
      })
      .catch(e => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (alive) setWorkspaceLoading(false);
      });
    return () => { alive = false; };
  }, [scopeProjectId, scopeWorkspaceId]);

  useLayoutEffect(() => {
    const anchor = transcriptAnchorRef.current;
    if (!anchor) return;
    const transcript = transcriptRef.current;
    if (transcript) {
      transcript.scrollTop = anchor.scrollTop + (transcript.scrollHeight - anchor.scrollHeight);
    }
    transcriptAnchorRef.current = null;
  }, [messages]);

  useEffect(() => {
    if (preserveTranscriptPositionRef.current) {
      preserveTranscriptPositionRef.current = false;
      return;
    }
    if (shouldAutoScrollRef.current) {
      endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages, busy]);

  useEffect(() => {
    if (!conversationDialogOpen) return;
    const dialog = conversationDialogRef.current;
    const focusableSelector = 'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])';
    const focusable = dialog?.querySelectorAll<HTMLElement>(focusableSelector);
    (dialog?.querySelector<HTMLElement>('[autofocus]') || focusable?.[0])?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (!conversationActionBusyRef.current) setConversationDialog(null);
        event.preventDefault();
        return;
      }
      if (event.key !== "Tab") return;
      const items = dialog?.querySelectorAll<HTMLElement>(focusableSelector);
      if (!items?.length) {
        event.preventDefault();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && (document.activeElement === first || !dialog?.contains(document.activeElement))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !dialog?.contains(document.activeElement))) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      const opener = conversationDialogOpenerRef.current;
      if (opener?.isConnected) opener.focus();
      else newConversationButtonRef.current?.focus();
      conversationDialogOpenerRef.current = null;
    };
  }, [conversationDialogOpen]);

  useEffect(() => {
    if (!mobileNavOpen) return;
    const firstFocusable = mobileNavRef.current?.querySelector<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href]');
    firstFocusable?.focus();
    return () => { mobileNavToggleRef.current?.focus(); };
  }, [mobileNavOpen]);

  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      if (mobileNavOpen && event.key === "Tab") {
        const drawerItems = mobileNavRef.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])',
        );
        // The close toggle sits in the top bar outside the drawer, but remains
        // above the backdrop. Include it as the final focus stop so keyboard
        // users can close the drawer without relying on Escape.
        const focusable = [
          ...(drawerItems ? Array.from(drawerItems) : []),
          ...(mobileNavToggleRef.current ? [mobileNavToggleRef.current] : []),
        ];
        if (focusable.length) {
          const first = focusable[0];
          const last = focusable[focusable.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
          }
        } else {
          event.preventDefault();
        }
        return;
      }
      if (event.key === "Escape" && mobileNavOpen) {
        setMobileNavOpen(false);
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (!busy && !creatingConversation && !conversationDialogOpen && !conversationActionBusy) void createConversation();
      }
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, [busy, creatingConversation, conversationDialogOpen, conversationActionBusy, createConversation, mobileNavOpen]);

  async function send() {
    const text = draft.trim();
    if (!text || busy || creatingConversation || exportingConversation) return;
    if (activeRef.current && turnRecoveryConversationIds[activeRef.current] && !window.confirm("The previous request was accepted, but its response stream was interrupted. Evo may still be finishing it. Check the conversation before resending to avoid duplicate work. Send another message anyway?")) return;
    shouldAutoScrollRef.current = true;
    setShowJumpToLatest(false);
    let draftStorageKey = active ? `conversation:${active}` : `scope:${scopeKey}`;
    setError("");
    const turnScope = activeConversationScopeRef.current || { projectId: scopeProjectId, workspaceId: scopeWorkspaceId };
    const requestedScope = scopeKeyFor(turnScope);
    let conversationId = activeRef.current;
    let shouldRefreshConversations = false;
    let streamAccepted = false;
    let streamCompleted = false;
    let serverReportedTurnError = false;
    let controlActions: Array<Record<string, unknown>> = [];
    const isCurrentTurn = () => activeRef.current === conversationId &&
      scopeKeyFor(activeConversationScopeRef.current || turnScope) === requestedScope;
    setBusy(true);
    setTurnPhase("sending");
    try {
      if (!conversationId) {
        const created = validateCreatedConversation(await request<Conversation>("/conversations", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(scopeBodyFor(turnScope)),
        }), turnScope);
        if (activeScopeKeyRef.current !== scopeKey) return;
        conversationId = created.id;
        activeRef.current = conversationId;
        setConversationScope({
          projectId: created.project_id !== undefined ? created.project_id : turnScope.projectId,
          workspaceId: created.workspace_id !== undefined ? created.workspace_id : turnScope.workspaceId,
        });
        setActiveConversation(created);
        setActive(conversationId);
        // The first turn creates its conversation lazily. Move the existing
        // scope draft to that durable conversation key before attempting chat.
        draftStorageKey = `conversation:${conversationId}`;
        shouldRefreshConversations = true;
        draftsByKeyRef.current[draftStorageKey] = text;
        delete draftsByKeyRef.current[`scope:${scopeKey}`];
        persistDrafts(draftsByKeyRef.current, draftStorageKey);
      }
      const response = await fetch(API + "/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream",
          "X-Evo-Request": "1",
        },
        body: JSON.stringify({ conversation_id: conversationId, message: text, ...scopeBodyFor(turnScope) }),
      });
      if (!response.ok || !response.body) {
        let detail = "Chat request failed";
        try { const body = await response.json(); detail = body.detail || detail; } catch { /* ignore */ }
        throw new Error(detail);
      }
      // Keep the persisted composer draft until the API accepts the turn. A
      // connection or request failure before this point must not lose user text.
      streamAccepted = true;
      if (turnRecoveryConversationIds[conversationId]) markTurnRecovery(conversationId, false);
      setTurnPhase("waiting");
      shouldRefreshConversations = true;
      setDraft("");
      draftsByKeyRef.current[draftStorageKey] = "";
      if (conversationId) draftsByKeyRef.current[`conversation:${conversationId}`] = "";
      persistDrafts(draftsByKeyRef.current);
      setMessages(previous => [...previous,
        { client_id: crypto.randomUUID(), role: "user", content: text },
        { client_id: crypto.randomUUID(), role: "assistant", content: "" },
      ]);
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      const handleFrame = (frame: string) => {
        const event = parseSseFrame(frame);
        if (!event) return;
        if (event.event === "start") {
          if (!isRecord(event.data) || event.data.conversation_id !== conversationId) throw new Error("Chat stream started with a mismatched conversation identity.");
          setTurnPhase("waiting");
        } else if (event.event === "token") {
          setTurnPhase("streaming");
          const token = typeof event.data === "string" ? event.data : String(event.data ?? "");
          setMessages(previous => {
            if (!isCurrentTurn()) return previous;
            const next = [...previous];
            const last = next[next.length - 1];
            if (last?.role === "assistant") next[next.length - 1] = { ...last, content: last.content + token };
            return next;
          });
        } else if (event.event === "complete") {
          const data = event.data;
          if (!isRecord(data) || data.conversation_id !== conversationId ||
            !["elapsed_seconds", "ttft_seconds", "prompt_tokens", "completion_tokens", "tokens_per_second"].every(key =>
              data[key] === null || (typeof data[key] === "number" && Number.isFinite(data[key]) && (data[key] as number) >= 0)) ||
            (data.finish_reason !== null && typeof data.finish_reason !== "string") || typeof data.truncated !== "boolean" ||
            (data.control_actions !== undefined && (!Array.isArray(data.control_actions) ||
              data.control_actions.some(action => !isRecord(action) || typeof action.type !== "string")))) {
            throw new Error("Chat completion returned invalid or mismatched turn metadata.");
          }
          controlActions = Array.isArray(data.control_actions) ? data.control_actions as Array<Record<string, unknown>> : [];
          streamCompleted = true;
          const completion: TurnCompletion = {
            elapsed_seconds: data.elapsed_seconds as number | null,
            ttft_seconds: data.ttft_seconds as number | null,
            prompt_tokens: data.prompt_tokens as number | null,
            completion_tokens: data.completion_tokens as number | null,
            tokens_per_second: data.tokens_per_second as number | null,
            finish_reason: data.finish_reason as string | null,
            truncated: data.truncated,
          };
          setMessages(previous => {
            if (!isCurrentTurn()) return previous;
            const next = [...previous];
            const last = next[next.length - 1];
            if (last?.role === "assistant") next[next.length - 1] = { ...last, completion };
            return next;
          });
        } else if (event.event === "error") {
          serverReportedTurnError = true;
          const data = event.data as { message?: string };
          throw new Error(data?.message || "Evo encountered an error");
        }
      };
      while (true) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const frames = buffer.split(/\r?\n\r?\n/);
        buffer = frames.pop() || "";
        for (const frame of frames) handleFrame(frame);
        if (done) break;
      }
      if (buffer.trim()) handleFrame(buffer);
      if (conversationId) markTurnRecovery(conversationId, streamAccepted && !streamCompleted);
      // Reconcile with the durable transcript after the stream closes. The
      // database is authoritative if a provider emits unusual chunk framing.
      if (conversationId && activeRef.current === conversationId) {
        const reassigned = controlActions.find(action =>
          action.type === "open_conversation" && action.conversation_id === conversationId);
        const reconciliationScope = reassigned ? {
          projectId: typeof reassigned.project_id === "string" ? reassigned.project_id : null,
          workspaceId: typeof reassigned.workspace_id === "string" ? reassigned.workspace_id : null,
        } : turnScope;
        const params = scopeParamsFor(reconciliationScope);
        const suffix = params.toString() ? `?${params.toString()}` : "";
        const persisted = await request<unknown>(`/conversations/${encodeURIComponent(conversationId)}/messages${suffix}`);
        assertMessageList(persisted);
        const persistedMessages = persisted as Message[];
        const latestUserIndex = persistedMessages.map(message => message.role).lastIndexOf("user");
        const hasSavedResponse = latestUserIndex >= 0 && persistedMessages.slice(latestUserIndex + 1).some(message => message.role === "assistant");
        if (hasSavedResponse) markTurnRecovery(conversationId, false);
        if (isCurrentTurn()) setMessages(current => {
          const completion = [...current].reverse().find(message => message.role === "assistant")?.completion;
          const next = persistedMessages;
          const lastAssistant = [...next].reverse().find(message => message.role === "assistant");
          if (completion && lastAssistant) lastAssistant.completion = completion;
          return next;
        });
      }
      if (controlActions.length) await applyConversationalActions(controlActions);
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      if (isCurrentTurn()) setError(message);
      if (streamAccepted && !streamCompleted && !serverReportedTurnError && conversationId) markTurnRecovery(conversationId, true);
      setMessages(previous => {
        if (!isCurrentTurn()) return previous;
        const next = [...previous];
        if (next[next.length - 1]?.role === "assistant" && !next[next.length - 1].content) next.pop();
        return next;
      });
    } finally {
      setBusy(false);
      setTurnPhase("idle");
      if (shouldRefreshConversations && isCurrentTurn()) refreshConversations().catch(error => {
        if (isCurrentTurn()) setError(error instanceof Error ? error.message : String(error));
      });
    }
  }

  async function checkInterruptedTurn() {
    const conversationId = activeRef.current;
    if (!conversationId || !turnRecoveryConversationIds[conversationId] || turnRecoveryBusy) return;
    setTurnRecoveryBusy(true);
    try {
      const conversationScope = activeConversationScopeRef.current || { projectId: scopeProjectId, workspaceId: scopeWorkspaceId };
      const params = scopeParamsFor(conversationScope);
      const status = await request<unknown>(`/conversations/${encodeURIComponent(conversationId)}/turn-status?${params.toString()}`);
      if (!isRecord(status) || status.conversation_id !== conversationId || typeof status.active !== "boolean") {
        throw new Error("Conversation turn status returned invalid identity or activity evidence.");
      }
      if (status.active) {
        setError("Evo is still processing this accepted request. Check again after it finishes; do not resend yet.");
        return;
      }
      params.set("limit", "100");
      params.set("offset", "0");
      const rows = await request<unknown>(`/conversations/${encodeURIComponent(conversationId)}/messages?${params.toString()}`);
      assertMessageList(rows);
      if (activeRef.current !== conversationId) return;
      setMessages(rows);
      const latestUserIndex = rows.map(message => message.role).lastIndexOf("user");
      const hasSavedResponse = latestUserIndex >= 0 && rows.slice(latestUserIndex + 1).some(message => message.role === "assistant");
      if (hasSavedResponse) {
        markTurnRecovery(conversationId, false);
        setError("");
      } else {
        setError("No completed assistant response is saved, and the request is no longer active. Review the transcript before deciding whether to retry.");
      }
    } catch (e) {
      if (activeRef.current === conversationId) setError(e instanceof Error ? e.message : String(e));
    } finally {
      setTurnRecoveryBusy(false);
    }
  }

  function openConversationDialog(kind: "rename" | "delete", conversation: Conversation) {
    conversationDialogOpenerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setConversationDialog({ kind, conversation, title: conversation.title });
  }

  async function submitConversationDialog() {
    const dialog = conversationDialog;
    if (!dialog || conversationActionBusy || (dialog.kind === "delete" && (busy || exportingConversation))) return;
    const title = dialog.title.trim();
    if (dialog.kind === "rename" && (!title || title === dialog.conversation.title)) {
      setConversationDialog(null);
      return;
    }
    setConversationActionBusy(true);
    try {
      const fallbackScope = activeRef.current === dialog.conversation.id && activeConversationScopeRef.current
        ? activeConversationScopeRef.current
        : { projectId: scopeProjectId, workspaceId: scopeWorkspaceId };
      const conversationScope = {
        projectId: dialog.conversation.project_id !== undefined ? dialog.conversation.project_id : fallbackScope.projectId,
        workspaceId: dialog.conversation.workspace_id !== undefined ? dialog.conversation.workspace_id : fallbackScope.workspaceId,
      };
      const params = scopeParamsFor(conversationScope);
      const suffix = params.toString() ? `?${params.toString()}` : "";
      const path = `/conversations/${encodeURIComponent(dialog.conversation.id)}${suffix}`;
      if (dialog.kind === "rename") {
        const result = await request<unknown>(path, {
          method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title }),
        });
        assertConversationRenameResult(result, dialog.conversation.id, title);
        setActiveConversation(current => current?.id === dialog.conversation.id ? { ...current, title } : current);
      } else {
        await request(path, { method: "DELETE" });
        markTurnRecovery(dialog.conversation.id, false);
        if (activeRef.current === dialog.conversation.id) {
          // Invalidate pending transcript/export work before clearing the deleted conversation.
          activeRef.current = null;
          conversationOpenRequestRef.current += 1;
          setLoadingMessages(false);
          delete draftsByKeyRef.current[`conversation:${dialog.conversation.id}`];
          persistDrafts(draftsByKeyRef.current);
          setDraft(draftsByKeyRef.current[`scope:${scopeKey}`] || "");
          setConversationScope(null);
          setActiveConversation(null);
          setActive(null);
          setMessages([]);
          setHasMoreMessages(false);
          setLoadingOlderMessages(false);
          setCopied(null);
        }
      }
      setConversationDialog(null);
      await refreshConversations();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setConversationActionBusy(false);
    }
  }

  async function moveConversationToProject(conversation: Conversation, targetProjectId: string | null) {
    if (conversationActionBusy || busy || exportingConversation) return;
    const sourceScope = {
      projectId: conversation.project_id ?? null,
      workspaceId: conversation.workspace_id ?? null,
    };
    const params = scopeParamsFor(sourceScope);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    setConversationActionBusy(true);
    setConversationActionMenu(null);
    try {
      const result = await request<unknown>(`/conversations/${encodeURIComponent(conversation.id)}/move${suffix}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: targetProjectId }),
      });
      if (!isRecord(result) || result.id !== conversation.id ||
          (result.project_id ?? null) !== targetProjectId || result.workspace_id !== null) {
        throw new Error("Conversation move returned an unexpected destination.");
      }
      if (activeRef.current === conversation.id) {
        activeRef.current = null;
        conversationOpenRequestRef.current += 1;
        setLoadingMessages(false);
        setActive(null);
        setActiveConversation(null);
        setConversationScope(null);
        setMessages([]);
        setHasMoreMessages(false);
        setLoadingOlderMessages(false);
        setCopied(null);
      }
      if (targetProjectId) setExpandedProjectId(targetProjectId);
      const destinationScopeKey = `${targetProjectId || "global"}:`;
      const scopeChanges = destinationScopeKey !== activeScopeKeyRef.current;
      switchScope(targetProjectId, null);
      setView("chat");
      if (!scopeChanges) await refreshConversations();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setConversationActionBusy(false);
    }
  }

  async function setConversationArchived(conversation: Conversation, archived: boolean) {
    if (conversationActionBusy || busy) return;
    setConversationActionMenu(null);
    const fallbackScope = activeRef.current === conversation.id && activeConversationScopeRef.current
      ? activeConversationScopeRef.current
      : { projectId: scopeProjectId, workspaceId: scopeWorkspaceId };
    const conversationScope = {
      projectId: conversation.project_id !== undefined ? conversation.project_id : fallbackScope.projectId,
      workspaceId: conversation.workspace_id !== undefined ? conversation.workspace_id : fallbackScope.workspaceId,
    };
    const params = scopeParamsFor(conversationScope);
    const suffix = params.toString() ? `?${params.toString()}` : "";
    setConversationActionBusy(true);
    try {
      const result = await request<unknown>(`/conversations/${encodeURIComponent(conversation.id)}/${archived ? "archive" : "restore"}${suffix}`, { method: "POST" });
      assertConversationArchiveResult(result, conversation.id, archived);
      if (!archived && showArchived) setShowArchived(false);
      if (activeRef.current === conversation.id && !archived) {
        setActiveConversation(current => current?.id === conversation.id ? { ...current, archived_at: null } : current);
      }
      if (activeRef.current === conversation.id && archived) {
        // Close the archived transcript and return the composer to the selected destination.
        activeRef.current = null;
        conversationOpenRequestRef.current += 1;
        setLoadingMessages(false);
        setDraft(draftsByKeyRef.current[`scope:${scopeKey}`] || "");
        setActive(null);
        setActiveConversation(null);
        setConversationScope(null);
        setMessages([]);
        setHasMoreMessages(false);
        setLoadingOlderMessages(false);
        setCopied(null);
      }
      await refreshConversations();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setConversationActionBusy(false);
    }
  }
  async function copyMessage(key: string, content: string) {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(key);
      window.setTimeout(() => setCopied(current => current === key ? null : current), 1400);
    } catch { setError("Clipboard access was denied by the browser."); }
  }

  async function exportActiveConversation() {
    const conversation = activeConversation;
    const conversationId = activeRef.current;
    const conversationScope = activeConversationScopeRef.current;
    if (!conversation || !conversationId || !conversationScope || exportingConversation || busy) return;
    const exportRequestId = conversationOpenRequestRef.current;
    const isCurrentExport = () =>
      activeRef.current === conversationId &&
      conversationOpenRequestRef.current === exportRequestId &&
      scopeKeyFor(activeConversationScopeRef.current || conversationScope) === scopeKeyFor(conversationScope);
    setExportingConversation(true);
    setError("");
    try {
      const params = scopeParamsFor(conversationScope);
      const pages: Message[][] = [];
      let beforeId: number | null = null;
      let messageCount = 0;
      while (true) {
        // Stop paging as soon as navigation makes this export stale.
        if (!isCurrentExport()) return;
        const pageParams = new URLSearchParams(params);
        pageParams.set("limit", "500");
        if (beforeId !== null) pageParams.set("before_id", String(beforeId));
        const page = await request<unknown>(
          `/conversations/${encodeURIComponent(conversationId)}/messages?${pageParams.toString()}`,
        );
        assertMessageList(page);
        if (!isCurrentExport()) return;
        if (page.length && beforeId !== null && page[page.length - 1].id! >= beforeId) {
          throw new Error("Conversation export pagination returned overlapping message IDs.");
        }
        if (messageCount + page.length > 1_000_000) {
          throw new Error("This conversation exceeds the export safety limit.");
        }
        if (page.length) {
          pages.push(page);
          messageCount += page.length;
          beforeId = page[0].id!;
        }
        if (page.length < 500) break;
      }
      if (!isCurrentExport()) return;
      // Each API page is chronological; pages themselves arrive newest first.
      const messages = pages.reverse().flat();
      const heading = [
        `# ${conversation.title}`,
        "",
        `- Exported: ${new Date().toISOString()}`,
        `- Scope: ${conversationScope.projectId ? projectNames[conversationScope.projectId] || "Project" : "Global"}${conversationScope.workspaceId ? ` · ${workspaceNames[conversationScope.workspaceId] || "Workspace"}` : ""}`,
        `- Messages: ${messages.length}`,
        "",
        "---",
        "",
      ];
      const body = messages.map(message => {
        const parsedTimestamp = message.created_at ? new Date(message.created_at) : null;
        const timestamp = parsedTimestamp && !Number.isNaN(parsedTimestamp.getTime())
          ? parsedTimestamp.toISOString()
          : "Timestamp unavailable";
        return `## ${message.role === "user" ? "You" : "Evo"} · ${timestamp}\n\n${message.content}`;
      });
      const markdown = [...heading, ...body].join("\n");
      const filename = conversation.title.trim().toLowerCase()
        .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 64) || "conversation";
      const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${filename}.md`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      if (isCurrentExport()) setError(e instanceof Error ? e.message : String(e));
    } finally {
      setExportingConversation(false);
    }
  }

  // Breadcrumb scope honesty: only chat, agents, and memory consume project or
  // workspace scope (see the view wiring below); other views must not claim one.
  const headerScopeAware = view === "chat" || view === "agents" || view === "memory";
  const headerProjectId = view === "chat" && active ? activeConversationScope?.projectId ?? null : headerScopeAware ? scopeProjectId : null;
  const headerWorkspaceId = view === "chat" && active ? activeConversationScope?.workspaceId ?? null : headerScopeAware ? scopeWorkspaceId : null;
  const headerIsGlobal = view === "chat" && (active ? activeConversationScope !== null && !activeConversationScope.projectId : !scopeProjectId);
  const headerWorkspaceName = headerWorkspaceId ? workspaceNames[headerWorkspaceId] || workspaces.find(workspace => workspace.workspace_id === headerWorkspaceId)?.name || "Workspace" : null;
  // One sidebar history follows the selected project. Typing a search switches
  // that same list to global results across project and unassigned conversations.
  const globalConversations = conversations.filter(conversation => !conversation.project_id && !conversation.workspace_id);
  const visibleConversations = search.trim()
    ? conversations
    : scopeProjectId
      ? conversations.filter(conversation => conversation.project_id === scopeProjectId)
      : globalConversations;
  const activeConversationMatchesSidebarScope = Boolean(activeConversation &&
    (activeConversationScope?.projectId ?? activeConversation.project_id ?? null) === scopeProjectId &&
    (scopeProjectId !== null || !(activeConversationScope?.workspaceId ?? activeConversation.workspace_id)));
  const showPinnedActiveConversation = Boolean(!search.trim() && activeConversationMatchesSidebarScope &&
    activeConversation && !visibleConversations.some(conversation => conversation.id === activeConversation.id));
  const activeConversationScopeLabel = activeConversationScope
    ? [activeConversationScope.projectId ? projectNames[activeConversationScope.projectId] || projects.find(project => project.project_id === activeConversationScope.projectId)?.name || "Project" : "Global", activeConversationScope.workspaceId ? workspaceNames[activeConversationScope.workspaceId] || workspaces.find(workspace => workspace.workspace_id === activeConversationScope.workspaceId)?.name || "Workspace" : activeConversationScope.projectId ? "Project-wide" : null].filter(Boolean).join(" · ")
    : "";
  return <div className="app-shell">
    <aside ref={mobileNavRef} id="primary-navigation" role="navigation" aria-label="Primary navigation" className={`sidebar ${sidebarCollapsed ? "collapsed" : ""} ${mobileNavOpen ? "mobile-open" : ""}`}>
      <div className="brand"><div className="brand-mark">E</div><div><strong>Evo</strong><small>PERSONAL AI WORKSPACE</small></div></div>
      <section className="projects-navigation" aria-label="Projects">
        <div className="projects-navigation-heading">
          <span>PROJECTS</span>
          <button type="button" title="Create project" aria-label="Create project" onClick={() => { setProjectWizardSource("git"); setProjectWizardName(""); setProjectWizardGitRemote(""); setProjectWizardFolderPath(""); setProjectWizardError(""); setProjectWizardOpen(true); }}>＋</button>
        </div>
        <div className="project-navigation-list">
          {projects.map(project => {
            const expanded = expandedProjectId === project.project_id;
            const selected = scopeProjectId === project.project_id;
            return <div className={`project-navigation-item ${expanded ? "expanded" : ""} ${selected ? "selected" : ""}`} key={project.project_id}>
              <button type="button" className="project-navigation-trigger" disabled={(busy && !active) || scopeLoading} aria-expanded={expanded}
                aria-controls={`project-navigation-details-${project.project_id}`}
                onClick={() => {
                  const nextExpanded = expanded ? null : project.project_id;
                  setExpandedProjectId(nextExpanded);
                  if (!expanded) switchScope(project.project_id, null);
                }}>
                <span className="project-chevron" aria-hidden="true">{expanded ? "▾" : "▸"}</span>
                <span className="project-folder-icon" aria-hidden="true">▰</span>
                <span className="project-navigation-name">{project.name}</span>
                {selected && <span className="project-selected-dot" aria-label="Selected project"/>}
              </button>
              <button
                ref={projectActionMenu?.projectId === project.project_id ? projectActionMenuTriggerRef : undefined}
                type="button"
                className={`project-action-menu-trigger ${projectActionMenu?.projectId === project.project_id ? "open" : ""}`}
                aria-label={"Project actions for " + project.name}
                aria-haspopup="menu"
                aria-expanded={projectActionMenu?.projectId === project.project_id}
                title="Project actions"
                onClick={event => {
                  if (projectActionMenu?.projectId === project.project_id) {
                    setProjectActionMenu(null);
                    return;
                  }
                  const rect = event.currentTarget.getBoundingClientRect();
                  const menuWidth = 226;
                  const left = rect.right + 9 + menuWidth <= window.innerWidth
                    ? rect.right + 9
                    : Math.max(8, rect.left - menuWidth - 9);
                  setProjectActionMenu({ projectId: project.project_id, top: Math.max(8, Math.min(rect.top - 4, window.innerHeight - 178)), left });
                }}
              >···</button>
              {projectActionMenu?.projectId === project.project_id && createPortal(
                <div ref={projectActionMenuPopoverRef} style={{ top: projectActionMenu.top, left: projectActionMenu.left }} className="project-action-menu-popover project-action-menu-floating" role="menu" aria-label={"Actions for " + project.name}>
                  <button type="button" role="menuitem" onClick={() => { setProjectActionMenu(null); openProjectAction(project, "folder"); }}>Connect local folder…</button>
                  <button type="button" role="menuitem" onClick={() => { setProjectActionMenu(null); openProjectAction(project, "github"); }}>Connect GitHub repository…</button>
                  <button type="button" role="menuitem" onClick={() => { setProjectActionMenu(null); window.open("https://github.com/new", "_blank", "noopener,noreferrer"); openProjectAction(project, "github"); }}>Create GitHub repository…</button>
                  <div className="conversation-menu-divider" />
                  <button type="button" role="menuitem" className="project-delete-action" onClick={() => { setProjectActionMenu(null); openProjectDeleteDialog(project); }}>Delete project…</button>
                </div>,
                document.body
              )}
              {expanded && <div className="project-navigation-details" id={`project-navigation-details-${project.project_id}`}>
                <div className="project-navigation-actions">
                  <button type="button" onClick={() => { switchScope(project.project_id, null); setView("workspaces"); setMobileNavOpen(false); }}>Workspaces</button>
                  <button type="button" onClick={() => void startProjectConversation(project.project_id)} disabled={busy || creatingConversation}>＋ New chat</button>
                </div>

              </div>}
            </div>;
          })}
          {projects.length === 0 && <div className="project-navigation-empty">Create a project to keep its conversations together.</div>}
        </div>
      </section>
      <section className="conversations-navigation" aria-label="Conversations">
        <div className="conversations-navigation-heading">
          <button type="button" title="Conversations" aria-label="Conversations" aria-current={view === "chat" ? "page" : undefined} className={view === "chat" && scopeProjectId === null ? "selected" : ""} onClick={() => { setMobileNavOpen(false); switchScope(null, null); setExpandedProjectId(null); setView("chat"); setFocusedAgentRun(null); }}>CONVERSATIONS</button>
          <button ref={newConversationButtonRef} type="button" title="New conversation" aria-label="New conversation" disabled={busy || creatingConversation} onClick={() => { switchScope(null, null); setExpandedProjectId(null); setView("chat"); void createConversation({ projectId: null, workspaceId: null }); }}>＋</button>
        </div>
        <div className="conversation-history-toolbar">
          <div className="history-head"><span>{search.trim() ? "SEARCH RESULTS" : scopeProjectId ? "PROJECT CONVERSATIONS" : showArchived ? "ARCHIVED" : "CONVERSATIONS"}</span><button type="button" className="history-filter" aria-pressed={showArchived} onClick={() => { conversationListRequestRef.current += 1; setLoadingMoreConversations(false); setShowArchived(value => !value); }}>{showArchived ? "Show active" : "Archive"}</button><span>{visibleConversations.length + (showPinnedActiveConversation && !showArchived ? 1 : 0)}</span></div>
        <div className="search-wrap"><span aria-hidden="true">⌕</span><input aria-label="Search all conversations" value={search} onChange={e => { conversationListRequestRef.current += 1; setLoadingMoreConversations(false); setSearch(e.target.value); }} placeholder="Search all conversations…" />
          {search && <button type="button" className="search-clear-button" aria-label="Clear conversation search" onClick={() => { conversationListRequestRef.current += 1; setLoadingMoreConversations(false); setSearch(""); }}>×</button>}
        </div>
        <div className="history" role="region" aria-label={search.trim() ? "Search results across all conversations" : scopeProjectId ? "Project conversation history" : showArchived ? "Archived conversations" : "Conversation history"} aria-busy={loadingConversations || loadingMoreConversations}>
          {!showArchived && showPinnedActiveConversation && activeConversation && <div className="history-row active">
            <button className="history-item" aria-current="page" onClick={() => openConversation(activeConversation)}>
              <span className="history-title">{activeConversation.title}</span>
              <small>Currently open · {activeConversationScopeLabel || "Current conversation"}</small>
            </button>
            <div className="history-actions">
              <button
                ref={conversationActionMenu?.conversationId === activeConversation.id ? conversationActionMenuTriggerRef : undefined}
                type="button"
                className={`project-action-menu-trigger ${conversationActionMenu?.conversationId === activeConversation.id ? "open" : ""}`}
                aria-label={`Actions for ${activeConversation.title}`}
                aria-haspopup="menu"
                aria-expanded={conversationActionMenu?.conversationId === activeConversation.id}
                title="Conversation actions"
                disabled={conversationActionBusy}
                onClick={event => {
                  if (conversationActionMenu?.conversationId === activeConversation.id) {
                    setConversationActionMenu(null);
                    return;
                  }
                  const rect = event.currentTarget.getBoundingClientRect();
                  const menuWidth = 238;
                  const left = rect.right + 9 + menuWidth <= window.innerWidth
                    ? rect.right + 9
                    : Math.max(8, rect.left - menuWidth - 9);
                  setConversationActionMenu({ conversationId: activeConversation.id, top: Math.max(8, Math.min(rect.top - 4, window.innerHeight - 190)), left, showProjects: false });
                }}
              >···</button>
              {conversationActionMenu?.conversationId === activeConversation.id && createPortal(
                <div ref={conversationActionMenuPopoverRef} style={{ top: conversationActionMenu.top, left: conversationActionMenu.left }} className="project-action-menu-popover project-action-menu-floating conversation-action-menu" role="menu" aria-label={`Actions for ${activeConversation.title}`}>
                  <button type="button" role="menuitem" disabled={conversationActionBusy || active === activeConversation.id} onClick={() => void setConversationArchived(activeConversation, true)}>Archive</button>
                  <button type="button" role="menuitem" disabled={conversationActionBusy} onClick={() => { setConversationActionMenu(null); openConversationDialog("rename", activeConversation); }}>Rename…</button>
                  <button type="button" role="menuitem" disabled={conversationActionBusy || busy || exportingConversation} onClick={() => setConversationActionMenu(current => current ? { ...current, showProjects: !current.showProjects } : null)}>Move to project <span aria-hidden="true">›</span></button>
                  {conversationActionMenu.showProjects && <div className="conversation-project-destinations" role="group" aria-label="Move conversation to project">
                    <button type="button" role="menuitem" disabled={activeConversation.project_id === null || activeConversation.project_id === undefined} onClick={() => void moveConversationToProject(activeConversation, null)}>Global conversations</button>
                    {projects.map(project => <button key={project.project_id} type="button" role="menuitem" disabled={activeConversation.project_id === project.project_id} onClick={() => void moveConversationToProject(activeConversation, project.project_id)}>{project.name}</button>)}
                  </div>}
                  <div className="conversation-menu-divider" />
                  <button type="button" role="menuitem" className="conversation-delete-action" disabled={conversationActionBusy || (active === activeConversation.id && (busy || exportingConversation))} onClick={() => { setConversationActionMenu(null); openConversationDialog("delete", activeConversation); }}>Delete…</button>
                </div>,
                document.body
              )}
            </div>
          </div>}
          {visibleConversations.map(conversation => <div key={conversation.id} className={active === conversation.id ? "history-row active" : "history-row"}>
            <button className="history-item" aria-current={active === conversation.id ? "page" : undefined} onClick={() => openConversation(conversation)}>
              <span className="history-title">{conversation.title}</span>
              <small>{conversation.project_id ? (projectNames[conversation.project_id] || "Project conversation") + " · " : "Global · "}{formatConversationTime(conversation.updated_at)}</small>
            </button>
            <div className="history-actions">
              <button
                ref={conversationActionMenu?.conversationId === conversation.id ? conversationActionMenuTriggerRef : undefined}
                type="button"
                className={`project-action-menu-trigger ${conversationActionMenu?.conversationId === conversation.id ? "open" : ""}`}
                aria-label={`Actions for ${conversation.title}`}
                aria-haspopup="menu"
                aria-expanded={conversationActionMenu?.conversationId === conversation.id}
                title="Conversation actions"
                disabled={conversationActionBusy}
                onClick={event => {
                  if (conversationActionMenu?.conversationId === conversation.id) {
                    setConversationActionMenu(null);
                    return;
                  }
                  const rect = event.currentTarget.getBoundingClientRect();
                  const menuWidth = 238;
                  const left = rect.right + 9 + menuWidth <= window.innerWidth
                    ? rect.right + 9
                    : Math.max(8, rect.left - menuWidth - 9);
                  setConversationActionMenu({ conversationId: conversation.id, top: Math.max(8, Math.min(rect.top - 4, window.innerHeight - 190)), left, showProjects: false });
                }}
              >···</button>
              {conversationActionMenu?.conversationId === conversation.id && createPortal(
                <div ref={conversationActionMenuPopoverRef} style={{ top: conversationActionMenu.top, left: conversationActionMenu.left }} className="project-action-menu-popover project-action-menu-floating conversation-action-menu" role="menu" aria-label={`Actions for ${conversation.title}`}>
                  {!showArchived && <button type="button" role="menuitem" disabled={conversationActionBusy || active === conversation.id} onClick={() => void setConversationArchived(conversation, true)}>Archive</button>}
                  {showArchived && <button type="button" role="menuitem" disabled={conversationActionBusy} onClick={() => void setConversationArchived(conversation, false)}>Restore</button>}
                  <button type="button" role="menuitem" disabled={conversationActionBusy} onClick={() => { setConversationActionMenu(null); openConversationDialog("rename", conversation); }}>Rename…</button>
                  {!showArchived && <button type="button" role="menuitem" disabled={conversationActionBusy || busy || exportingConversation} onClick={() => setConversationActionMenu(current => current ? { ...current, showProjects: !current.showProjects } : null)}>Move to project <span aria-hidden="true">›</span></button>}
                  {conversationActionMenu.showProjects && <div className="conversation-project-destinations" role="group" aria-label="Move conversation to project">
                    <button type="button" role="menuitem" disabled={conversation.project_id === null || conversation.project_id === undefined} onClick={() => void moveConversationToProject(conversation, null)}>Global conversations</button>
                    {projects.map(project => <button key={project.project_id} type="button" role="menuitem" disabled={conversation.project_id === project.project_id} onClick={() => void moveConversationToProject(conversation, project.project_id)}>{project.name}</button>)}
                  </div>}
                  <div className="conversation-menu-divider" />
                  <button type="button" role="menuitem" className="conversation-delete-action" disabled={conversationActionBusy || (active === conversation.id && (busy || exportingConversation))} onClick={() => { setConversationActionMenu(null); openConversationDialog("delete", conversation); }}>Delete…</button>
                </div>,
                document.body
              )}
            </div>
          </div>)}
          {loadingConversations && <div className="history-empty" role="status">Updating conversations…</div>}
          {!loadingConversations && visibleConversations.length === 0 && (!showPinnedActiveConversation || showArchived) && <div className="history-empty" role="status">{showArchived ? "No archived conversations" : search ? "No matching conversations" : "Your conversations will appear here"}</div>}
          {visibleConversations.length > 0 && hasMoreConversations && <button type="button" className="history-load-more" onClick={() => void loadMoreConversations()} disabled={loadingMoreConversations} aria-live="polite">{loadingMoreConversations ? "Loading…" : "Load older conversations"}</button>}
        </div>
        </div>
      </section>
      <div className="nav-label">CAPABILITIES</div>
      <button className={"nav-item " + (view === "agents" ? "selected" : "")} title="Agents" aria-label="Agents and activity" aria-current={view === "agents" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setFocusedAgentRun(null); setView("agents"); }}><span className="nav-icon">⌘</span> Activity {view === "agents" && <span className="nav-current">OPEN</span>}</button>
      <button className={"nav-item " + (view === "memory" ? "selected" : "")} title="Memory" aria-label="Memory" aria-current={view === "memory" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setView("memory"); }}><span className="nav-icon">◈</span> Memory {view === "memory" && <span className="nav-current">OPEN</span>}</button>
      <div className="nav-label">LOCAL AI</div>
      <button className={"nav-item " + (view === "models" ? "selected" : "")} title="Models" aria-label="Models" aria-current={view === "models" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setView("models"); }}><span className="nav-icon">◉</span> Models {view === "models" && <span className="nav-current">OPEN</span>}</button>
      <button className={"nav-item " + (view === "hardware" ? "selected" : "")} title="Hardware" aria-label="Hardware" aria-current={view === "hardware" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setView("hardware"); }}><span className="nav-icon">▥</span> Hardware {view === "hardware" && <span className="nav-current">OPEN</span>}</button>
      <details className="sidebar-more-tools" open={SIDEBAR_MORE_TOOLS.includes(view)}>
        <summary><span className="sidebar-more-chevron">›</span><span>More tools</span><span className="sidebar-more-hint">{SIDEBAR_MORE_TOOLS.length}</span></summary>
        <div className="sidebar-more-items">
          <button className={"nav-item " + (view === "experiments" ? "selected" : "")} title="Experiments" aria-label="Experiments" aria-current={view === "experiments" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setView("experiments"); }}><span className="nav-icon">⌁</span> Experiments {view === "experiments" && <span className="nav-current">OPEN</span>}</button>
          <button className={"nav-item " + (view === "configurations" ? "selected" : "")} title="AI Configurations" aria-label="AI Configurations" aria-current={view === "configurations" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setView("configurations"); }}><span className="nav-icon">⧉</span> AI workflows {view === "configurations" && <span className="nav-current">OPEN</span>}</button>
          <button className={"nav-item " + (view === "workspaces" ? "selected" : "")} title="Workspaces" aria-label="Workspaces" aria-current={view === "workspaces" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setView("workspaces"); }}><span className="nav-icon">▦</span> Workspaces {view === "workspaces" && <span className="nav-current">OPEN</span>}</button>
        </div>
      </details>
      <div className="sidebar-utility">
        <button className={"nav-item " + (view === "settings" ? "selected" : "")} title="Settings" aria-label="Settings" aria-current={view === "settings" ? "page" : undefined} onClick={() => { setMobileNavOpen(false); setView("settings"); }}><span className="nav-icon">⚙</span> Settings {view === "settings" && <span className="nav-current">OPEN</span>}</button>
      </div>
      <div className="sidebar-bottom" title={`${import.meta.env.DEV ? "FE DEV SERVER" : `FE ${formatBuildTime(FRONTEND_BUILD_TIME)} (${FRONTEND_BUILD_COMMIT || "unknown"})`} / ${status === "connected" ? (health?.backend_revision || health?.build?.backend_revision || "BE unknown") : "BE unavailable"}`}><span className={status === "connected" ? "status-dot" : "status-dot offline"}/><div><strong>{status === "connected" ? "Evo connected" : status === "offline" ? "API unavailable" : "Connecting…"}</strong><small>{health?.provider || "Local provider"}{health?.model ? ` · ${health.model}` : ""}</small></div></div>
    </aside>
    {mobileNavOpen && <button type="button" className="mobile-nav-backdrop" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)} />}
    {conversationDialog && <div className="conversation-dialog-backdrop" onMouseDown={event => { if (event.target === event.currentTarget && !conversationActionBusy) setConversationDialog(null); }}>
      <form ref={conversationDialogRef} className="conversation-dialog" role="dialog" aria-modal="true" aria-labelledby="conversation-dialog-title" aria-describedby={conversationDialog.kind === "delete" ? "conversation-dialog-description" : "conversation-dialog-help"} onSubmit={event => { event.preventDefault(); void submitConversationDialog(); }}>
        <div className="conversation-dialog-heading">
          <h2 id="conversation-dialog-title">{conversationDialog.kind === "rename" ? "Rename conversation" : "Delete conversation?"}</h2>
          <button type="button" className="dialog-close" aria-label="Close dialog" disabled={conversationActionBusy} onClick={() => setConversationDialog(null)}>×</button>
        </div>
        {conversationDialog.kind === "rename" ? <>
          <label className="conversation-dialog-label" htmlFor="conversation-title-input">Conversation name</label>
          <input id="conversation-title-input" autoFocus maxLength={160} value={conversationDialog.title} onChange={event => setConversationDialog(current => current ? { ...current, title: event.target.value } : current)} />
          <p id="conversation-dialog-help">Choose a name that will help you find this conversation later.</p>
        </> : <>
          <p id="conversation-dialog-description" className="conversation-dialog-warning">“{conversationDialog.conversation.title}” and its messages will be permanently deleted. This cannot be undone.</p>
        </>}
        <div className="conversation-dialog-actions">
          <button type="button" className="quiet-button" disabled={conversationActionBusy} onClick={() => setConversationDialog(null)}>Cancel</button>
          <button type="submit" className={conversationDialog.kind === "delete" ? "danger-button" : ""} disabled={conversationActionBusy || (conversationDialog.kind === "delete" && (busy || exportingConversation)) || (conversationDialog.kind === "rename" && !conversationDialog.title.trim())}>
            {conversationActionBusy ? "Saving…" : conversationDialog.kind === "rename" ? "Save name" : "Delete conversation"}
          </button>
        </div>
      </form>
    </div>}
      {projectDeleteDialog && <div className="conversation-dialog-backdrop" onMouseDown={event => { if (event.target === event.currentTarget && !projectDeleteDialog.busy) setProjectDeleteDialog(null); }}>
        <form className="conversation-dialog" role="dialog" aria-modal="true" aria-labelledby="project-delete-dialog-title" aria-describedby="project-delete-dialog-description" onSubmit={event => { event.preventDefault(); void submitProjectDeleteDialog(); }}>
          <div className="conversation-dialog-heading">
            <h2 id="project-delete-dialog-title">Delete project?</h2>
            <button type="button" className="dialog-close" aria-label="Close dialog" disabled={projectDeleteDialog.busy} onClick={() => setProjectDeleteDialog(null)}>×</button>
          </div>
          <p id="project-delete-dialog-description" className="conversation-dialog-warning">“{projectDeleteDialog.project.name}”, its folder connections, and its workspace bindings will be permanently deleted. Folders on disk are not touched. Preserved runtime history is never deleted — if this project has any, it is removed from your list with its record kept instead. This cannot be undone.</p>
          {projectDeleteDialog.count !== null && projectDeleteDialog.count > 0 && <>
            <p className="project-delete-note">This project holds {projectDeleteDialog.count >= 100 ? "100+" : projectDeleteDialog.count} conversation{projectDeleteDialog.count === 1 ? "" : "s"}.</p>
            <label className="project-delete-also">
              <input type="checkbox" checked={projectDeleteDialog.alsoDelete} disabled={projectDeleteDialog.busy} onChange={event => setProjectDeleteDialog(current => current ? { ...current, alsoDelete: event.target.checked } : current)} />
              Also delete {projectDeleteDialog.count >= 100 ? "these" : `these ${projectDeleteDialog.count}`} conversations and their messages
            </label>
          </>}
          {projectDeleteDialog.error && <div className="project-wizard-error" role="alert">{projectDeleteDialog.error}</div>}
          <div className="conversation-dialog-actions">
            <button type="button" className="quiet-button" disabled={projectDeleteDialog.busy} onClick={() => setProjectDeleteDialog(null)}>Cancel</button>
            <button type="submit" className="danger-button" disabled={projectDeleteDialog.busy}>{projectDeleteDialog.busy ? "Deleting…" : "Delete project"}</button>
          </div>
        </form>
      </div>}
    <main className="main">
      <header className="topbar">
        <button type="button" className="desktop-sidebar-toggle" aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} aria-controls="primary-navigation" aria-expanded={!sidebarCollapsed} title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setSidebarCollapsed(value => !value)}>{sidebarCollapsed ? "☰" : "⇤"}</button>
        <button type="button" className="mobile-nav-toggle" ref={mobileNavToggleRef} aria-label={mobileNavOpen ? "Close navigation" : "Open navigation"} aria-controls="primary-navigation" aria-expanded={mobileNavOpen} onClick={() => setMobileNavOpen(open => !open)}>{mobileNavOpen ? "×" : "☰"}</button>
        <div className="breadcrumbs"><span>Workspace</span><b>/</b><strong>{view === "chat" ? "Chat" : view === "agents" ? "Agents" : view === "memory" ? "Memory" : view === "models" ? "Models" : view === "hardware" ? "Hardware" : view === "configurations" ? "AI Configurations" : view === "settings" ? "Settings" : view === "workspaces" ? "Workspaces" : "Experiments"}</strong>{view === "chat" && <span className="conversation-header-title" title={activeConversation?.title || "New conversation"}>{activeConversation?.title || "New conversation"}</span>}{headerProjectId && <><b>/</b><span className="breadcrumb-project">{projectNames[headerProjectId] || projects.find(project => project.project_id === headerProjectId)?.name || "Project"}</span></>}{headerWorkspaceId && <><b>/</b><span className="breadcrumb-project">{headerWorkspaceName}</span></>}{headerIsGlobal && <><b>/</b><span className="breadcrumb-project">Global</span></>}</div>
      <div className="topbar-right">
          {view === "chat" && active && activeConversation && <button type="button" className="quiet-button" onClick={() => void setConversationArchived(activeConversation, !activeConversation.archived_at)} disabled={conversationActionBusy || busy || exportingConversation} aria-label={activeConversation.archived_at ? "Restore active conversation" : "Archive active conversation"}>{activeConversation.archived_at ? "Restore chat" : "Archive chat"}</button>}
          {view === "chat" && active && <button type="button" className="quiet-button" onClick={() => void exportActiveConversation()} disabled={exportingConversation || busy} aria-busy={exportingConversation}>{exportingConversation ? "Exporting…" : "Export chat"}</button>}
          <span className="privacy-label"><span/> LOCAL API</span>
          <details className="model-status" onToggle={event => { if (event.currentTarget.open) void refreshConnections(); }}>
            <summary className="model-pill" aria-label="Active model details">{health?.model || "Model unavailable"}</summary>
            <div className="model-status-panel" role="group" aria-label="Active model connection details">
              <div className="model-status-panel-heading"><strong>Active model</strong><span className={status === "connected" ? "status-dot" : "status-dot offline"}/></div>
              <dl>
                <div><dt>Model</dt><dd>{health?.model || "Unavailable"}</dd></div>
                <div><dt>Provider</dt><dd>{health?.provider || "Unavailable"}</dd></div>
                <div><dt>Connection</dt><dd>{status === "connected" ? "Connected" : status === "offline" ? "API unavailable" : "Connecting"}</dd></div>
                <div><dt>API endpoint</dt><dd>{health?.endpoint || "Unavailable"}</dd></div>
              </dl>
              <div className="model-connections">
                <div className="model-connections-head"><strong>Running models</strong><button type="button" className="quiet-button" disabled={connectionBusy} onClick={() => void refreshConnections()}>{connectionBusy ? "Scanning…" : "Refresh"}</button></div>
                {(connections?.candidates || []).map(candidate => {
                  const active = connections?.active.model === candidate.model_id && connections?.active.endpoint === candidate.source;
                  return <div className="model-connection-row" key={candidate.endpoint + candidate.model_id}>
                    <div className="model-connection-id"><strong>{candidate.label}</strong><small>{candidate.endpoint}{candidate.owned ? " · Evo-owned" : " · not started by Evo"}</small></div>
                    {active ? <span className="model-connection-active">Connected</span> :
                      <button type="button" className="quiet-button" disabled={connectionBusy} onClick={() => void connectModel(candidate.endpoint, candidate.model_id)}>Connect</button>}
                  </div>;
                })}
                {connections && connections.candidates.length === 0 && <p className="model-connections-empty">No running model API was found on this machine.</p>}
              </div>
              {connectionError && <div className="workspace-error" role="alert">{connectionError}</div>}
              <p>Connecting changes Evo chat for this backend session only; restarting the backend restores its configured provider.</p>
            </div>
          </details></div>
      </header>
      {view === "chat" ? <section className="chat-area">
        {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}
        {active && turnRecoveryConversationIds[active] && <div className="turn-recovery" role="region" aria-labelledby="turn-recovery-title">
          <div><strong id="turn-recovery-title">Response stream interrupted</strong><p role="status">The request was accepted by Evo. The backend may still be processing it even though this window stopped receiving the response. Check its status and transcript before resending.</p></div>
          <button type="button" className="quiet-button" onClick={() => void checkInterruptedTurn()} disabled={turnRecoveryBusy}>{turnRecoveryBusy ? "Checking…" : "Check for response"}</button>
        </div>}
        {loadingMessages ? <div className="loading-state">Loading conversation…</div> : messages.length === 0 ? <div className="welcome">
          <div className="welcome-icon">E</div><div className="eyebrow">YOUR PRIVATE WORKSPACE</div><h1>What are we working on?</h1>
          <p>Ask a question, explore an idea, or continue building Evo.</p>
          <div className="welcome-note"><span>✳</span> Persistent conversations · Local-first · You stay in control</div>
        </div> : <div className="message-list" id="conversation-transcript" role="region" aria-label="Conversation transcript" tabIndex={0} ref={transcriptRef} onScroll={event => {
          const element = event.currentTarget;
          const following = element.scrollHeight - element.scrollTop - element.clientHeight < 96;
          shouldAutoScrollRef.current = following;
          setShowJumpToLatest(!following);
        }}>
          {hasMoreMessages && <button type="button" className="history-load-more transcript-load-older" onClick={() => void loadOlderMessages()} disabled={loadingOlderMessages} aria-controls="conversation-transcript" aria-busy={loadingOlderMessages} aria-live="polite">{loadingOlderMessages ? "Loading earlier messages…" : "Load earlier messages"}</button>}
          {messages.map((message, index) => <article key={messageKey(message, index)} className={`message ${message.role}`}>
            <div className="avatar">{message.role === "user" ? "Y" : "E"}</div>
            <div className="message-body">
              <div className="message-heading"><span>{message.role === "user" ? "You" : "Evo"}</span>
                {message.role === "assistant" && message.content && <button className="copy-button" onClick={() => copyMessage(messageKey(message, index), message.content)}>{copied === messageKey(message, index) ? "Copied" : "Copy"}</button>}
              </div>
              <div className="message-content">{message.content ? <Markdown content={message.content}/> : busy && index === messages.length - 1 ? <span className="thinking"><i/><i/><i/> Thinking</span> : null}</div>
              {message.role === "assistant" && message.completion && <div className="message-completion">
                {message.completion.truncated && <p className="message-completion-warning" role="status">Response reached the model's output limit and may be incomplete.</p>}
                <details>
                  <summary>Response details</summary>
                  <div className="message-completion-metrics">
                    {message.completion.completion_tokens !== null && <span>{message.completion.completion_tokens.toLocaleString()} output tokens</span>}
                    {message.completion.tokens_per_second !== null && <span>{message.completion.tokens_per_second.toFixed(1)} tokens/sec</span>}
                    {message.completion.ttft_seconds !== null && <span>{message.completion.ttft_seconds.toFixed(2)}s to first token</span>}
                    {message.completion.elapsed_seconds !== null && <span>{message.completion.elapsed_seconds.toFixed(2)}s total</span>}
                    {message.completion.prompt_tokens !== null && <span>{message.completion.prompt_tokens.toLocaleString()} prompt tokens</span>}
                    {message.completion.finish_reason && <span>Finish: {message.completion.finish_reason}</span>}
                  </div>
                </details>
              </div>}
            </div>
          </article>)}
          {active && (conversationRuns.length > 0 || activityError) && <details className="conversation-activity" open={conversationRuns.some(run => Boolean(run.pending_approval)) || undefined}>
          <summary>{conversationRuns.length > 0 ? conversationActivitySummary(conversationRuns) : "Task activity unavailable"}</summary>
          <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">{taskStatusAnnouncement}</div>
          {activityError && <p className="activity-error" role="status">{activityError}</p>}
          {conversationRuns.map(run => <div className="conversation-activity-row" key={run.id}>
            <span className={`run-status ${run.background_task?.status || run.status}`} aria-label={`Task status: ${taskStatusLabel(run.background_task?.status || run.status)}`}>{taskStatusLabel(run.background_task?.status || run.status)}</span>
            <span>{String(run.metadata.request || run.summary || run.kind)}</span>
            <small>Started {new Date(run.started_at).toLocaleString()}{run.finished_at ? ` · Finished ${new Date(run.finished_at).toLocaleString()}` : ""}</small>
            {terminalTaskOutcome(run.background_task?.status || run.status) && <div className={`conversation-run-outcome ${run.background_task?.status || run.status}`} role="status">
              <strong>Outcome: {terminalTaskOutcome(run.background_task?.status || run.status)?.label}</strong>
              <p>{terminalTaskOutcome(run.background_task?.status || run.status)?.description}</p>
            </div>}
            {run.summary && <p className="conversation-run-summary">{run.summary}</p>}
            {typeof run.metadata.task_workspace_operation_id === "string" && <ConversationTaskReview operationId={run.metadata.task_workspace_operation_id}/>}
            <button className="quiet-button" onClick={() => { setFocusedAgentRun(run.id); setView("agents"); }}>Inspect</button>
            {run.background_task && ["queued", "running", "awaiting_approval", "cancel_requested"].includes(run.background_task.status) &&
              <button className="quiet-button danger" disabled={cancellingRunId !== null || run.background_task.cancel_requested || run.background_task.status === "cancel_requested"} onClick={() => void cancelConversationRun(run.id)}>
                {cancellingRunId === run.id ? "Requesting…" : run.background_task.cancel_requested || run.background_task.status === "cancel_requested" ? "Cancellation requested" : "Cancel task"}
              </button>}
            {run.pending_approval && <div className="approval-card conversation-approval-card">
              <div className="approval-title">Approval required · {run.pending_approval.tool_name}</div>
              <p>This action is paused until you approve or deny it.</p>
              <pre>{JSON.stringify(run.pending_approval.arguments, null, 2)}</pre>
              <div className="inline-actions">
                <button className="quiet-button" disabled={approvalBusy === run.id || approvalBusy !== null} onClick={() => void resolveConversationApproval(run.id, false)}>{approvalBusy === run.id ? "Sending…" : "Deny"}</button>
                <button disabled={approvalBusy !== null} onClick={() => void resolveConversationApproval(run.id, true)}>Approve action</button>
              </div>
            </div>}
            {(run.background_events ?? []).length > 0 && <details className="conversation-run-events">
              <summary>Task progress · {(run.background_events ?? []).length + (run.background_events_omitted ?? 0)} events</summary>
              {(run.background_events_omitted ?? 0) > 0 && <p className="conversation-run-events-note">Showing the latest {(run.background_events ?? []).length} lifecycle events; {run.background_events_omitted} earlier events are outside the detail response limit.</p>}
              {(run.background_events ?? []).length > 8 && <>
                <p className="conversation-run-events-note">Showing the latest 8 updates; {(run.background_events ?? []).length - 8} earlier updates are available below.</p>
                <details className="conversation-run-older-events">
                  <summary>Show {(run.background_events ?? []).length - 8} earlier updates</summary>
                  {recentBackgroundEvents(run.background_events ?? [], (run.background_events ?? []).length).slice(0, -8).map(event => <div className="conversation-run-event" key={event.id}>
                    <span><strong>{event.type.replaceAll("_", " ")}</strong><small><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString()}</time></small></span>
                    <p>{lifecycleEventSummary(event.payload)}</p>
                    {Object.keys(event.payload || {}).length > 0 && <details>
                      <summary>Event details</summary>
                      <pre>{JSON.stringify(event.payload, null, 2)}</pre>
                    </details>}
                  </div>)}
                </details>
              </>}
              {recentBackgroundEvents(run.background_events ?? []).slice(-8).map(event => <div className="conversation-run-event" key={event.id}>
                <span><strong>{event.type.replaceAll("_", " ")}</strong><small><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString()}</time></small></span>
                <p>{lifecycleEventSummary(event.payload)}</p>
                {Object.keys(event.payload || {}).length > 0 && <details>
                  <summary>Event details</summary>
                  <pre>{JSON.stringify(event.payload, null, 2)}</pre>
                </details>}
              </div>)}
            </details>}
            {Boolean(run.events?.length) && <details className="conversation-run-events">
              <summary>Recorded actions · {run.events?.length}</summary>
              {(run.events?.length ?? 0) > 8 && <>
                <p className="conversation-run-events-note">Showing the latest 8 recorded actions; {(run.events?.length ?? 0) - 8} earlier actions are available below.</p>
                <details className="conversation-run-older-events">
                  <summary>Show {(run.events?.length ?? 0) - 8} earlier recorded actions</summary>
                  {recentToolEvents(run.events ?? [], (run.events ?? []).length).slice(0, -8).map(event => <div className="conversation-run-event" key={event.id}>
                    <span><strong>{event.tool_name}</strong><small><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString()}</time></small></span>
                    <span className={`run-status ${event.status}`}>{event.status.replaceAll("_", " ")}</span>
                    {event.output && <p>{event.output}</p>}
                  </div>)}
                </details>
              </>}
              {recentToolEvents(run.events ?? []).slice(-8).map(event => <div className="conversation-run-event" key={event.id}>
                <span><strong>{event.tool_name}</strong><small><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString()}</time></small></span>
                <span className={`run-status ${event.status}`}>{event.status.replaceAll("_", " ")}</span>
                {event.output && <p>{event.output}</p>}
              </div>)}
            </details>}
          </div>)}
        </details>}
          <div ref={endRef}/>
        </div>}
        {showJumpToLatest && <button type="button" className="jump-to-latest" aria-controls="conversation-transcript" onClick={() => {
          shouldAutoScrollRef.current = true;
          setShowJumpToLatest(false);
          endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
        }}>↓ Jump to latest</button>}
        <div className="composer-wrap">
          <div className="composer"><textarea ref={draftRef} aria-label="Message Evo" value={draft} onChange={e => { const value = e.target.value; const key = active ? `conversation:${active}` : `scope:${scopeKey}`; setDraft(value); draftsByKeyRef.current[key] = value; persistDrafts(draftsByKeyRef.current, key); }} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }} placeholder="Message Evo…" rows={2} disabled={status !== "connected" || busy || creatingConversation || exportingConversation}/>
            <button className="send-button" onClick={() => void send()} disabled={busy || creatingConversation || exportingConversation || !draft.trim() || status !== "connected"} aria-label="Send message">↑</button>
          </div>
          <div className="composer-footer"><span>Enter to send <b>·</b> Shift + Enter for a new line</span><span className="composer-turn-status" role="status" aria-live="polite" aria-atomic="true">{turnPhase === "sending" ? "Sending message…" : turnPhase === "waiting" ? "Waiting for model response…" : turnPhase === "streaming" ? "Generating response…" : ""}</span>{busy && <span className="composer-limit-note">This response cannot be stopped yet</span>}</div>
        </div>
      </section> : view === "agents" ? <AgentsWorkspace projectId={active ? activeConversationScope?.projectId ?? null : scopeProjectId} workspaceId={active ? activeConversationScope?.workspaceId ?? null : scopeWorkspaceId} conversationId={active} focusRunId={focusedAgentRun} onScopeChange={switchScope} onOpenConversation={openOriginatingConversation}/> : view === "memory" ? <MemoryWorkspace projectId={active ? activeConversationScope?.projectId ?? null : scopeProjectId} workspaceId={active ? activeConversationScope?.workspaceId ?? null : scopeWorkspaceId}/> : view === "models" ? <ModelManagementWorkspace/> : view === "hardware" ? <HardwareWorkspace/> : view === "configurations" ? <ConfigurationsWorkspace/> : view === "settings" ? <SettingsWorkspace/> : view === "workspaces" ? <WorkspaceRegistryWorkspace/> : <ExperimentsWorkspace/>}
    </main>
      {projectActionDialog && <div className="project-wizard-backdrop" onMouseDown={event => { if (event.target === event.currentTarget && !projectActionDialog.busy) setProjectActionDialog(null); }}>
        <section className="project-wizard" role="dialog" aria-modal="true" aria-labelledby="project-action-title">
          <div className="project-wizard-header">
            <div><span className="project-wizard-eyebrow">PROJECT CONNECTION</span><h2 id="project-action-title">{projectActionDialog.kind === "folder" ? "Connect a local folder" : "Connect GitHub repository"}</h2><p>{projectActionDialog.projectName}</p></div>
            <button type="button" aria-label="Close project connection dialog" disabled={projectActionDialog.busy} onClick={() => setProjectActionDialog(null)}>×</button>
          </div>
          <form onSubmit={event => { event.preventDefault(); void submitProjectAction(); }}>
            {projectActionDialog.kind === "folder" ? <>
              <label className="project-wizard-field">Existing local folder
                <input autoFocus value={projectActionDialog.path} onChange={event => setProjectActionDialog(current => current ? { ...current, path: event.target.value, error: "" } : null)} maxLength={4096} placeholder="/home/you/projects/my-project" required />
              </label>
              <div className="project-wizard-actions project-folder-picker-actions">
                <button type="button" className="quiet-button" disabled={projectActionDialog.busy} onClick={() => void browseProjectFolder()}>Browse folders…</button>
              </div>
              <p className="project-wizard-help">The folder is registered as a checkout. Evo validates the directory and does not move, copy, or modify its files.</p>
            </> : <>
              <label className="project-wizard-field">GitHub repository URL
                <input autoFocus value={projectActionDialog.remote} onChange={event => setProjectActionDialog(current => current ? { ...current, remote: event.target.value, error: "" } : null)} maxLength={2048} placeholder="https://github.com/owner/repository.git" required />
              </label>
              <p className="project-wizard-help">This saves the repository reference to the project. It does not clone, push, or change local files. To create a repository, use the Create GitHub repository action; GitHub will open in your browser.</p>
            </>}
            {projectActionDialog.error && <div className="project-wizard-error" role="alert">{projectActionDialog.error}</div>}
            <div className="project-wizard-actions">
              <button type="button" className="quiet-button" disabled={projectActionDialog.busy} onClick={() => setProjectActionDialog(null)}>Cancel</button>
              <button type="submit" className="project-wizard-submit" disabled={projectActionDialog.busy || (projectActionDialog.kind === "folder" ? !projectActionDialog.path.trim() : !projectActionDialog.remote.trim())}>{projectActionDialog.busy ? "Connecting…" : "Connect"}</button>
            </div>
          </form>
        </section>
      </div>}
      {projectWizardOpen && <div className="project-wizard-backdrop" onMouseDown={event => { if (event.target === event.currentTarget && !projectWizardBusy) setProjectWizardOpen(false); }}>
        <section className="project-wizard" role="dialog" aria-modal="true" aria-labelledby="project-wizard-title">
          <div className="project-wizard-header">
            <div><span className="project-wizard-eyebrow">NEW PROJECT</span><h2 id="project-wizard-title">Create a project</h2></div>
            <button type="button" aria-label="Close project wizard" disabled={projectWizardBusy} onClick={() => setProjectWizardOpen(false)}>×</button>
          </div>
          <form onSubmit={event => { event.preventDefault(); void submitProjectWizard(); }}>
            <label className="project-wizard-field">Project name
              <input autoFocus value={projectWizardName} onChange={event => setProjectWizardName(event.target.value)} maxLength={120} placeholder="e.g. Evo" required />
            </label>
            <div className="project-wizard-label">Start with</div>
            <div className="project-wizard-sources" role="group" aria-label="Project source">
              <button type="button" className={projectWizardSource === "git" ? "selected" : ""} aria-pressed={projectWizardSource === "git"} onClick={() => setProjectWizardSource("git")}><strong>Connect GitHub repository</strong><small>Link an existing repository</small></button>
              <button type="button" className={projectWizardSource === "folder" ? "selected" : ""} aria-pressed={projectWizardSource === "folder"} onClick={() => setProjectWizardSource("folder")}><strong>Connect local folder</strong><small>Register an existing directory</small></button>
            </div>
            {projectWizardSource === "git" ? <label className="project-wizard-field">GitHub repository URL
              <input value={projectWizardGitRemote} onChange={event => setProjectWizardGitRemote(event.target.value)} maxLength={2048} placeholder="https://github.com/owner/repository.git" required />
              <small>The repository URL is saved as project metadata. This does not clone or push.</small>
            </label> : <>
              <label className="project-wizard-field">Existing local folder
                <input value={projectWizardFolderPath} onChange={event => setProjectWizardFolderPath(event.target.value)} maxLength={4096} placeholder="/home/you/projects/my-project" required />
                <small>Evo validates and registers this directory without changing its files.</small>
              </label>
              <div className="project-wizard-actions project-folder-picker-actions">
                <button type="button" className="quiet-button" disabled={projectWizardBusy} onClick={async () => {
                  try {
                    const result = await request<{ path?: string | null }>("/system/select-directory", { method: "POST" });
                    if (result.path) setProjectWizardFolderPath(result.path);
                  } catch (e) { setProjectWizardError(e instanceof Error ? e.message : String(e)); }
                }}>Browse folders…</button>
              </div>
            </>}
            {projectWizardError && <div className="project-wizard-error" role="alert">{projectWizardError}</div>}
            <div className="project-wizard-actions">
              <button type="button" className="quiet-button" disabled={projectWizardBusy} onClick={() => setProjectWizardOpen(false)}>Cancel</button>
              <button type="submit" className="project-wizard-submit" disabled={projectWizardBusy || !projectWizardName.trim()}>{projectWizardBusy ? "Creating…" : "Create project"}</button>
            </div>
          </form>
        </section>
      </div>}
  </div>;
}