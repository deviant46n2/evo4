import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

const API = "http://127.0.0.1:8765/api/v1";

type Project = {
  project_id: string;
  name: string;
  description: string;
  git_remote: string | null;
  default_ref: string | null;
  project_type: string | null;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
  version: number;
};

type Checkout = {
  checkout_id: string;
  project_id: string;
  canonical_path: string;
  branch_or_ref: string | null;
  last_known_commit: string | null;
  availability_status: "available" | "missing" | "unavailable" | string;
  created_at: string;
  updated_at: string;
  version: number;
};

type ProjectConversation = { id: string; title: string; created_at: string; updated_at: string; message_count: number; project_id: string; workspace_id?: string | null; workspace_name?: string | null };
type ProjectRun = { id: string; kind: string; status: string; started_at: string; finished_at?: string | null; summary?: string | null; metadata: Record<string, unknown>; workspace_id?: string | null; workspace_name?: string | null };
type ProjectWorkspace = { workspace_id: string; name: string; status: "active" | "archived"; project_id: string; checkout_id: string | null; configuration_id: string; configuration_revision_id: string; created_at: string; updated_at: string; version: number };
type ProvisionWorkspace = ProjectWorkspace & { configuration_id: string; configuration_revision_id: string; checkout_id: string | null };
type ProvisionConfiguration = { configuration_id: string; name: string; status: "active" | "archived"; current_revision_id: string };
type ProvisionRevision = { revision_id: string; configuration_id: string; revision_number: number; change_summary: string };
type ProjectProvisionResult = {
  operation_id: string;
  status: string;
  canonical_path: string | null;
  project: Project | null;
  checkout: Checkout | null;
  workspace: ProvisionWorkspace | null;
  workspace_bound: boolean;
  error: string | null;
};

class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + path, init);
  if (!response.ok) {
    let detail = response.statusText || "Request failed";
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Preserve the HTTP status text for non-JSON responses.
    }
    throw new ApiError(detail, response.status);
  }
  return response.json() as Promise<T>;
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

function errorText(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) {
    return `Conflict: ${error.message}. The server state may have changed. Reload before retrying.`;
  }
  return error instanceof Error ? error.message : String(error);
}

