import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

const API = (import.meta.env.VITE_EVO_API_BASE || "http://127.0.0.1:8765/api/v1").replace(/\/$/, "");

type Workspace = {
  workspace_id: string;
  name: string;
  description: string;
  project_id: string;
  checkout_id: string | null;
  configuration_id: string;
  configuration_revision_id: string;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
  version: number;
};

type Project = {
  project_id: string;
  name: string;
  status: "active" | "archived";
};

type Configuration = {
  configuration_id: string;
  name: string;
  status: "active" | "archived";
  current_revision_id: string;
};

type Revision = {
  revision_id: string;
  configuration_id: string;
  revision_number: number;
  change_summary: string;
  created_at: string;
};

type Checkout = {
  checkout_id: string;
  project_id: string;
  canonical_path: string;
  branch_or_ref: string | null;
  availability_status: string;
};

type ParticipantDescriptor = {
  participant_id: string;
  integration_id: string;
  participant_type: string;
  display_name: string;
  adapter_id: string;
  adapter_contract_version: number;
  adapter_implementation_version: string;
  capabilities: string[];
  input_contract_versions: number[];
  output_contract_versions: number[];
  execution_location: string;
  availability: string;
  availability_observed_at: string | null;
  resource_requirements: Record<string, string>;
  limits: Record<string, string | number>;
  configuration_id: string;
  configuration_revision_id: string;
  component_key: string;
  component_version: number;
  compliance_reference?: string | null;
};

type ParticipantAvailability = {
  workspace_id: string;
  participant_id: string;
  availability: "available" | "unavailable" | "unknown";
  metadata_preflight?: string;
  transport_reachable: boolean | null;
  model_advertised: boolean | null;
  completion_verified: boolean | null;
  observed_at_utc: string;
  probe_kind: string;
  ephemeral: boolean;
};

class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  headers.set("X-Evo-Request", "1");
  const response = await fetch(API + path, { ...init, headers });
  if (!response.ok) {
    let detail = response.statusText || "Request failed";
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Preserve HTTP status text for non-JSON responses.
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

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isTimestamp(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0 && Number.isFinite(Date.parse(value));
}

function isWorkspace(value: unknown): value is Workspace {
  return isRecord(value) &&
    typeof value.workspace_id === "string" && value.workspace_id.trim().length > 0 &&
    typeof value.name === "string" && value.name.trim().length > 0 &&
    typeof value.description === "string" &&
    typeof value.project_id === "string" && value.project_id.trim().length > 0 &&
    (value.checkout_id === null || (typeof value.checkout_id === "string" && value.checkout_id.trim().length > 0)) &&
    typeof value.configuration_id === "string" && value.configuration_id.trim().length > 0 &&
    typeof value.configuration_revision_id === "string" && value.configuration_revision_id.trim().length > 0 &&
    (value.status === "active" || value.status === "archived") &&
    isTimestamp(value.created_at) && isTimestamp(value.updated_at) &&
    Number.isInteger(value.version) && (value.version as number) > 0;
}

function isParticipantDescriptor(value: unknown): value is ParticipantDescriptor {
  const stringRecord = (item: unknown) => isRecord(item) &&
    Object.entries(item).every(([key, entry]) => key.trim().length > 0 &&
      typeof entry === "string" && entry.trim().length > 0);
  const limitRecord = (item: unknown) => isRecord(item) &&
    Object.entries(item).every(([key, entry]) => key.trim().length > 0 &&
      ((typeof entry === "string" && entry.trim().length > 0) ||
        (typeof entry === "number" && Number.isFinite(entry))));
  return isRecord(value) &&
    typeof value.participant_id === "string" && value.participant_id.trim().length > 0 &&
    typeof value.integration_id === "string" && value.integration_id.trim().length > 0 &&
    typeof value.participant_type === "string" && value.participant_type.trim().length > 0 &&
    typeof value.display_name === "string" && value.display_name.trim().length > 0 &&
    typeof value.adapter_id === "string" && value.adapter_id.trim().length > 0 &&
    Number.isInteger(value.adapter_contract_version) && (value.adapter_contract_version as number) > 0 &&
    typeof value.adapter_implementation_version === "string" && value.adapter_implementation_version.trim().length > 0 &&
    Array.isArray(value.capabilities) && value.capabilities.every(item => typeof item === "string" && item.trim().length > 0) &&
    new Set(value.capabilities).size === value.capabilities.length &&
    Array.isArray(value.input_contract_versions) && value.input_contract_versions.every(item => Number.isInteger(item) && item > 0) &&
    new Set(value.input_contract_versions).size === value.input_contract_versions.length &&
    Array.isArray(value.output_contract_versions) && value.output_contract_versions.every(item => Number.isInteger(item) && item > 0) &&
    new Set(value.output_contract_versions).size === value.output_contract_versions.length &&
    typeof value.execution_location === "string" && value.execution_location.trim().length > 0 &&
    typeof value.availability === "string" && value.availability.trim().length > 0 &&
    (value.availability_observed_at === null || isTimestamp(value.availability_observed_at)) &&
    stringRecord(value.resource_requirements) && limitRecord(value.limits) &&
    typeof value.configuration_id === "string" && value.configuration_id.trim().length > 0 &&
    typeof value.configuration_revision_id === "string" && value.configuration_revision_id.trim().length > 0 &&
    typeof value.component_key === "string" && value.component_key.trim().length > 0 &&
    Number.isInteger(value.component_version) && (value.component_version as number) > 0 &&
    (value.compliance_reference === undefined || value.compliance_reference === null ||
      (typeof value.compliance_reference === "string" && value.compliance_reference.trim().length > 0));
}

function isParticipantAvailability(value: unknown): value is ParticipantAvailability {
  const triState = (item: unknown) => item === null || typeof item === "boolean";
  return isRecord(value) &&
    typeof value.workspace_id === "string" && value.workspace_id.trim().length > 0 &&
    typeof value.participant_id === "string" && value.participant_id.trim().length > 0 &&
    (value.availability === "available" || value.availability === "unavailable" || value.availability === "unknown") &&
    triState(value.transport_reachable) && triState(value.model_advertised) &&
    triState(value.completion_verified) &&
    isTimestamp(value.observed_at_utc) &&
    typeof value.probe_kind === "string" && value.probe_kind.trim().length > 0 &&
    typeof value.probe_performed === "boolean" &&
    (value.probe_performed ? value.probe_kind === "metadata_only" :
      value.probe_kind === "local_binding" && value.availability === "available") &&
    (value.timeout_seconds === undefined ||
      (Number.isInteger(value.timeout_seconds) && (value.timeout_seconds as number) >= 1 && (value.timeout_seconds as number) <= 10)) &&
    (value.evidence_reference === undefined ||
      (typeof value.evidence_reference === "string" && value.evidence_reference.trim().length > 0)) &&
    value.ephemeral === true &&
    (value.metadata_preflight === undefined ||
      (typeof value.metadata_preflight === "string" && value.metadata_preflight.trim().length > 0));
}

export function WorkspaceRegistryWorkspace() {
  const [filter, setFilter] = useState<"active" | "archived">("active");
  const [search, setSearch] = useState("");
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Workspace | null>(null);

  const [projects, setProjects] = useState<Project[]>([]);
  const [configurations, setConfigurations] = useState<Configuration[]>([]);
  const [checkouts, setCheckouts] = useState<Checkout[]>([]);
  const [revisions, setRevisions] = useState<Revision[]>([]);

  const [mode, setMode] = useState<"view" | "create">("view");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [projectId, setProjectId] = useState("");
  const [checkoutId, setCheckoutId] = useState("");
  const [configurationId, setConfigurationId] = useState("");
  const [revisionId, setRevisionId] = useState("");

  const [loading, setLoading] = useState(false);
  const [dependenciesLoading, setDependenciesLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [participants, setParticipants] = useState<ParticipantDescriptor[]>([]);
  const [participantLoading, setParticipantLoading] = useState(false);
  const [participantError, setParticipantError] = useState("");
  const [availability, setAvailability] = useState<Record<string, ParticipantAvailability>>({});
  const [availabilityLoadingId, setAvailabilityLoadingId] = useState<string | null>(null);

  const viewGeneration = useRef(0);
  const dependencyGeneration = useRef(0);
  const checkoutGeneration = useRef(0);
  const revisionGeneration = useRef(0);
  const participantGeneration = useRef(0);
  const availabilityGeneration = useRef(0);
  const savingRef = useRef(false);

  const fetchList = useCallback(async (status: "active" | "archived") => {
    const result = await api<unknown>(`/workspaces?status=${status}`);
    if (!isRecord(result) || !Array.isArray(result.items) ||
        !Number.isInteger(result.total) || (result.total as number) < result.items.length ||
        result.items.some(item => !isWorkspace(item) || item.status !== status) ||
        new Set(result.items.map(item => (item as Workspace).workspace_id)).size !== result.items.length) {
      throw new Error("Workspace list returned invalid items for the requested status.");
    }
    return result.items as Workspace[];
  }, []);

  const loadDetail = useCallback(async (id: string, token: number, expected?: Workspace) => {
    const result = await api<unknown>(`/workspaces/${encodeURIComponent(id)}`);
    if (token !== viewGeneration.current) return null;
    if (!isWorkspace(result) || result.workspace_id !== id ||
        (expected && (
          result.project_id !== expected.project_id ||
          result.configuration_id !== expected.configuration_id ||
          result.configuration_revision_id !== expected.configuration_revision_id ||
          result.checkout_id !== expected.checkout_id ||
          result.status !== expected.status ||
          result.version !== expected.version
        ))) {
      throw new Error("Workspace detail returned invalid or conflicting registry ownership.");
    }
    setSelected(result);
    return result;
  }, []);

  const refresh = useCallback(async () => {
    if (loading) return;
    const token = ++viewGeneration.current;
    setLoading(true);
    setError("");
    try {
      const items = await fetchList(filter);
      if (token !== viewGeneration.current) return;
      setWorkspaces(items);
      if (selectedId && items.some(item => item.workspace_id === selectedId)) {
        await loadDetail(selectedId, token, items.find(item => item.workspace_id === selectedId));
      } else {
        setSelectedId(null);
        setSelected(null);
        setMode("view");
      }
    } catch (e) {
      if (token === viewGeneration.current) setError(errorText(e));
    } finally {
      if (token === viewGeneration.current) setLoading(false);
    }
  }, [filter, selectedId, loading, fetchList, loadDetail]);

  useEffect(() => {
    const token = ++viewGeneration.current;
    let alive = true;
    setLoading(true);
    setError("");
    fetchList(filter)
      .then(items => {
        if (!alive || token !== viewGeneration.current) return;
        setWorkspaces(items);
        if (selectedId && items.some(item => item.workspace_id === selectedId)) {
          return loadDetail(selectedId, token, items.find(item => item.workspace_id === selectedId));
        }
        setSelectedId(null);
        setSelected(null);
        setMode("view");
        return undefined;
      })
      .catch(e => {
        if (alive && token === viewGeneration.current) setError(errorText(e));
      })
      .finally(() => {
        if (alive && token === viewGeneration.current) setLoading(false);
      });
    return () => {
      alive = false;
      viewGeneration.current += 1;
    };
  // Filter changes reload the list; selection is reconciled by ID.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  useEffect(() => {
    const token = ++dependencyGeneration.current;
    let alive = true;
    setDependenciesLoading(true);
    Promise.all([
      api<unknown>("/projects?status=active"),
      api<unknown>("/configurations?status=active"),
    ])
      .then(([projectResult, configurationResult]) => {
        if (!alive || token !== dependencyGeneration.current) return;
        if (!isRecord(projectResult) || !Array.isArray(projectResult.items) ||
            projectResult.items.some(item => !isRecord(item) ||
              typeof item.project_id !== "string" || !item.project_id.trim() ||
              typeof item.name !== "string" || !item.name.trim() || item.status !== "active") ||
            new Set(projectResult.items.map(item => (item as Project).project_id)).size !== projectResult.items.length) {
          throw new Error("Project options returned an invalid item list.");
        }
        if (!isRecord(configurationResult) || !Array.isArray(configurationResult.items) ||
            configurationResult.items.some(item => !isRecord(item) ||
              typeof item.configuration_id !== "string" || !item.configuration_id.trim() ||
              typeof item.name !== "string" || !item.name.trim() || item.status !== "active" ||
              typeof item.current_revision_id !== "string" || !item.current_revision_id.trim()) ||
            new Set(configurationResult.items.map(item => (item as Configuration).configuration_id)).size !== configurationResult.items.length) {
          throw new Error("Configuration options returned an invalid item list.");
        }
        setProjects(projectResult.items as Project[]);
        setConfigurations(configurationResult.items as Configuration[]);
      })
      .catch(e => {
        if (alive && token === dependencyGeneration.current) {
          setError(`Unable to load workspace creation options: ${errorText(e)}`);
        }
      })
      .finally(() => {
        if (alive && token === dependencyGeneration.current) {
          setDependenciesLoading(false);
        }
      });
    return () => {
      alive = false;
      dependencyGeneration.current += 1;
    };
  }, []);

  useEffect(() => {
    const token = ++checkoutGeneration.current;
    let alive = true;
    setCheckouts([]);
    setCheckoutId("");
    if (!projectId) {
      return () => {
        alive = false;
        checkoutGeneration.current += 1;
      };
    }
    api<unknown>(`/projects/${encodeURIComponent(projectId)}/checkouts`)
      .then(result => {
        if (!alive || token !== checkoutGeneration.current) return;
        if (!isRecord(result) || !Array.isArray(result.items) ||
            !Number.isInteger(result.total) || (result.total as number) < result.items.length ||
            result.items.some(item => !isRecord(item) ||
              typeof item.checkout_id !== "string" || !item.checkout_id.trim() ||
              item.project_id !== projectId ||
              typeof item.canonical_path !== "string" || !item.canonical_path.trim() ||
              typeof item.availability_status !== "string" ||
              (item.branch_or_ref !== null && typeof item.branch_or_ref !== "string")) ||
            new Set(result.items.map(item => (item as Checkout).checkout_id)).size !== result.items.length) {
          throw new Error("Checkout list returned invalid project ownership or identities.");
        }
        // B3: keep every checkout the API returned; the form offers only the
        // available ones and discloses how many were withheld (see below).
        setCheckouts(result.items as Checkout[]);
      })
      .catch(e => {
        if (alive && token === checkoutGeneration.current) {
          setError(`Unable to load available checkouts: ${errorText(e)}`);
        }
      });
    return () => {
      alive = false;
      checkoutGeneration.current += 1;
    };
  }, [projectId]);

  useEffect(() => {
    const token = ++revisionGeneration.current;
    let alive = true;
    setRevisions([]);
    setRevisionId("");
    if (!configurationId) {
      return () => {
        alive = false;
        revisionGeneration.current += 1;
      };
    }
    api<unknown>(`/configurations/${encodeURIComponent(configurationId)}/revisions`)
      .then(result => {
        if (!alive || token !== revisionGeneration.current) return;
        if (!isRecord(result) || !Array.isArray(result.items) ||
            result.items.some(item => !isRecord(item) ||
              typeof item.revision_id !== "string" || !item.revision_id.trim() ||
              item.configuration_id !== configurationId ||
              !Number.isInteger(item.revision_number) || (item.revision_number as number) < 1 ||
              typeof item.change_summary !== "string" || !isTimestamp(item.created_at)) ||
            new Set(result.items.map(item => (item as Revision).revision_id)).size !== result.items.length) {
          throw new Error("Revision list returned invalid configuration ownership.");
        }
        const items = result.items as Revision[];
        setRevisions(items);
        const configuration = configurations.find(
          item => item.configuration_id === configurationId,
        );
        const current = configuration?.current_revision_id;
        if (current && items.some(item => item.revision_id === current)) {
          setRevisionId(current);
        } else {
          // Require an explicit revision choice; never silently bind an older revision.
          setRevisionId("");
        }
      })
      .catch(e => {
        if (alive && token === revisionGeneration.current) {
          setError(`Unable to load configuration revisions: ${errorText(e)}`);
        }
      });
    return () => {
      alive = false;
      revisionGeneration.current += 1;
    };
  }, [configurationId, configurations]);

  async function selectWorkspace(id: string) {
    const token = ++viewGeneration.current;
    setError("");
    setNotice("");
    setMode("view");
    setSelectedId(id);
    setSelected(null);
    setLoading(true);
    try {
      const expected = workspaces.find(item => item.workspace_id === id);
      if (!expected) {
        throw new Error("The selected workspace is no longer in the loaded registry. Refresh the list and try again.");
      }
      await loadDetail(id, token, expected);
    } catch (e) {
      if (token === viewGeneration.current) {
        setError(errorText(e));
        setSelectedId(null);
        setSelected(null);
      }
    } finally {
      if (token === viewGeneration.current) setLoading(false);
    }
  }

  function beginCreate() {
    viewGeneration.current += 1;
    setSelectedId(null);
    setSelected(null);
    setName("");
    setDescription("");
    setProjectId("");
    setCheckoutId("");
    setConfigurationId("");
    setRevisionId("");
    setRevisions([]);
    setCheckouts([]);
    setMode("create");
    setError("");
    setNotice("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (savingRef.current) return;
    if (!name.trim() || !projectId || !configurationId || !revisionId) {
      setError("Name, project, configuration, and exact configuration revision are required.");
      return;
    }
    const selectedProject = projects.find(item => item.project_id === projectId && item.status === "active");
    const selectedConfiguration = configurations.find(item =>
      item.configuration_id === configurationId && item.status === "active");
    const selectedRevision = revisions.find(item =>
      item.revision_id === revisionId && item.configuration_id === configurationId);
    const selectedCheckout = checkoutId
      ? checkouts.find(item => item.checkout_id === checkoutId &&
          item.project_id === projectId && item.availability_status === "available")
      : null;
    if (!selectedProject || !selectedConfiguration || !selectedRevision ||
        (checkoutId && !selectedCheckout)) {
      setError("The selected project, checkout, configuration, or exact revision is no longer available. Reload the options before creating the workspace.");
      return;
    }

    const token = viewGeneration.current;
    savingRef.current = true;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const created = await api<unknown>(
        "/workspaces",
        json("POST", {
          name: name.trim(),
          description,
          project_id: projectId,
          configuration_id: configurationId,
          configuration_revision_id: revisionId,
          checkout_id: checkoutId || null,
        }),
      );
      if (!isWorkspace(created) || created.name !== name.trim() || created.status !== "active" || created.version !== 1 || created.project_id !== projectId || created.configuration_id !== configurationId || created.configuration_revision_id !== revisionId || created.checkout_id !== (checkoutId || null)) {
        throw new Error("Workspace creation returned mismatched workspace bindings.");
      }
      if (token === viewGeneration.current) {
        setWorkspaces(previous => [
          created,
          ...previous.filter(item => item.workspace_id !== created.workspace_id),
        ]);
        setSearch("");
        setSelectedId(created.workspace_id);
        setSelected(created);
        setMode("view");
        setNotice("Workspace created. Its project and exact configuration revision are now pinned.");
        setFilter("active");
      }
    } catch (e) {
      if (token === viewGeneration.current) setError(errorText(e));
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  async function changeStatus() {
    if (!selected || savingRef.current) return;
    const next = selected.status === "active" ? "archived" : "active";
    const action = next === "archived" ? "Archive" : "Reactivate";
    if (!window.confirm(`${action} workspace "${selected.name}"?`)) return;

    const token = ++viewGeneration.current;
    savingRef.current = true;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await api<unknown>(
        `/workspaces/${encodeURIComponent(selected.workspace_id)}/${next === "archived" ? "archive" : "reactivate"}`,
        json("POST", { expected_version: selected.version }),
      );
      if (!isWorkspace(updated) || updated.workspace_id !== selected.workspace_id ||
          updated.status !== next || updated.version !== selected.version + 1 ||
          updated.name !== selected.name || updated.description !== selected.description ||
          updated.project_id !== selected.project_id || updated.configuration_id !== selected.configuration_id ||
          updated.configuration_revision_id !== selected.configuration_revision_id ||
          updated.checkout_id !== selected.checkout_id || updated.created_at !== selected.created_at ||
          updated.updated_at === selected.updated_at) {
        throw new Error("Workspace status update returned an unexpected identity, version, or immutable workspace snapshot.");
      }
      if (token === viewGeneration.current) {
        setNotice(`Workspace ${next}.`);
        setWorkspaces(previous => previous.filter(
          item => item.workspace_id !== updated.workspace_id,
        ));
        setSelectedId(null);
        setSelected(null);
        setMode("view");
        setFilter(next);
      }
    } catch (e) {
      if (token === viewGeneration.current) setError(errorText(e));
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  const projectName = (id: string) =>
    projects.find(item => item.project_id === id)?.name || id;

  const configurationName = (id: string) =>
    configurations.find(item => item.configuration_id === id)?.name || id;

  const selectedRevision = revisions.find(item => item.revision_id === revisionId);
  const searchTerms = search.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const visibleWorkspaces = workspaces.filter(item => {
    const searchable = [
      item.name,
      item.description,
      item.project_id,
      item.configuration_id,
      item.configuration_revision_id,
      item.checkout_id || "",
      projectName(item.project_id),
      configurationName(item.configuration_id),
    ].join(" ").toLocaleLowerCase();
    return searchTerms.every(term => searchable.includes(term));
  });

  const loadParticipants = useCallback(async () => {
    if (!selected || selected.status !== "active") return;
    const token = ++participantGeneration.current;
    setParticipantLoading(true);
    setParticipantError("");
    try {
      const result = await api<unknown>(`/workspaces/${encodeURIComponent(selected.workspace_id)}/participants`);
      if (token !== participantGeneration.current) return;
      if (!isRecord(result)) {
        throw new Error("Runtime inspection returned a malformed response.");
      }
      if (result.workspace_id !== selected.workspace_id) {
        throw new Error("Runtime inspection returned a different workspace.");
      }
      if (result.project_id !== selected.project_id || result.configuration_id !== selected.configuration_id) {
        throw new Error("Runtime inspection returned different project or configuration ownership.");
      }
      if (result.configuration_revision_id !== selected.configuration_revision_id) {
        throw new Error("Runtime inspection returned a different pinned configuration revision.");
      }
      if (typeof result.revision_hash !== "string" || !result.revision_hash ||
          typeof result.dispatch_enabled !== "boolean" ||
          !Array.isArray(result.participants) ||
          result.participants.some(item => !isParticipantDescriptor(item) ||
            item.configuration_id !== selected.configuration_id ||
            item.configuration_revision_id !== selected.configuration_revision_id) ||
          new Set(result.participants.map(item => (item as ParticipantDescriptor).participant_id)).size !== result.participants.length) {
        throw new Error("Runtime inspection returned invalid participant metadata or duplicate identities.");
      }
      setParticipants(result.participants as ParticipantDescriptor[]);
      setAvailability({});
    } catch (e) {
      if (token === participantGeneration.current) {
        setParticipantError(errorText(e));
        setParticipants([]);
      }
    } finally {
      if (token === participantGeneration.current) setParticipantLoading(false);
    }
  }, [selected]);

  useEffect(() => {
    participantGeneration.current += 1;
    availabilityGeneration.current += 1;
    setParticipants([]);
    setAvailability({});
    setAvailabilityLoadingId(null);
    setParticipantError("");
    if (selected?.status === "active") void loadParticipants();
    return () => {
      participantGeneration.current += 1;
      availabilityGeneration.current += 1;
    };
  }, [loadParticipants, selected?.workspace_id, selected?.status]);

  async function checkParticipantAvailability(participantId: string) {
    if (!selected || availabilityLoadingId) return;
    const token = ++availabilityGeneration.current;
    setAvailabilityLoadingId(participantId);
    setParticipantError("");
    try {
      const result = await api<unknown>(
        `/workspaces/${encodeURIComponent(selected.workspace_id)}/participants/${encodeURIComponent(participantId)}/availability?timeout_seconds=4`,
      );
      if (token === availabilityGeneration.current) {
        if (!isParticipantAvailability(result) ||
            result.workspace_id !== selected.workspace_id ||
            result.participant_id !== participantId) {
          throw new Error("Participant availability returned mismatched workspace, participant, or evidence.");
        }
        setAvailability(previous => ({ ...previous, [participantId]: result }));
      }
    } catch (e) {
      if (token === availabilityGeneration.current) setParticipantError(errorText(e));
    } finally {
      if (token === availabilityGeneration.current) setAvailabilityLoadingId(null);
    }
  }

  // B3: checkout availability disclosure — the registry loads every checkout
  // for the selected project, offers only available ones, and states how many
  // were withheld instead of hiding them silently.
  const availableCheckouts = checkouts.filter(item => item.availability_status === "available");
  const hiddenCheckoutCount = checkouts.length - availableCheckouts.length;

  return (
    <div className="workspace-page configuration-page">
      <div className="workspace-heading">
        <div>
          <div className="eyebrow">WORKSPACE REGISTRY</div>
          <h1>Workspaces</h1>
          <p>Bind a project to an immutable AI configuration revision, with an optional available checkout.</p>
        </div>
        <button className="quiet-button" onClick={beginCreate} disabled={saving}>＋ New workspace</button>
      </div>

      {error && <div className="workspace-error" role="alert">{error}</div>}
      {notice && <div className="configuration-notice" role="status">{notice}</div>}

      <div className="configuration-layout">
        <aside className="configuration-list-panel" aria-label="Workspace registry" aria-busy={loading || saving}>
          <div className="configuration-list-head">
            <div className="configuration-filters">
              <button type="button" className={filter === "active" ? "selected" : ""} aria-pressed={filter === "active"} onClick={() => setFilter("active")} disabled={saving}>Active</button>
              <button type="button" className={filter === "archived" ? "selected" : ""} aria-pressed={filter === "archived"} onClick={() => setFilter("archived")} disabled={saving}>Archived</button>
            </div>
            <span role="status" aria-live="polite">{visibleWorkspaces.length === workspaces.length ? workspaces.length : `${visibleWorkspaces.length} / ${workspaces.length}`}</span>
          </div>

          <div className="checkout-search-row">
            <label className="checkout-search">
              <span>Search workspaces</span>
              <input aria-label="Search workspaces" aria-controls="workspace-registry-results" disabled={saving} value={search} onChange={event => setSearch(event.target.value)} placeholder="Name, project, configuration…" />
            </label>
            {search && <button type="button" className="quiet-button search-clear" aria-label="Clear workspace search" onClick={() => setSearch("")} disabled={saving}>Clear</button>}
          </div>

          <div id="workspace-registry-results" role="region" aria-label="Workspace results" aria-busy={loading || saving}>
          {loading && <div className="empty-state" role="status">Loading workspaces…</div>}

          {!loading && visibleWorkspaces.map(item => (
            <button
              type="button"
              className={`configuration-list-item ${selectedId === item.workspace_id ? "selected" : ""}`}
              key={item.workspace_id}
              disabled={saving}
              onClick={() => void selectWorkspace(item.workspace_id)}
            >
              <strong>{item.name}</strong>
              <small>Version {item.version} · {item.status}</small>
              <small>{item.description || "No description"}</small>
            </button>
          ))}

          {!loading && workspaces.length === 0 && (
            <div className="empty-state" role="status">
              {filter === "active" ? "No active workspaces. Create one to get started." : "No archived workspaces."}
            </div>
          )}
          {!loading && workspaces.length > 0 && visibleWorkspaces.length === 0 && (
            <div className="empty-state" role="status">No workspaces match this search.</div>
          )}
          </div>

          <button
            className="quiet-button configuration-refresh"
            disabled={loading || saving}
            onClick={() => void refresh()}
          >
            Refresh list
          </button>
        </aside>

        <section className="configuration-detail">
          {mode === "create" ? (
            <form className="configuration-editor" onSubmit={submit}>
              <div className="panel-toolbar">
                <div>
                  <h2>Create workspace</h2>
                  <p>A workspace pins one project and one exact immutable configuration revision.</p>
                </div>
                <span className="workspace-count">NEW</span>
              </div>

              <label>
                Workspace name
                <input
                  value={name}
                  onChange={e => setName(e.target.value)}
                  maxLength={200}
                  disabled={saving}
                  required
                />
              </label>

              <label>
                Description
                <textarea
                  value={description}
                  onChange={e => setDescription(e.target.value)}
                  maxLength={4000}
                  disabled={saving}
                  rows={3}
                />
              </label>

              <label>
                Project
                <select value={projectId} onChange={e => setProjectId(e.target.value)} required disabled={saving}>
                  <option value="">Select an active project…</option>
                  {projects.map(item => (
                    <option key={item.project_id} value={item.project_id}>{item.name}</option>
                  ))}
                </select>
              </label>

              <label>
                Checkout (optional)
                <select
                  value={checkoutId}
                  onChange={e => setCheckoutId(e.target.value)}
                  disabled={!projectId || saving}
                >
                  <option value="">No checkout</option>
                  {availableCheckouts.map(item => (
                    <option key={item.checkout_id} value={item.checkout_id}>
                      {item.canonical_path}{item.branch_or_ref ? ` · ${item.branch_or_ref}` : ""}
                    </option>
                  ))}
                </select>
                <small className="policy-copy">{hiddenCheckoutCount > 0 ? `${hiddenCheckoutCount} registered ${hiddenCheckoutCount === 1 ? "checkout is" : "checkouts are"} not offered because ${hiddenCheckoutCount === 1 ? "it is" : "they are"} not currently available.` : "Only checkouts currently reported as available are offered."}</small>
              </label>

              <label>
                AI configuration
                <select
                  value={configurationId}
                  onChange={e => setConfigurationId(e.target.value)}
                  required
                  disabled={saving}
                >
                  <option value="">Select an active configuration…</option>
                  {configurations.map(item => (
                    <option key={item.configuration_id} value={item.configuration_id}>{item.name}</option>
                  ))}
                </select>
              </label>

              <label>
                Exact configuration revision
                <select
                  value={revisionId}
                  onChange={e => setRevisionId(e.target.value)}
                  disabled={!configurationId || revisions.length === 0 || saving}
                  required
                >
                  <option value="">Select a revision…</option>
                  {revisions.map(item => (
                    <option key={item.revision_id} value={item.revision_id}>
                      Revision {item.revision_number}{item.change_summary ? ` · ${item.change_summary}` : ""}
                    </option>
                  ))}
                </select>
                {selectedRevision && (
                  <small className="policy-copy">
                    Selected revision created {date(selectedRevision.created_at)}. This exact revision will be pinned.
                  </small>
                )}
              </label>

              {dependenciesLoading && <div className="empty-state" role="status">Loading projects and configurations…</div>}

              {!dependenciesLoading && projects.length === 0 && (
                <div className="empty-state">No active projects are available. Register or reactivate a project first.</div>
              )}

              {!dependenciesLoading && configurations.length === 0 && (
                <div className="empty-state">No active configurations are available. Create or reactivate a configuration first.</div>
              )}

              <div className="inline-actions">
                <button
                  className="quiet-button"
                  type="submit"
                  disabled={saving || dependenciesLoading || projects.length === 0 || configurations.length === 0 || !revisionId}
                >
                  {saving ? "Creating…" : "Create workspace"}
                </button>
                <button
                  className="quiet-button"
                  type="button"
                  disabled={saving}
                  onClick={() => setMode("view")}
                >
                  Cancel
                </button>
              </div>

              <p className="policy-copy">
                The backend revalidates the project, configuration, revision ownership, and optional checkout availability when creating the workspace. Workspace bindings are immutable; create another workspace to use a different binding.
              </p>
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
                <span>Created <strong>{date(selected.created_at)}</strong></span>
                <span>Updated <strong>{date(selected.updated_at)}</strong></span>
              </div>

              <div className="inline-actions configuration-actions">
                <button
                  className="quiet-button"
                  disabled={saving}
                  onClick={() => void changeStatus()}
                >
                  {selected.status === "active" ? "Archive" : "Reactivate"}
                </button>
                <button
                  className="quiet-button"
                  disabled={loading || saving}
                  onClick={() => void refresh()}
                >
                  Reload from server
                </button>
              </div>

              <section className="configuration-section">
                <div className="panel-toolbar">
                  <div>
                    <h3>Workspace bindings</h3>
                    <p>These references are fixed for this workspace.</p>
                  </div>
                </div>

                <div className="project-fields">
                  <div><small>Project ID</small><strong>{selected.project_id}</strong></div>
                  <div><small>Project name</small><strong>{projectName(selected.project_id)}</strong></div>
                  <div><small>Configuration ID</small><strong>{selected.configuration_id}</strong></div>
                  <div><small>Configuration name</small><strong>{configurationName(selected.configuration_id)}</strong></div>
                  <div><small>Configuration revision ID</small><strong>{selected.configuration_revision_id}</strong></div>
                  <div><small>Checkout ID</small><strong>{selected.checkout_id || "None"}</strong></div>
                </div>

                <p className="policy-copy">
                  The configuration revision is pinned by ID, not by the configuration's moving current-revision pointer. Archiving or reactivating a workspace does not rewrite its bindings.
                </p>
              </section>

              <section className="configuration-section">
                <div className="panel-toolbar">
                  <div>
                    <h3>Bound participants</h3>
                    <p>Runtime participants resolved from this workspace's exact pinned revision. Inspection does not authorize invocation.</p>
                  </div>
                  <button className="quiet-button" disabled={participantLoading || selected.status !== "active"} onClick={() => void loadParticipants()}>
                    {participantLoading ? "Inspecting…" : "Refresh participants"}
                  </button>
                </div>
                {participantError && <div className="workspace-error" role="alert">{participantError}</div>}
                {participantLoading && <div className="empty-state" role="status">Resolving the pinned runtime…</div>}
                {!participantLoading && participants.length === 0 && !participantError && (
                  <div className="empty-state">No executable participants are available for this workspace revision.</div>
                )}
                <div className="record-list">
                  {participants.map(participant => {
                    const observed = availability[participant.participant_id];
                    return <article className="record-card" key={participant.participant_id}>
                      <div className="record-top">
                        <span className="record-category">{participant.participant_type}</span>
                        <span>{participant.availability}</span>
                        <span>{participant.execution_location}</span>
                      </div>
                      <p><strong>{participant.display_name}</strong></p>
                      <div className="record-bottom">
                        <small>{participant.adapter_id} v{participant.adapter_contract_version} · {participant.adapter_implementation_version}</small>
                        <small>Capabilities: {participant.capabilities.join(", ") || "None declared"}</small>
                        <small>Component: {participant.component_key} v{participant.component_version}</small>
                        <small>Revision: {participant.configuration_revision_id}</small>
                      </div>
                      {participant.adapter_id === "openai_compatible_chat" && (
                        <div className="inline-actions">
                          <button className="quiet-button" disabled={availabilityLoadingId !== null} onClick={() => void checkParticipantAvailability(participant.participant_id)}>
                            {availabilityLoadingId === participant.participant_id ? "Checking…" : "Check metadata availability"}
                          </button>
                        </div>
                      )}
                      {observed && (
                        <div className="record-bottom">
                          <small>Participant availability: {observed.availability} · metadata: {observed.metadata_preflight || observed.probe_kind}</small>
                          <small>Transport reachable: {observed.transport_reachable === null ? "unknown" : observed.transport_reachable ? "yes" : "no"} · model advertised: {observed.model_advertised === null ? "unknown" : observed.model_advertised ? "yes" : "no"}</small>
                          <small>Completion verified: {observed.completion_verified === null ? "not tested" : observed.completion_verified ? "yes" : "no"} · observation: {date(observed.observed_at_utc)}</small>
                          <small>This metadata-only result is ephemeral and does not prove a completion will succeed.</small>
                        </div>
                      )}
                    </article>;
                  })}
                </div>
              </section>
            </>
          ) : (
            <div className="configuration-empty">
              <h2>{loading ? "Loading workspace…" : "Select a workspace"}</h2>
              <p>{loading ? "Retrieving the latest workspace record." : "Choose a workspace from the list, or create a new one."}</p>
              {!loading && (
                <button className="quiet-button" onClick={beginCreate} disabled={saving}>＋ New workspace</button>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