function date(value: string): string {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function projectTaskStatusLabel(status: string): string {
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

function nullable(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

function matchesSearch(searchable: string, query: string): boolean {
  const normalized = searchable.toLocaleLowerCase();
  return query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean)
    .every(term => normalized.includes(term));
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isTimestamp(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0 && Number.isFinite(Date.parse(value));
}

function isProject(value: unknown): value is Project {
  return isRecord(value) &&
    typeof value.project_id === "string" && value.project_id.trim().length > 0 &&
    typeof value.name === "string" && value.name.trim().length > 0 &&
    typeof value.description === "string" &&
    (value.git_remote === null || typeof value.git_remote === "string") &&
    (value.default_ref === null || typeof value.default_ref === "string") &&
    (value.project_type === null || typeof value.project_type === "string") &&
    (value.status === "active" || value.status === "archived") &&
    isTimestamp(value.created_at) && isTimestamp(value.updated_at) &&
    Number.isInteger(value.version) && (value.version as number) > 0;
}

function isCheckout(value: unknown): value is Checkout {
  return isRecord(value) &&
    typeof value.checkout_id === "string" && value.checkout_id.trim().length > 0 &&
    typeof value.project_id === "string" && value.project_id.trim().length > 0 &&
    typeof value.canonical_path === "string" && value.canonical_path.trim().length > 0 &&
    (value.branch_or_ref === null || typeof value.branch_or_ref === "string") &&
    (value.last_known_commit === null || typeof value.last_known_commit === "string") &&
    typeof value.availability_status === "string" && value.availability_status.trim().length > 0 &&
    isTimestamp(value.created_at) && isTimestamp(value.updated_at) &&
    Number.isInteger(value.version) && (value.version as number) > 0;
}

function isProjectConversation(value: unknown): value is ProjectConversation {
  return isRecord(value) &&
    typeof value.id === "string" && value.id.trim().length > 0 &&
    typeof value.title === "string" && value.title.trim().length > 0 &&
    isTimestamp(value.created_at) && isTimestamp(value.updated_at) &&
    Number.isInteger(value.message_count) && (value.message_count as number) >= 0 &&
    typeof value.project_id === "string" && value.project_id.trim().length > 0 &&
    (value.workspace_id === null || (typeof value.workspace_id === "string" && value.workspace_id.trim().length > 0));
}

function isProjectRun(value: unknown): value is ProjectRun {
  return isRecord(value) &&
    typeof value.id === "string" && value.id.trim().length > 0 &&
    typeof value.kind === "string" && value.kind.trim().length > 0 &&
    typeof value.status === "string" && value.status.trim().length > 0 &&
    isTimestamp(value.started_at) &&
    (value.finished_at === undefined || value.finished_at === null || isTimestamp(value.finished_at)) &&
    (value.summary === undefined || value.summary === null || typeof value.summary === "string") &&
    isRecord(value.metadata) && typeof value.metadata.project_id === "string" && value.metadata.project_id.trim().length > 0 &&
    (value.metadata.workspace_id === null || value.metadata.workspace_id === undefined ||
      (typeof value.metadata.workspace_id === "string" && value.metadata.workspace_id.trim().length > 0));
}

function isProjectWorkspace(value: unknown, projectId: string): value is ProjectWorkspace {
  return isRecord(value) &&
    typeof value.workspace_id === "string" && value.workspace_id.trim().length > 0 &&
    typeof value.name === "string" && value.name.trim().length > 0 &&
    value.project_id === projectId &&
    (value.checkout_id === null || (typeof value.checkout_id === "string" && value.checkout_id.trim().length > 0)) &&
    typeof value.configuration_id === "string" && value.configuration_id.trim().length > 0 &&
    typeof value.configuration_revision_id === "string" && value.configuration_revision_id.trim().length > 0 &&
    (value.status === "active" || value.status === "archived") &&
    isTimestamp(value.created_at) && isTimestamp(value.updated_at) &&
    Number.isInteger(value.version) && (value.version as number) > 0;
}

function isProvisionConfiguration(value: unknown): value is ProvisionConfiguration {
  return isRecord(value) &&
    typeof value.configuration_id === "string" && value.configuration_id.trim().length > 0 &&
    typeof value.name === "string" && value.name.trim().length > 0 &&
    value.status === "active" &&
    typeof value.current_revision_id === "string" && value.current_revision_id.trim().length > 0;
}

function isProvisionRevision(value: unknown, configurationId: string): value is ProvisionRevision {
  return isRecord(value) &&
    typeof value.revision_id === "string" && value.revision_id.trim().length > 0 &&
    value.configuration_id === configurationId &&
    Number.isInteger(value.revision_number) && (value.revision_number as number) > 0 &&
    typeof value.change_summary === "string";
}

function isProvisionResult(value: unknown): value is ProjectProvisionResult {
  if (!isRecord(value) || typeof value.operation_id !== "string" || !value.operation_id.trim() ||
      typeof value.status !== "string" || typeof value.workspace_bound !== "boolean" ||
      (value.canonical_path !== null && typeof value.canonical_path !== "string") ||
      (value.error !== null && typeof value.error !== "string")) return false;
  const projectValid = value.project === null || isProject(value.project);
  const checkoutValid = value.checkout === null || isCheckout(value.checkout);
  const workspace = value.workspace;
  const workspaceValid = workspace === null || (isRecord(workspace) &&
    typeof workspace.workspace_id === "string" && workspace.workspace_id.trim().length > 0 &&
    typeof workspace.name === "string" && workspace.name.trim().length > 0 &&
    typeof workspace.project_id === "string" && workspace.project_id.trim().length > 0 &&
    (workspace.status === "active" || workspace.status === "archived") &&
    isTimestamp(workspace.created_at) && isTimestamp(workspace.updated_at) &&
    Number.isInteger(workspace.version) && (workspace.version as number) > 0 &&
    typeof workspace.configuration_id === "string" && workspace.configuration_id.trim().length > 0 &&
    typeof workspace.configuration_revision_id === "string" && workspace.configuration_revision_id.trim().length > 0 &&
    (workspace.checkout_id === null || (typeof workspace.checkout_id === "string" && workspace.checkout_id.trim().length > 0)));
  return projectValid && checkoutValid && workspaceValid;
}

export function ProjectsWorkspace({ onStartConversation, onStartTask, onOpenConversation, onOpenRun, onOpenWorkspaces, onOpenConfigurations }: {
  onStartConversation?: (projectId: string) => void;
  onStartTask?: (projectId: string) => void;
  onOpenConversation?: (projectId: string, projectName: string, conversation: ProjectConversation) => void;
  onOpenRun?: (projectId: string, runId: string) => void;
  onOpenWorkspaces?: (projectId: string) => void;
  onOpenConfigurations?: () => void;
} = {}) {
  const [filter, setFilter] = useState<"active" | "archived">("active");
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectSearch, setProjectSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Project | null>(null);
  const [checkouts, setCheckouts] = useState<Checkout[]>([]);
  const [selectedCheckout, setSelectedCheckout] = useState<Checkout | null>(null);
  const [checkoutFilter, setCheckoutFilter] = useState<"all" | "available" | "attention">("all");
  const [checkoutSearch, setCheckoutSearch] = useState("");
  const [recentConversations, setRecentConversations] = useState<ProjectConversation[]>([]);
  const [recentRuns, setRecentRuns] = useState<ProjectRun[]>([]);
  const [projectWorkspaces, setProjectWorkspaces] = useState<ProjectWorkspace[]>([]);
  const [projectWorkspacesLoaded, setProjectWorkspacesLoaded] = useState(false);
  const [activeConfigurations, setActiveConfigurations] = useState<ProvisionConfiguration[]>([]);
  const [activeConfigurationsLoaded, setActiveConfigurationsLoaded] = useState(false);
  const [activeConfigurationsError, setActiveConfigurationsError] = useState("");
  const [projectActivityLoading, setProjectActivityLoading] = useState(false);
  const [projectActivityError, setProjectActivityError] = useState("");
  const [projectActivityRefresh, setProjectActivityRefresh] = useState(0);

  const [projectMode, setProjectMode] = useState<"view" | "create" | "edit">("view");
  const [provisionMode, setProvisionMode] = useState(false);
  const [provisionName, setProvisionName] = useState("");
  const [provisionDescription, setProvisionDescription] = useState("");
  const [parentPath, setParentPath] = useState("");
  const [provisionConfigId, setProvisionConfigId] = useState("");
  const [provisionRevisionId, setProvisionRevisionId] = useState("");
  const [provisionConfigurations, setProvisionConfigurations] = useState<ProvisionConfiguration[]>([]);
  const [provisionRevisions, setProvisionRevisions] = useState<ProvisionRevision[]>([]);
  const [provisioning, setProvisioning] = useState(false);
  const [projectName, setProjectName] = useState("");
  const [projectDescription, setProjectDescription] = useState("");
  const [gitRemote, setGitRemote] = useState("");
  const [defaultRef, setDefaultRef] = useState("");
  const [projectType, setProjectType] = useState("");

  const [checkoutMode, setCheckoutMode] = useState<"view" | "register" | "edit">("view");
  const [checkoutPath, setCheckoutPath] = useState("");
  const [checkoutBranch, setCheckoutBranch] = useState("");
  const [checkoutCommit, setCheckoutCommit] = useState("");

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);

  const fetchProjects = useCallback(async (status: "active" | "archived") => {
    const result = await api<unknown>(`/projects?status=${status}`);
    if (!isRecord(result) || !Array.isArray(result.items) ||
        !Number.isInteger(result.total) || (result.total as number) < result.items.length ||
        result.items.some(item => !isProject(item) || item.status !== status) ||
        new Set(result.items.map(item => (item as Project).project_id)).size !== result.items.length) {
      throw new Error("Project list returned invalid items for the requested status.");
    }
    return result.items as Project[];
  }, []);

  const loadDetail = useCallback(async (id: string, token: number, expected?: Project) => {
    const [projectResult, checkoutResult] = await Promise.all([
      api<unknown>(`/projects/${encodeURIComponent(id)}`),
      api<unknown>(`/projects/${encodeURIComponent(id)}/checkouts`),
    ]);
    if (token !== generation.current) return null;
    if (!isProject(projectResult) || projectResult.project_id !== id ||
        (expected && (projectResult.status !== expected.status || projectResult.version !== expected.version))) {
      throw new Error("Project detail returned invalid or conflicting registry identity.");
    }
    if (!isRecord(checkoutResult) || !Array.isArray(checkoutResult.items) ||
        !Number.isInteger(checkoutResult.total) || (checkoutResult.total as number) < checkoutResult.items.length ||
        checkoutResult.items.some(item => !isCheckout(item) || item.project_id !== id) ||
        new Set(checkoutResult.items.map(item => (item as Checkout).checkout_id)).size !== checkoutResult.items.length) {
      throw new Error("Project checkout list returned invalid project ownership or duplicate identities.");
    }
    const checkouts = checkoutResult.items as Checkout[];
    setSelected(projectResult);
    setCheckouts(checkouts);
    return { project: projectResult, checkouts };
  }, []);

  const refresh = useCallback(async () => {
    if (loading) return;
    const token = ++generation.current;
    setLoading(true);
    setError("");
    try {
      const items = await fetchProjects(filter);
      if (token !== generation.current) return;
      setProjects(items);
      if (selectedId && items.some(item => item.project_id === selectedId)) {
        await loadDetail(selectedId, token, items.find(item => item.project_id === selectedId));
      } else {
        setSelectedId(null);
        setSelected(null);
        setCheckouts([]);
        setSelectedCheckout(null);
        setProjectMode("view");
        setCheckoutMode("view");
      }
    } catch (e) {
      if (token === generation.current) setError(errorText(e));
    } finally {
      if (token === generation.current) setLoading(false);
    }
  }, [filter, selectedId, loading, fetchProjects, loadDetail]);

  useEffect(() => {
    const token = ++generation.current;
    let alive = true;
    setLoading(true);
    setError("");
    fetchProjects(filter)
      .then(items => {
        if (!alive || token !== generation.current) return;
        setProjects(items);
        if (selectedId && items.some(item => item.project_id === selectedId)) {
          return loadDetail(selectedId, token, items.find(item => item.project_id === selectedId));
        }
        setSelectedId(null);
        setSelected(null);
        setCheckouts([]);
        setSelectedCheckout(null);
        setProjectMode("view");
        setCheckoutMode("view");
        return undefined;
      })
      .catch(e => {
        if (alive && token === generation.current) setError(errorText(e));
      })
      .finally(() => {
        if (alive && token === generation.current) setLoading(false);
      });
    return () => {
      alive = false;
      generation.current += 1;
    };
  // Filter changes reload the list; selection is reconciled by ID.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  async function selectProject(id: string) {
    const token = ++generation.current;
    setError("");
    setNotice("");
    setCheckoutFilter("all");
    setCheckoutSearch("");
    setSelectedCheckout(null);
    setProjectMode("view");
    setCheckoutMode("view");
    setSelectedId(id);
    setLoading(true);
    try {
      const expected = projects.find(item => item.project_id === id);
      if (!expected) {
        throw new Error("The selected project is no longer in the loaded registry. Refresh the list and try again.");
      }
      await loadDetail(id, token, expected);
    } catch (e) {
      if (token === generation.current) {
        setError(errorText(e));
        setSelectedId(null);
        setSelected(null);
        setCheckouts([]);
      }
    } finally {
      if (token === generation.current) setLoading(false);
    }
  }

  function beginCreateProject() {
    generation.current += 1;
    setSelectedId(null);
    setSelected(null);
    setCheckouts([]);
    setSelectedCheckout(null);
    setProjectName("");
    setProjectDescription("");
    setGitRemote("");
    setDefaultRef("");
    setProjectType("");
    setProjectMode("create");
    setCheckoutMode("view");
    setError("");
    setNotice("");
  }

  function beginEditProject() {
    if (!selected) return;
    setProjectName(selected.name);
    setProjectDescription(selected.description);
    setGitRemote(selected.git_remote || "");
    setDefaultRef(selected.default_ref || "");
    setProjectType(selected.project_type || "");
    setProjectMode("edit");
    setError("");
    setNotice("");
  }

  useEffect(() => {
    if (!selectedId) {
      setRecentConversations([]);
      setRecentRuns([]);
      setProjectWorkspaces([]);
      setProjectWorkspacesLoaded(false);
      setProjectActivityError("");
      setProjectActivityLoading(false);
      return;
    }
    let alive = true;
    setRecentConversations([]);
    setRecentRuns([]);
    setProjectWorkspaces([]);
    setProjectWorkspacesLoaded(false);
    setProjectActivityLoading(true);
    setProjectActivityError("");
    void (async () => {
      const failures: string[] = [];
      let workspaces: ProjectWorkspace[] = [];
      try {
        const result = await api<unknown>(`/workspaces?project_id=${encodeURIComponent(selectedId)}`);
        if (
          !isRecord(result) || !Array.isArray(result.items) ||
          !Number.isInteger(result.total) || (result.total as number) < result.items.length ||
          result.items.some(item => !isProjectWorkspace(item, selectedId)) ||
          new Set(result.items.map(item => (item as ProjectWorkspace).workspace_id)).size !== result.items.length
        ) {
          throw new Error("Project workspace activity returned invalid or duplicate workspace identities.");
        }
        workspaces = result.items;
        if (alive) {
          setProjectWorkspaces(workspaces);
          setProjectWorkspacesLoaded(true);
        }
      } catch (e) {
        failures.push(`Workspace list: ${errorText(e)}`);
      }
      const scopes = [
        { workspaceId: null as string | null, workspaceName: null as string | null },
        ...workspaces.map(item => ({ workspaceId: item.workspace_id, workspaceName: item.name })),
      ];
      const results = await Promise.all([
        Promise.allSettled(scopes.map(({ workspaceId }) => {
          const query = new URLSearchParams({ limit: "100", project_id: selectedId });
          if (workspaceId) query.set("workspace_id", workspaceId);
          return api<ProjectConversation[]>(`/conversations?${query.toString()}`);
        })),
        Promise.allSettled(scopes.map(({ workspaceId }) => {
          const query = new URLSearchParams({ limit: "100", project_id: selectedId });
          if (workspaceId) query.set("workspace_id", workspaceId);
          return api<ProjectRun[]>(`/agents?${query.toString()}`);
        })),
      ]);
      if (!alive) return;
      const workspaceNames = new Map(workspaces.map(workspace => [workspace.workspace_id, workspace.name]));
      const conversations = new Map<string, ProjectConversation>();
      results[0].forEach((result, index) => {
        if (result.status === "fulfilled") {
          if (!Array.isArray(result.value)) {
            failures.push("Conversations: the API returned an invalid item list.");
            return;
          }
          const responseIds = new Set<string>();
          for (const candidate of result.value as unknown[]) {
            if (!isProjectConversation(candidate)) {
              failures.push("Conversations: the API returned a malformed activity record.");
              continue;
            }
            const conversation = candidate;
            const workspaceId = conversation.workspace_id ?? null;
            if (conversation.project_id !== selectedId ||
                (workspaceId !== null && workspaceId !== scopes[index].workspaceId)) {
              failures.push("Conversations: the API returned an item outside the requested project/workspace scope.");
              continue;
            }
            if (responseIds.has(conversation.id)) {
              failures.push("Conversations: the API returned a duplicate identity in one scope response.");
              continue;
            }
            responseIds.add(conversation.id);
            const previous = conversations.get(conversation.id);
            if (previous && (previous.workspace_id !== workspaceId ||
                previous.title !== conversation.title || previous.created_at !== conversation.created_at ||
                previous.updated_at !== conversation.updated_at || previous.message_count !== conversation.message_count)) {
              failures.push("Conversations: the same identity returned conflicting ownership or content across scopes.");
              continue;
            }
            conversations.set(conversation.id, {
              ...conversation,
              workspace_id: workspaceId,
              workspace_name: workspaceId ? workspaceNames.get(workspaceId) ?? null : null,
            });
          }
        } else {
          failures.push(`Conversations: ${errorText(result.reason)}`);
        }
      });
      const runs = new Map<string, ProjectRun>();
      results[1].forEach((result, index) => {
        if (result.status === "fulfilled") {
          if (!Array.isArray(result.value)) {
            failures.push("Task activity: the API returned an invalid item list.");
            return;
          }
          const responseIds = new Set<string>();
          for (const candidate of result.value as unknown[]) {
            if (!isProjectRun(candidate)) {
              failures.push("Task activity: the API returned a malformed activity record.");
              continue;
            }
            const run = candidate;
            const rawWorkspaceId = run.metadata?.workspace_id;
            const workspaceId = typeof rawWorkspaceId === "string" ? rawWorkspaceId : null;
            if (run.metadata.project_id !== selectedId ||
                (workspaceId !== null && workspaceId !== scopes[index].workspaceId)) {
              failures.push("Task activity: the API returned an item outside the requested project/workspace scope.");
              continue;
            }
            if (responseIds.has(run.id)) {
              failures.push("Task activity: the API returned a duplicate identity in one scope response.");
              continue;
            }
            responseIds.add(run.id);
            const previous = runs.get(run.id);
            if (previous && (previous.workspace_id !== workspaceId ||
                previous.kind !== run.kind || previous.status !== run.status ||
                previous.started_at !== run.started_at || previous.summary !== run.summary ||
                JSON.stringify(previous.metadata) !== JSON.stringify(run.metadata))) {
              failures.push("Task activity: the same identity returned conflicting ownership or state across scopes.");
              continue;
            }
            runs.set(run.id, {
              ...run,
              workspace_id: workspaceId,
              workspace_name: workspaceId ? workspaceNames.get(workspaceId) ?? null : null,
            });
          }
        } else {
          failures.push(`Task activity: ${errorText(result.reason)}`);
        }
      });
      const newestFirst = (left: string | undefined, right: string | undefined) =>
        (Date.parse(right || "") || 0) - (Date.parse(left || "") || 0);
      setRecentConversations([...conversations.values()].sort((a, b) =>
        newestFirst(a.updated_at, b.updated_at),
      ).slice(0, 6));
      setRecentRuns([...runs.values()].sort((a, b) =>
        newestFirst(a.started_at, b.started_at),
      ).slice(0, 6));
      setProjectActivityError([...new Set(failures)].join(" · "));
    })().catch(e => {
      if (alive) setProjectActivityError(errorText(e));
    }).finally(() => {
      if (alive) setProjectActivityLoading(false);
    });
    return () => { alive = false; };
  }, [selectedId, projectActivityRefresh]);

  useEffect(() => {
    if (!selectedId) {
      setActiveConfigurations([]);
      setActiveConfigurationsLoaded(false);
      setActiveConfigurationsError("");
      return;
    }
    let alive = true;
    setActiveConfigurations([]);
    setActiveConfigurationsLoaded(false);
    setActiveConfigurationsError("");
    api<unknown>("/configurations?status=active")
      .then(result => {
        if (!alive) return;
        if (!isRecord(result) || !Array.isArray(result.items) ||
            result.items.some(item => !isProvisionConfiguration(item)) ||
            new Set(result.items.map(item => (item as ProvisionConfiguration).configuration_id)).size !== result.items.length) {
          throw new Error("Active configuration inventory returned invalid or duplicate identities.");
        }
        setActiveConfigurations(result.items);
        setActiveConfigurationsLoaded(true);
      })
      .catch(e => { if (alive) { setActiveConfigurationsLoaded(false); setActiveConfigurationsError(errorText(e)); } });
    return () => { alive = false; };
  }, [selectedId, projectActivityRefresh]);

  useEffect(() => {
    if (!provisionMode) return;
    let alive = true;
    setProvisionConfigurations([]);
    setProvisionRevisions([]);
    setProvisionRevisionId("");
    api<unknown>("/configurations?status=active")
      .then(result => {
        if (!alive) return;
        if (!isRecord(result) || !Array.isArray(result.items) ||
            result.items.some(item => !isProvisionConfiguration(item)) ||
            new Set(result.items.map(item => (item as ProvisionConfiguration).configuration_id)).size !== result.items.length) {
          throw new Error("Provisioning configuration options returned invalid identities or status.");
        }
        setProvisionConfigurations(result.items);
      })
      .catch(e => { if (alive) setError(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, [provisionMode]);

  useEffect(() => {
    if (!provisionMode || !provisionConfigId) {
      setProvisionRevisions([]);
      setProvisionRevisionId("");
      return;
    }
    let alive = true;
    setProvisionRevisions([]);
    setProvisionRevisionId("");
    api<unknown>(`/configurations/${encodeURIComponent(provisionConfigId)}/revisions`)
      .then(result => {
        if (!alive) return;
        if (!isRecord(result) || !Array.isArray(result.items) ||
            result.items.some(item => !isProvisionRevision(item, provisionConfigId)) ||
            new Set(result.items.map(item => (item as ProvisionRevision).revision_id)).size !== result.items.length ||
            new Set(result.items.map(item => (item as ProvisionRevision).revision_number)).size !== result.items.length) {
          throw new Error("Provisioning revision list returned invalid configuration ownership or duplicate identities.");
        }
        setProvisionRevisions(result.items);
        const configuration = provisionConfigurations.find(item => item.configuration_id === provisionConfigId);
        const current = configuration?.current_revision_id;
        if (current && result.items.some(item => item.revision_id === current)) {
          setProvisionRevisionId(current);
        } else {
          // Never silently substitute an older revision for the configuration's current pin.
          setProvisionRevisionId("");
        }
      })
      .catch(e => { if (alive) setError(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
  }, [provisionMode, provisionConfigId, provisionConfigurations]);

  async function submitProvision(event: FormEvent) {
    event.preventDefault();
    if (provisioning) return;
    if (!provisionName.trim() || !parentPath.trim()) {
      setError("Project name and parent directory are required.");
      return;
    }
    const configurationId = provisionConfigId || null;
    const revisionId = provisionRevisionId || null;
    if ((configurationId === null) !== (revisionId === null)) {
      setError("Choose both a configuration and an exact revision, or leave both unset.");
      return;
    }
    if (configurationId) {
      const configuration = provisionConfigurations.find(item => item.configuration_id === configurationId && item.status === "active");
      if (!configuration || !provisionRevisions.some(item => item.revision_id === revisionId && item.configuration_id === configurationId)) {
        setError("The selected configuration revision is no longer available. Reload the options before provisioning.");
        return;
      }
    }
    setProvisioning(true);
    setError("");
    setNotice("");
    try {
      const result = await api<unknown>(
        "/projects/provision",
        json("POST", {
          name: provisionName.trim(),
          parent_path: parentPath.trim(),
          description: provisionDescription,
          configuration_id: configurationId,
          configuration_revision_id: revisionId,
        }),
      );
      if (
        !isProvisionResult(result) ||
        result.status !== "completed" || result.error !== null || !result.canonical_path ||
        !result.project?.project_id || result.project.name !== provisionName.trim() || result.project.version !== 1 ||
        result.project.status !== "active" ||
        !result.checkout?.checkout_id || result.checkout.project_id !== result.project.project_id || result.checkout.version !== 1 ||
        result.checkout.canonical_path !== result.canonical_path ||
        result.checkout.availability_status !== "available" ||
        result.workspace_bound !== Boolean(configurationId) ||
        (configurationId && (
          !result.workspace?.workspace_id || result.workspace.status !== "active" || result.workspace.version !== 1 ||
          result.workspace.project_id !== result.project.project_id ||
          result.workspace.configuration_id !== configurationId ||
          result.workspace.configuration_revision_id !== revisionId ||
          result.workspace.checkout_id !== result.checkout.checkout_id
        )) ||
        (!configurationId && result.workspace !== null)
      ) {
        throw new Error("Project provisioning returned incomplete or mismatched project, checkout, or workspace state. Inspect the provisioning operation before retrying.");
      }
      setProvisionMode(false);
      setProvisionName("");
      setProvisionDescription("");
      setParentPath("");
      setProvisionConfigId("");
      setProvisionRevisionId("");
      setProvisionRevisions([]);
      setNotice(`Project provisioned at ${result.canonical_path}. ${result.workspace_bound ? "Bound to a workspace." : "Not bound to a workspace."}`);
      const items = await fetchProjects(filter);
      setProjects(items);
      const token = ++generation.current;
      setCheckoutFilter("all");
      setCheckoutSearch("");
      setSelectedCheckout(null);
      setSelectedId(result.project.project_id);
      await loadDetail(result.project.project_id, token);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setProvisioning(false);
    }
  }

  async function submitProject(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    if (!projectName.trim()) {
      setError("Project name is required.");
      return;
    }

    setSaving(true);
    setError("");
    setNotice("");
    const mutationGeneration = ++generation.current;
    try {
      let result: Project;
      if (projectMode === "create") {
        const created = await api<unknown>("/projects", json("POST", {
          name: projectName.trim(),
          description: projectDescription,
          git_remote: nullable(gitRemote),
          default_ref: nullable(defaultRef),
          project_type: nullable(projectType),
        }));
        if (!isProject(created) || created.name !== projectName.trim() || created.status !== "active" || created.version !== 1) {
          throw new Error("Project creation returned mismatched project identity or fields.");
        }
        result = created;
        if (mutationGeneration === generation.current) setNotice("Project created.");
      } else if (projectMode === "edit" && selected) {
        const updated = await api<unknown>(
          `/projects/${encodeURIComponent(selected.project_id)}`,
          json("PATCH", {
            name: projectName.trim(),
            description: projectDescription,
            git_remote: nullable(gitRemote),
            default_ref: nullable(defaultRef),
            project_type: nullable(projectType),
            expected_version: selected.version,
          }),
        );
        if (!isProject(updated) || updated.project_id !== selected.project_id ||
            updated.status !== selected.status || updated.version !== selected.version + 1 ||
            updated.name !== projectName.trim() || updated.description !== projectDescription ||
            updated.git_remote !== nullable(gitRemote) || updated.default_ref !== nullable(defaultRef) ||
            updated.project_type !== nullable(projectType) || updated.created_at !== selected.created_at ||
            updated.updated_at === selected.updated_at) {
          throw new Error("Project update returned an unexpected identity, version, or metadata snapshot.");
        }
        result = updated;
        if (mutationGeneration === generation.current) setNotice("Project updated.");
      } else {
        return;
      }
      if (mutationGeneration === generation.current) {
        setSelectedId(result.project_id);
        setSelected(result);
        setProjectMode("view");
        const items = await fetchProjects(filter);
        if (mutationGeneration === generation.current) {
          setProjects(items);
        }
        await loadDetail(result.project_id, mutationGeneration);
      }
    } catch (e) {
      if (mutationGeneration === generation.current) setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function changeProjectStatus() {
    if (!selected || saving) return;
    const next = selected.status === "active" ? "archived" : "active";
    const action = next === "archived" ? "Archive" : "Reactivate";
    if (!window.confirm(`${action} project "${selected.name}"?`)) return;

    const token = ++generation.current;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await api<unknown>(
        `/projects/${encodeURIComponent(selected.project_id)}/${next === "archived" ? "archive" : "reactivate"}`,
        json("POST", { expected_version: selected.version }),
      );
      if (!isProject(updated) || updated.project_id !== selected.project_id ||
          updated.status !== next || updated.version !== selected.version + 1 ||
          updated.name !== selected.name || updated.description !== selected.description ||
          updated.git_remote !== selected.git_remote || updated.default_ref !== selected.default_ref ||
          updated.project_type !== selected.project_type || updated.created_at !== selected.created_at ||
          updated.updated_at === selected.updated_at) {
        throw new Error("Project status update returned an unexpected identity, version, or immutable project snapshot.");
      }
      if (token === generation.current) {
        setNotice(`Project ${next}.`);
        setSelected(updated);
        setProjects(previous => previous.filter(item => item.project_id !== updated.project_id));
        setSelectedId(null);
        setSelected(null);
        setCheckouts([]);
        setSelectedCheckout(null);
        setProjectMode("view");
        setCheckoutMode("view");
      }
    } catch (e) {
      if (token === generation.current) setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  function beginRegisterCheckout() {
    if (!selected || selected.status !== "active") return;
    setSelectedCheckout(null);
    setCheckoutPath("");
    setCheckoutBranch("");
    setCheckoutCommit("");
    setCheckoutMode("register");
    setError("");
    setNotice("");
  }

  function beginEditCheckout(checkout: Checkout) {
    setSelectedCheckout(checkout);
    setCheckoutBranch(checkout.branch_or_ref || "");
    setCheckoutCommit(checkout.last_known_commit || "");
    setCheckoutMode("edit");
    setError("");
    setNotice("");
  }

  async function submitCheckout(event: FormEvent) {
    event.preventDefault();
    if (!selected || saving) return;
    setSaving(true);
    setError("");
    setNotice("");
    const mutationGeneration = ++generation.current;
    try {
      if (checkoutMode === "register") {
        if (!checkoutPath.trim()) {
          setError("A checkout directory path is required.");
          return;
        }
        const created = await api<unknown>(
          `/projects/${encodeURIComponent(selected.project_id)}/checkouts`,
          json("POST", {
            path: checkoutPath.trim(),
            branch_or_ref: nullable(checkoutBranch),
            last_known_commit: nullable(checkoutCommit),
          }),
        );
        if (!isCheckout(created) || created.project_id !== selected.project_id || created.version !== 1) {
          throw new Error("Checkout registration returned a different project or missing checkout identity.");
        }
        if (mutationGeneration === generation.current) {
          setCheckouts(previous => [...previous, created]);
          setSelectedCheckout(created);
          setCheckoutMode("view");
          setNotice("Checkout registered. The directory was validated by the backend; no files were changed.");
        }
      } else if (checkoutMode === "edit" && selectedCheckout) {
        const updated = await api<unknown>(
          `/checkouts/${encodeURIComponent(selectedCheckout.checkout_id)}`,
          json("PATCH", {
            branch_or_ref: nullable(checkoutBranch),
            last_known_commit: nullable(checkoutCommit),
            expected_version: selectedCheckout.version,
          }),
        );
        if (!isCheckout(updated) || updated.checkout_id !== selectedCheckout.checkout_id ||
            updated.project_id !== selected.project_id || updated.canonical_path !== selectedCheckout.canonical_path ||
            updated.version !== selectedCheckout.version + 1 ||
            updated.branch_or_ref !== nullable(checkoutBranch) ||
            updated.last_known_commit !== nullable(checkoutCommit) ||
            updated.created_at !== selectedCheckout.created_at || updated.updated_at === selectedCheckout.updated_at) {
          throw new Error("Checkout update returned an unexpected identity, version, or metadata snapshot.");
        }
        if (mutationGeneration === generation.current) {
          setCheckouts(previous => previous.map(item =>
            item.checkout_id === updated.checkout_id ? updated : item,
          ));
          setSelectedCheckout(updated);
          setCheckoutMode("view");
          setNotice("Checkout metadata updated.");
        }
      }
    } catch (e) {
      if (mutationGeneration === generation.current) setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function refreshAvailability(checkout: Checkout) {
    if (saving) return;
    setSaving(true);
    setError("");
    setNotice("");
    const mutationGeneration = ++generation.current;
    try {
      const updated = await api<unknown>(
        `/checkouts/${encodeURIComponent(checkout.checkout_id)}/refresh-availability`,
        { method: "POST" },
      );
      if (!isCheckout(updated) || updated.checkout_id !== checkout.checkout_id ||
          updated.project_id !== checkout.project_id || updated.canonical_path !== checkout.canonical_path ||
          updated.branch_or_ref !== checkout.branch_or_ref ||
          updated.last_known_commit !== checkout.last_known_commit ||
          updated.created_at !== checkout.created_at ||
          (updated.version !== checkout.version && updated.version !== checkout.version + 1) ||
          (updated.version === checkout.version &&
            (updated.availability_status !== checkout.availability_status || updated.updated_at !== checkout.updated_at)) ||
          (updated.version === checkout.version + 1 &&
            (updated.availability_status === checkout.availability_status || updated.updated_at === checkout.updated_at))) {
        throw new Error("Availability refresh returned an unexpected checkout identity, version, or state transition.");
      }
      if (mutationGeneration === generation.current) {
        setCheckouts(previous => previous.map(item =>
          item.checkout_id === updated.checkout_id ? updated : item,
        ));
        setSelectedCheckout(current =>
          current?.checkout_id === updated.checkout_id ? updated : current,
        );
        setNotice(`Availability refreshed: ${updated.availability_status}.`);
      }
    } catch (e) {
      if (mutationGeneration === generation.current) setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function unregisterCheckout(checkout: Checkout) {
    if (saving) return;
    if (!window.confirm(
      `Unregister this checkout?\n\n${checkout.canonical_path}\n\nThis removes only Evo's registration. It does not delete or modify the directory.`,
    )) return;

    setSaving(true);
    setError("");
    setNotice("");
    const mutationGeneration = ++generation.current;
    try {
      const result = await api<unknown>(
        `/checkouts/${encodeURIComponent(checkout.checkout_id)}/unregister`,
        json("POST", { expected_version: checkout.version }),
      );
      if (!isRecord(result) || result.checkout_id !== checkout.checkout_id || result.unregistered !== true) {
        throw new Error("Checkout unregister returned an unexpected identity or outcome.");
      }
      if (mutationGeneration === generation.current) {
        setCheckouts(previous => previous.filter(item => item.checkout_id !== checkout.checkout_id));
        setSelectedCheckout(current =>
          current?.checkout_id === checkout.checkout_id ? null : current,
        );
        setCheckoutMode("view");
        setNotice("Checkout unregistered. The directory was not changed.");
      }
    } catch (e) {
      if (mutationGeneration === generation.current) setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  const visibleProjects = useMemo(() => {
    const query = projectSearch.trim();
    return projects
      .filter(project => !query || matchesSearch(
        [project.name, project.description, project.project_type || ""].join(" "),
        query,
      ))
      .sort((left, right) => left.name.localeCompare(right.name));
  }, [projects, projectSearch]);

  const visibleCheckouts = useMemo(() => {
    const query = checkoutSearch.trim();
    return checkouts
      .filter(checkout => {
        const status = checkout.availability_status;
        const matchesStatus = checkoutFilter === "all"
          || (checkoutFilter === "available" && status === "available")
          || (checkoutFilter === "attention" && status !== "available");
        const searchable = [checkout.canonical_path, checkout.branch_or_ref || "", checkout.last_known_commit || ""]
          .join(" ");
        return matchesStatus && (!query || matchesSearch(searchable, query));
      })
      .sort((left, right) => left.canonical_path.localeCompare(right.canonical_path));
  }, [checkouts, checkoutFilter, checkoutSearch]);

  async function copyCheckoutPath(checkout: Checkout) {
    try {
      await navigator.clipboard.writeText(checkout.canonical_path);
      setNotice("Checkout path copied.");
    } catch {
      setNotice("Could not copy the checkout path. Select and copy it manually.");
    }
  }

  const activeProjectWorkspaces = projectWorkspaces.filter(workspace => workspace.status === "active");
  const activeConfigurationIdentityMatchCount = activeProjectWorkspaces.filter(workspace =>
    activeConfigurations.some(configuration => configuration.configuration_id === workspace.configuration_id),
  ).length;
  const activeConfigurationWorkspaceCount = activeProjectWorkspaces.filter(workspace =>
    activeConfigurations.some(configuration =>
      configuration.configuration_id === workspace.configuration_id &&
      configuration.current_revision_id === workspace.configuration_revision_id,
    ),
  ).length;

  const checkoutAvailability = checkouts.reduce(
    (counts, checkout) => {
      const status = checkout.availability_status;
      if (status === "available" || status === "missing" || status === "unavailable") {
        counts[status] += 1;
      } else {
        counts.unknown += 1;
      }
      return counts;
    },
    { available: 0, missing: 0, unavailable: 0, unknown: 0 },
  );

  return (
    <div className="workspace-page projects-page">
      <div className="workspace-heading">
        <div>
          <div className="eyebrow">PROJECT REGISTRY</div>
          <h1>Projects and checkouts</h1>
          <p>Organize projects and register existing working directories for Evo to reference.</p>
        </div>
        <button className="quiet-button" onClick={() => { setProvisionMode(true); setProvisionName(""); setProvisionDescription(""); setParentPath(""); setProvisionConfigId(""); setProvisionRevisionId(""); setProvisionRevisions([]); setError(""); setNotice(""); }}>＋ Provision project</button>
      </div>

      {error && <div className="workspace-error" role="alert">{error}</div>}
      {notice && <div className="configuration-notice" role="status">{notice}</div>}

      <div className="configuration-layout">
        <aside className="configuration-list-panel" id="project-list-results" role="region" aria-label="Project list" aria-busy={loading}>
          <div className="configuration-list-head">
            <div className="configuration-filters">
              <button type="button" className={filter === "active" ? "selected" : ""} aria-pressed={filter === "active"} onClick={() => setFilter("active")}>Active</button>
              <button type="button" className={filter === "archived" ? "selected" : ""} aria-pressed={filter === "archived"} onClick={() => setFilter("archived")}>Archived</button>
            </div>
            <span className="workspace-count" role="status" aria-live="polite">{visibleProjects.length} shown of {projects.length}</span>
          </div>
          <div className="project-list-search-row">
            <label className="project-list-search">
              <span>Find a project</span>
              <input type="search" value={projectSearch} onChange={event => setProjectSearch(event.target.value)} placeholder="Search name, description, or type" aria-controls="project-list-results" />
            </label>
            {projectSearch && <button type="button" className="quiet-button search-clear" aria-label="Clear project search" onClick={() => setProjectSearch("")}>Clear</button>}
          </div>
          {loading && <div className="empty-state" role="status">Loading projects…</div>}
          {!loading && visibleProjects.map(project => (
            <button
              type="button"
              className={`configuration-list-item ${selectedId === project.project_id ? "selected" : ""}`}
              aria-pressed={selectedId === project.project_id}
              key={project.project_id}
              onClick={() => void selectProject(project.project_id)}
            >
              <strong>{project.name}</strong>
              <small>Version {project.version} · {project.status}</small>
              <small>{project.project_type || "General project"}</small>
            </button>
          ))}
          {!loading && projects.length === 0 && (
            <div className="empty-state" role="status">
              {filter === "active" ? "No active projects. Create one to get started." : "No archived projects."}
            </div>
          )}
          {!loading && projects.length > 0 && visibleProjects.length === 0 && <div className="empty-state" role="status">No projects match this search.</div>}
          <button className="quiet-button configuration-refresh" disabled={loading} onClick={() => void refresh()}>Refresh list</button>
        </aside>

        <section className="configuration-detail">
          {provisionMode ? (
            <form className="configuration-editor" onSubmit={submitProvision}>
              <div className="panel-toolbar">
                <div>
                  <h2>Provision project</h2>
                  <p>Create a dedicated directory, initialize Git, and register the project and checkout.</p>
                </div>
              </div>
              <label>
                Project name
                <input value={provisionName} onChange={e => setProvisionName(e.target.value)} maxLength={200} required />
              </label>
              <label>
                Parent directory
                <input value={parentPath} onChange={e => setParentPath(e.target.value)} maxLength={4096} placeholder="/path/to/parent" required />
              </label>
              <label>
                Description
                <textarea value={provisionDescription} onChange={e => setProvisionDescription(e.target.value)} maxLength={4000} rows={3} />
              </label>
              <label>
                AI configuration (optional)
                <select value={provisionConfigId} onChange={e => setProvisionConfigId(e.target.value)}>
                  <option value="">No configuration; leave unbound</option>
                  {provisionConfigurations.map(item => <option key={item.configuration_id} value={item.configuration_id}>{item.name}</option>)}
                </select>
              </label>
              {provisionConfigId && (
                <label>
                  Exact configuration revision
                  <select value={provisionRevisionId} onChange={e => setProvisionRevisionId(e.target.value)} disabled={provisionRevisions.length === 0}>
                    <option value="">Select a revision…</option>
                    {provisionRevisions.map(item => <option key={item.revision_id} value={item.revision_id}>Revision {item.revision_number}{item.change_summary ? ` · ${item.change_summary}` : ""}</option>)}
                  </select>
                </label>
              )}
              <div className="inline-actions">
                <button className="quiet-button" type="submit" disabled={provisioning}>{provisioning ? "Provisioning…" : "Provision project"}</button>
                <button className="quiet-button" type="button" disabled={provisioning} onClick={() => setProvisionMode(false)}>Cancel</button>
              </div>
            </form>
          ) : projectMode === "create" || projectMode === "edit" ? (
            <form className="configuration-editor" onSubmit={submitProject}>
              <div className="panel-toolbar">
                <div>
                  <h2>{projectMode === "create" ? "Create project" : "Edit project"}</h2>
                  <p>{projectMode === "create" ? "Register a project in Evo." : `Update project metadata using version ${selected?.version}.`}</p>
                </div>
              </div>
              <label>
                Name
                <input value={projectName} onChange={e => setProjectName(e.target.value)} maxLength={200} required />
              </label>
              <label>
                Description
                <textarea value={projectDescription} onChange={e => setProjectDescription(e.target.value)} maxLength={4000} rows={3} />
              </label>
              <label>
                Git remote (optional)
                <input value={gitRemote} onChange={e => setGitRemote(e.target.value)} maxLength={2048} placeholder="https://… or SSH remote" />
              </label>
              <label>
                Default ref (optional)
                <input value={defaultRef} onChange={e => setDefaultRef(e.target.value)} maxLength={512} placeholder="main" />
              </label>
              <label>
                Project type (optional)
                <input value={projectType} onChange={e => setProjectType(e.target.value)} maxLength={100} placeholder="e.g. software" />
              </label>
              <div className="inline-actions">
                <button className="quiet-button" type="submit" disabled={saving}>{saving ? "Saving…" : projectMode === "create" ? "Create project" : "Save changes"}</button>
                <button className="quiet-button" type="button" disabled={saving} onClick={() => setProjectMode("view")}>Cancel</button>
              </div>
            </form>
          ) : selected ? (
            <>
              <div className="panel-toolbar">
                <div>
                  <h2>{selected.name}</h2>
                  <p>{selected.description || "No description"}</p>
                </div>
                <span className={`run-status ${selected.status}`}>{selected.status}</span>
              </div>

              <div className="configuration-meta">
                <span>Version <strong>{selected.version}</strong></span>
                <span>Type <strong>{selected.project_type || "Not set"}</strong></span>
                <span>Default ref <strong>{selected.default_ref || "Not set"}</strong></span>
                <span>Created <strong>{date(selected.created_at)}</strong></span>
              </div>
              <div className="configuration-meta" aria-label="Checkout directory availability">
                <span>Checkout availability <strong>{checkoutAvailability.available} available · {checkoutAvailability.missing} missing · {checkoutAvailability.unavailable} unavailable{checkoutAvailability.unknown ? ` · ${checkoutAvailability.unknown} unknown` : ""}</strong></span>
              </div>
              {selected.status === "active" && <section className="project-task-readiness" aria-label="Coding task prerequisites" aria-live="polite" aria-atomic="false">
                {checkouts.length === 0 ? (
                  <>
                    <strong>Connect a working directory to start coding tasks</strong>
                    <p>This project has no registered checkout yet. Register an existing directory first; Evo will not create or modify it during registration.</p>
                    <button className="quiet-button" disabled={saving} onClick={beginRegisterCheckout}>Register existing checkout</button>
                  </>
                ) : checkoutAvailability.available === 0 ? (
                  <>
                    <strong>No checkout is currently confirmed available</strong>
                    <p>Refresh a registered checkout’s availability or register another existing directory. A coding task also requires an active workspace and configuration.</p>
                  </>
                ) : (
                  <p>{checkoutAvailability.available} checkout{checkoutAvailability.available === 1 ? "" : "s"} confirmed available. Starting a coding task also requires an active workspace and configuration; the task launcher checks all prerequisites before launch.</p>
                )}
                {projectWorkspacesLoaded && activeConfigurationsLoaded ? <>
                  <p>{activeProjectWorkspaces.length} active execution workspace{activeProjectWorkspaces.length === 1 ? "" : "s"} · {activeConfigurations.length} active configuration{activeConfigurations.length === 1 ? "" : "s"} · {activeConfigurationWorkspaceCount} workspace/configuration link{activeConfigurationWorkspaceCount === 1 ? "" : "s"} confirmed. The launcher still checks checkout availability and the selected scope before execution.</p>
                  {activeProjectWorkspaces.length === 0 && onOpenWorkspaces && <button className="quiet-button" disabled={saving} onClick={() => onOpenWorkspaces(selected.project_id)}>Manage workspaces</button>}
                  {activeConfigurations.length === 0 && onOpenConfigurations && <button className="quiet-button" disabled={saving} onClick={onOpenConfigurations}>Manage configurations</button>}
                  {activeProjectWorkspaces.length > 0 && activeConfigurations.length > 0 && activeConfigurationWorkspaceCount === 0 && <>
                    <p>{activeConfigurationIdentityMatchCount > 0
                      ? "A workspace is associated with an active configuration, but not its current revision. Review the workspace association before launching a task."
                      : "No active project workspace is linked to an active configuration. Review the workspace’s configuration association before launching a task."}</p>
                    {onOpenWorkspaces && <button className="quiet-button" disabled={saving} onClick={() => onOpenWorkspaces(selected.project_id)}>Manage workspace links</button>}
                    {onOpenConfigurations && <button className="quiet-button" disabled={saving} onClick={onOpenConfigurations}>Manage configurations</button>}
                  </>}
                </> : <p>{!projectWorkspacesLoaded && !projectActivityLoading ? "Workspace readiness could not be confirmed. Refresh project activity to retry." : activeConfigurationsError ? `Active configuration inventory unavailable: ${activeConfigurationsError}` : "Checking workspace and configuration readiness…"}</p>}
              </section>}

              <section className="project-overview-activity" aria-label="Project activity" aria-busy={projectActivityLoading}>
                <div className="panel-toolbar">
                  <div><h3>Project activity</h3><p>Recent conversations and tasks across this project’s scopes.</p></div>
                  <span role="status" aria-live="polite">{projectActivityLoading ? "Refreshing project activity…" : ""}</span>
                  <button className="quiet-button" disabled={projectActivityLoading} onClick={() => setProjectActivityRefresh(current => current + 1)}>{projectActivityLoading ? "Refreshing…" : "Refresh activity"}</button>
                </div>
                <div className="project-overview-column">
                  <div className="panel-toolbar">
                    <div><h3>Recent conversations</h3><p>Pick up where you left off in this project.</p></div>
                    <span className="workspace-count">{recentConversations.length}</span>
                  </div>
                  {projectActivityLoading && <div className="empty-state">Loading project activity…</div>}
                  {!projectActivityLoading && recentConversations.map(conversation => (
                    <div className="project-overview-row" key={conversation.id}>
                      <div className="project-overview-row-copy">
                        <strong>{conversation.title || "Untitled conversation"}</strong>
                        <small>Conversation scope: {conversation.workspace_name || (conversation.workspace_id ? "Execution workspace" : "Project-wide")} · {conversation.updated_at ? date(conversation.updated_at) : "Recently updated"}</small>
                      </div>
                      <button className="quiet-button" aria-label={`Continue conversation: ${conversation.title || "Untitled conversation"}`} disabled={!onOpenConversation} onClick={() => onOpenConversation?.(selected.project_id, selected.name, conversation)}>Continue</button>
                    </div>
                  ))}
                  {!projectActivityLoading && recentConversations.length === 0 && <div className="empty-state">No conversations yet. Start one to build this project’s history.</div>}
                </div>
                <div className="project-overview-column">
                  <div className="panel-toolbar">
                    <div><h3>Recent work</h3><p>Tasks and coding runs associated with this project.</p></div>
                    <span className="workspace-count">{recentRuns.length}</span>
                  </div>
                  {projectActivityLoading && <div className="empty-state">Loading project activity…</div>}
                  {!projectActivityLoading && recentRuns.map(run => {
                    const title = String(run.metadata?.request || run.summary || run.kind);
                    const linkedConversation = typeof run.metadata.conversation_id === "string"
                      ? recentConversations.find(conversation => conversation.id === run.metadata.conversation_id)
                      : undefined;
                    return <div className="project-overview-row" key={run.id}>
                      <div className="project-overview-row-copy">
                        <strong>{title}</strong>
                        <small>Parent scope: {run.workspace_name || (run.workspace_id ? "Execution workspace" : "Project-wide")} · Started {date(run.started_at)}{run.finished_at ? ` · Finished ${date(run.finished_at)}` : ""}</small>
                        {run.summary && <p className="project-overview-row-summary">{run.summary}</p>}
                      </div>
                      <div className="inline-actions">
                        <span className={`run-status ${run.status}`} aria-label={`Task status: ${projectTaskStatusLabel(run.status)}`}>{projectTaskStatusLabel(run.status)}</span>
                        {linkedConversation && onOpenConversation
                          ? <button className="quiet-button" aria-label={`Open conversation for task: ${title}`} onClick={() => onOpenConversation(selected.project_id, selected.name, linkedConversation)}>Open conversation</button>
                          : <button className="quiet-button" aria-label={`Inspect task: ${String(run.metadata?.request || run.summary || run.kind)}`} disabled={!onOpenRun} onClick={() => onOpenRun?.(selected.project_id, run.id)}>Inspect</button>}
                      </div>
                    </div>;
                  })}
                  {!projectActivityLoading && recentRuns.length === 0 && <div className="empty-state">No task activity recorded yet.</div>}
                </div>
                {projectActivityError && <p className="project-overview-error" role="status">{projectActivityError}</p>}
              </section>

              <div className="configuration-section">
                <div className="panel-toolbar">
                  <div><h3>Project metadata</h3><p>Registry metadata only; no Git operations are performed here.</p></div>
                </div>
                <div className="project-fields">
                  <div><small>Git remote</small><strong>{selected.git_remote || "Not set"}</strong></div>
                  <div><small>Project ID</small><strong>{selected.project_id}</strong></div>
                  <div><small>Updated</small><strong>{date(selected.updated_at)}</strong></div>
                </div>
              </div>

              <div className="inline-actions configuration-actions">
                <button className="primary-button" disabled={saving || !onStartConversation} onClick={() => onStartConversation?.(selected.project_id)}>New conversation</button>
                <button className="quiet-button" disabled={saving || !onStartTask || selected.status !== "active"} onClick={() => onStartTask?.(selected.project_id)}>New coding task</button>
                <button className="quiet-button" disabled={saving} onClick={beginEditProject}>Edit project</button>
                <button className="quiet-button" disabled={saving} onClick={() => void changeProjectStatus()}>{selected.status === "active" ? "Archive project" : "Reactivate project"}</button>
                <button className="quiet-button" disabled={loading || saving} onClick={() => void refresh()}>Reload from server</button>
              </div>

              <section className="configuration-section">
                <div className="panel-toolbar">
                  <div><h3>Registered checkouts</h3><p>Existing directories registered with this project. Registration does not create or modify files.</p></div>
                  <div className="inline-actions">
                    <span className="workspace-count" role="status" aria-live="polite">{visibleCheckouts.length} shown of {checkouts.length} checkouts</span>
                    {selected.status === "active" && <button className="quiet-button" disabled={saving} onClick={beginRegisterCheckout}>＋ Register checkout</button>}
                  </div>
                </div>

                <div className="checkout-toolbar">
                  <div className="checkout-search-row">
                    <label className="checkout-search">
                      <span>Find a checkout</span>
                      <input
                        type="search"
                        value={checkoutSearch}
                        onChange={event => setCheckoutSearch(event.target.value)}
                        placeholder="Search path, branch, or commit"
                        aria-controls="registered-checkout-results"
                      />
                    </label>
                    {checkoutSearch && <button type="button" className="quiet-button search-clear" aria-label="Clear checkout search" onClick={() => setCheckoutSearch("")}>Clear</button>}
                  </div>
                  <div className="configuration-filters" role="group" aria-label="Filter checkouts">
                    <button type="button" className={checkoutFilter === "all" ? "selected" : ""} aria-pressed={checkoutFilter === "all"} onClick={() => setCheckoutFilter("all")}>All ({checkouts.length})</button>
                    <button type="button" className={checkoutFilter === "available" ? "selected" : ""} aria-pressed={checkoutFilter === "available"} onClick={() => setCheckoutFilter("available")}>Available ({checkoutAvailability.available})</button>
                    <button type="button" className={checkoutFilter === "attention" ? "selected" : ""} aria-pressed={checkoutFilter === "attention"} onClick={() => setCheckoutFilter("attention")}>Needs attention ({checkouts.length - checkoutAvailability.available})</button>
                  </div>
                </div>
                <div className="project-checkouts" id="registered-checkout-results" role="region" aria-label="Registered checkouts" aria-busy={saving}>
                  {visibleCheckouts.map(checkout => (
                    <article className={`project-checkout ${selectedCheckout?.checkout_id === checkout.checkout_id ? "selected" : ""}`} key={checkout.checkout_id}>
                      <div className="project-checkout-main">
                        <strong>{checkout.canonical_path}</strong>
                        <small>{checkout.branch_or_ref || "Ref not recorded"} · {checkout.last_known_commit || "Commit not recorded"}</small>
                        <span className={`checkout-availability ${checkout.availability_status}`}>{checkout.availability_status === "available" ? "Available" : checkout.availability_status === "missing" ? "Directory missing" : checkout.availability_status === "unavailable" ? "Unavailable" : "Status unknown"}</span>
                        <small>Version {checkout.version} · Updated {date(checkout.updated_at)}</small>
                      </div>
                      <div className="inline-actions">
                        <button className="quiet-button" aria-label={`Copy path: ${checkout.canonical_path}`} disabled={saving} onClick={() => void copyCheckoutPath(checkout)}>Copy path</button>
                        <button className="quiet-button" aria-label={`Edit checkout metadata: ${checkout.canonical_path}`} disabled={saving} onClick={() => beginEditCheckout(checkout)}>Edit metadata</button>
                        <button className="quiet-button" aria-label={`Refresh availability: ${checkout.canonical_path}`} disabled={saving} onClick={() => void refreshAvailability(checkout)}>Refresh availability</button>
                        <button className="quiet-button danger" aria-label={`Unregister checkout: ${checkout.canonical_path}`} disabled={saving} onClick={() => void unregisterCheckout(checkout)}>Unregister</button>
                      </div>
                    </article>
                  ))}
                  {checkouts.length === 0 && <div className="empty-state" role="status">No checkouts registered to this project.</div>}
                  {checkouts.length > 0 && visibleCheckouts.length === 0 && <div className="empty-state" role="status">{checkoutSearch && checkoutFilter !== "all" ? "No checkouts match your search and filter." : checkoutSearch ? "No checkouts match your search." : "No checkouts in this filter."}</div>}
                </div>
              </section>

              {checkoutMode === "register" || checkoutMode === "edit" ? (
                <section className="configuration-section">
                  <form className="configuration-editor" onSubmit={submitCheckout}>
                    <div className="panel-toolbar">
                      <div>
                        <h3>{checkoutMode === "register" ? "Register existing checkout" : "Edit checkout metadata"}</h3>
                        <p>{checkoutMode === "register" ? "The backend validates that this path exists and is a directory." : `Update metadata using checkout version ${selectedCheckout?.version}.`}</p>
                      </div>
                    </div>
                    {checkoutMode === "register" && (
                      <label>
                        Existing directory path
                        <input value={checkoutPath} onChange={e => setCheckoutPath(e.target.value)} maxLength={4096} placeholder="/path/to/working-directory" required />
                      </label>
                    )}
                    <label>
                      Branch or ref (optional)
                      <input value={checkoutBranch} onChange={e => setCheckoutBranch(e.target.value)} maxLength={512} />
                    </label>
                    <label>
                      Last known commit (optional)
                      <input value={checkoutCommit} onChange={e => setCheckoutCommit(e.target.value)} maxLength={128} />
                    </label>
                    <div className="inline-actions">
                      <button className="quiet-button" type="submit" disabled={saving}>{saving ? "Saving…" : checkoutMode === "register" ? "Register checkout" : "Save metadata"}</button>
                      <button className="quiet-button" type="button" disabled={saving} onClick={() => setCheckoutMode("view")}>Cancel</button>
                    </div>
                  </form>
                </section>
              ) : null}
            </>
          ) : (
            <div className="configuration-empty">
              <div className="eyebrow">PROJECT REGISTRY</div>
              <h2>Select a project</h2>
              <p>Choose a project on the left, or register a new project.</p>
              <button className="quiet-button" onClick={beginCreateProject}>Create project</button>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
