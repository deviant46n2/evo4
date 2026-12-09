import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

const API = (import.meta.env.VITE_EVO_API_BASE || "http://127.0.0.1:8765/api/v1").replace(/\/$/, "");

type Configuration = {
  configuration_id: string;
  name: string;
  description: string;
  status: "active" | "archived";
  current_revision_id: string;
  created_at: string;
  updated_at: string;
  version: number;
};

type Revision = {
  revision_id: string;
  configuration_id: string;
  revision_number: number;
  schema_version: number;
  definition: Record<string, unknown>;
  content_hash: string;
  parent_revision_id: string | null;
  change_summary: string;
  created_at: string;
  provenance: Record<string, unknown>;
};

type RevisionResult = {
  configuration: Configuration;
  revision: Revision;
};

type ConfigurationList = { items: Configuration[]; total: number };
type RevisionList = { items: Revision[]; total: number };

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
      // Keep the HTTP status text when the response is not JSON.
    }
    throw new ApiError(detail, response.status);
  }
  return response.json() as Promise<T>;
}

function json(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

function errorText(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) {
    return `Version conflict: ${error.message}. Your local edits have been preserved. Reload the configuration before attempting another change.`;
  }
  return error instanceof Error ? error.message : String(error);
}

function pretty(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

function parseDefinition(source: string): Record<string, unknown> {
  const value: unknown = JSON.parse(source);
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("The configuration definition must be a JSON object.");
  }
  return value as Record<string, unknown>;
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

function isConfiguration(value: unknown): value is Configuration {
  return isRecord(value) &&
    typeof value.configuration_id === "string" && value.configuration_id.trim().length > 0 &&
    typeof value.name === "string" && value.name.trim().length > 0 &&
    typeof value.description === "string" &&
    (value.status === "active" || value.status === "archived") &&
    typeof value.current_revision_id === "string" && value.current_revision_id.trim().length > 0 &&
    isTimestamp(value.created_at) && isTimestamp(value.updated_at) &&
    Number.isInteger(value.version) && (value.version as number) > 0;
}

function isRevision(value: unknown, configurationId?: string): value is Revision {
  return isRecord(value) &&
    typeof value.revision_id === "string" && value.revision_id.trim().length > 0 &&
    typeof value.configuration_id === "string" && value.configuration_id.trim().length > 0 &&
    (!configurationId || value.configuration_id === configurationId) &&
    Number.isInteger(value.revision_number) && (value.revision_number as number) > 0 &&
    Number.isInteger(value.schema_version) && (value.schema_version as number) > 0 &&
    isRecord(value.definition) &&
    typeof value.content_hash === "string" && value.content_hash.trim().length > 0 &&
    (value.parent_revision_id === null ||
      (typeof value.parent_revision_id === "string" && value.parent_revision_id.trim().length > 0)) &&
    typeof value.change_summary === "string" &&
    isTimestamp(value.created_at) &&
    isRecord(value.provenance);
}

function isRevisionResult(value: unknown): value is RevisionResult {
  return isRecord(value) && isConfiguration(value.configuration) &&
    isRevision(value.revision, value.configuration.configuration_id);
}

// D-039 batch 2: the backing-runtime strip. Status vocabulary mirrors the
// backend resolver's honest states; labels disclose ownership the way the
// model console does ("not started by Evo" next to unverified servers).
type RuntimeServerState = "supervised" | "orphaned" | "external" | "stopped" | "not-running";
type RuntimeServer = {
  state: RuntimeServerState;
  pid: number | null;
  listening: boolean;
  provided_models: string[] | null;
  note: string;
};
type RuntimeLaunch = {
  backend: string;
  context_size: number;
  model_file: string;
  backend_executable: string | null;
  plan: {
    model_path: string;
    argv: string[];
    working_directory: string;
    context_size: number;
    port: number;
    fingerprint: string;
  };
};
type RuntimeBacking = {
  component: string;
  endpoint: string;
  port: number;
  model_name: string;
  server: RuntimeServer;
  launch: RuntimeLaunch | null;
  not_launchable_reason: string | null;
};
type ConfigurationRuntime = {
  configuration_id: string;
  status: string;
  checked_at: string;
  backing: RuntimeBacking[];
  note: string | null;
};

const RUNTIME_STATE_LABEL: Record<RuntimeServerState, string> = {
  supervised: "running · supervised by Evo",
  orphaned: "running · launching Evo session ended, not supervised",
  external: "running · not started by Evo",
  stopped: "stopped",
  "not-running": "not running",
};

function isRuntimeBacking(value: unknown): value is RuntimeBacking {
  if (!isRecord(value) || typeof value.component !== "string" ||
      typeof value.endpoint !== "string" || typeof value.port !== "number" ||
      typeof value.model_name !== "string" || !isRecord(value.server) ||
      typeof value.server.state !== "string" ||
      !(value.server.state in RUNTIME_STATE_LABEL) ||
      typeof value.server.note !== "string" ||
      !(value.launch === null || isRecord(value.launch)) ||
      !(value.not_launchable_reason === null || typeof value.not_launchable_reason === "string")) {
    return false;
  }
  return true;
}

export function ConfigurationsWorkspace() {
  const [filter, setFilter] = useState<"active" | "archived">("active");
  const [configurations, setConfigurations] = useState<Configuration[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Configuration | null>(null);
  const [revisions, setRevisions] = useState<Revision[]>([]);
  const [selectedRevision, setSelectedRevision] = useState<Revision | null>(null);
  const [runtime, setRuntime] = useState<ConfigurationRuntime | null>(null);
  const [runtimeLoading, setRuntimeLoading] = useState(false);
  const [runtimeBusy, setRuntimeBusy] = useState(false);

  const [definition, setDefinition] = useState("{}");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [changeSummary, setChangeSummary] = useState("");
  const [mode, setMode] = useState<"view" | "create" | "edit">("view");
  const detailGeneration = useRef(0);
  const revisionInspectGeneration = useRef(0);
  const runtimeGeneration = useRef(0);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadConfigurations = useCallback(async (status: "active" | "archived") => {
    const result = await api<unknown>(`/configurations?status=${status}`);
    if (!isRecord(result) || !Array.isArray(result.items) ||
        !Number.isInteger(result.total) || (result.total as number) < result.items.length ||
        result.items.some(item => !isConfiguration(item) || item.status !== status) ||
        new Set(result.items.map(item => (item as Configuration).configuration_id)).size !== result.items.length) {
      throw new Error("Configuration list returned invalid items for the requested status.");
    }
    // Keep this helper pure with respect to React state. Callers commit only after
    // checking their own request generation so stale responses cannot win races.
    return result.items as Configuration[];
  }, []);

  const loadDetail = useCallback(async (id: string, generation: number, expected?: Configuration) => {
    const [configurationResult, historyResult] = await Promise.all([
      api<unknown>(`/configurations/${encodeURIComponent(id)}`),
      api<unknown>(`/configurations/${encodeURIComponent(id)}/revisions`),
    ]);
    if (generation !== detailGeneration.current) return null;
    if (!isConfiguration(configurationResult) || configurationResult.configuration_id !== id ||
        (expected && (
          configurationResult.status !== expected.status ||
          configurationResult.version !== expected.version
        ))) {
      throw new Error("Configuration detail returned an invalid, different, or stale configuration snapshot.");
    }
    if (!isRecord(historyResult) || !Array.isArray(historyResult.items) ||
        !Number.isInteger(historyResult.total) || (historyResult.total as number) < historyResult.items.length ||
        historyResult.items.some(item => !isRevision(item, id)) ||
        new Set(historyResult.items.map(item => (item as Revision).revision_id)).size !== historyResult.items.length ||
        new Set(historyResult.items.map(item => (item as Revision).revision_number)).size !== historyResult.items.length ||
        !historyResult.items.some(item => (item as Revision).revision_id === configurationResult.current_revision_id)) {
      throw new Error("Configuration history returned invalid ownership, duplicate revisions, or a missing current revision.");
    }
    const history = historyResult.items as Revision[];
    setSelected(configurationResult);
    setRevisions(history);
    return { configuration: configurationResult, revisions: history };
  }, []);

  const refresh = useCallback(async () => {
    if (loading) return;
    const generation = ++detailGeneration.current;
    setLoading(true);
    setError("");
    try {
      const items = await loadConfigurations(filter);
      if (generation !== detailGeneration.current) return;
      setConfigurations(items);
      if (selectedId && items.some(item => item.configuration_id === selectedId)) {
        await loadDetail(selectedId, generation, items.find(item => item.configuration_id === selectedId));
      } else {
        setSelectedId(null);
        setSelected(null);
        setRevisions([]);
        setSelectedRevision(null);
        setMode("view");
      }
    } catch (e) {
      if (generation === detailGeneration.current) setError(errorText(e));
    } finally {
      if (generation === detailGeneration.current) setLoading(false);
    }
  }, [filter, selectedId, loading, loadConfigurations, loadDetail]);

  useEffect(() => {
    const generation = ++detailGeneration.current;
    let alive = true;
    setLoading(true);
    setError("");
    loadConfigurations(filter)
      .then(items => {
        if (!alive || generation !== detailGeneration.current) return;
        setConfigurations(items);
        if (selectedId && items.some(item => item.configuration_id === selectedId)) {
          return loadDetail(selectedId, generation, items.find(item => item.configuration_id === selectedId));
        }
        setSelectedId(null);
        setSelected(null);
        setRevisions([]);
        setSelectedRevision(null);
        setMode("view");
        return undefined;
      })
      .catch(e => {
        if (alive && generation === detailGeneration.current) setError(errorText(e));
      })
      .finally(() => {
        if (alive && generation === detailGeneration.current) setLoading(false);
      });
    return () => {
      alive = false;
      detailGeneration.current += 1;
    };
  // Filter changes intentionally reload the list; selection is reconciled by ID.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  const refreshRuntime = useCallback(async (id: string) => {
    const generation = ++runtimeGeneration.current;
    setRuntimeLoading(true);
    try {
      const result = await api<unknown>(`/configurations/${encodeURIComponent(id)}/runtime`);
      if (generation !== runtimeGeneration.current) return;
      if (!isRecord(result) || !Array.isArray(result.backing) ||
          result.backing.some(item => !isRuntimeBacking(item))) {
        throw new Error("Configuration runtime returned an invalid backing-runtime snapshot.");
      }
      setRuntime(result as ConfigurationRuntime);
    } catch (e) {
      if (generation !== runtimeGeneration.current) return;
      setRuntime(null);
      setError(errorText(e));
    } finally {
      if (generation === runtimeGeneration.current) setRuntimeLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!selectedId) {
      runtimeGeneration.current += 1;
      setRuntime(null);
      setRuntimeLoading(false);
      return;
    }
    void refreshRuntime(selectedId);
    return () => { runtimeGeneration.current += 1; };
  }, [selectedId, refreshRuntime]);

  async function selectConfiguration(id: string) {
    const generation = ++detailGeneration.current;
    setError("");
    setNotice("");
    setSelectedRevision(null);
    setMode("view");
    setSelectedId(id);
    setLoading(true);
    try {
      const expected = configurations.find(item => item.configuration_id === id);
      if (!expected) throw new Error("The selected configuration is no longer in the loaded registry. Refresh the list and try again.");
      await loadDetail(id, generation, expected);
    } catch (e) {
      if (generation === detailGeneration.current) {
        setError(errorText(e));
        setSelectedId(null);
        setSelected(null);
      }
    } finally {
      if (generation === detailGeneration.current) setLoading(false);
    }
  }

  function beginCreate() {
    detailGeneration.current += 1;
    setError("");
    setNotice("");
    setSelectedId(null);
    setSelected(null);
    setRevisions([]);
    setSelectedRevision(null);
    setName("");
    setDescription("");
    setChangeSummary("");
    setDefinition("{}");
    setMode("create");
  }

  function beginRevision() {
    if (!selected || selected.status !== "active") return;
    const current = revisions.find(item => item.revision_id === selected.current_revision_id);
    setDefinition(pretty(current?.definition ?? {}));
    setName(selected.name);
    setDescription(selected.description);
    setChangeSummary("");
    setSelectedRevision(null);
    setMode("edit");
    setError("");
    setNotice("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (saving) return;

    let parsed: Record<string, unknown>;
    try {
      parsed = parseDefinition(definition);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return;
    }

    setSaving(true);
    revisionInspectGeneration.current += 1;
    setError("");
    setNotice("");
    try {
      if (mode === "create") {
        const result = await api<unknown>("/configurations", json({
          name: name.trim(),
          description,
          change_summary: changeSummary,
          definition: parsed,
        }));
        if (!isRevisionResult(result) ||
          !result.configuration.configuration_id ||
          result.configuration.name !== name.trim() ||
          result.configuration.status !== "active" ||
          result.configuration.version !== 1 ||
          result.revision.configuration_id !== result.configuration.configuration_id ||
          result.configuration.current_revision_id !== result.revision.revision_id ||
          result.revision.revision_number !== 1 ||
          !result.revision.revision_id
        ) {
          throw new Error("Configuration creation returned mismatched configuration or revision identity.");
        }
        setSelectedId(result.configuration.configuration_id);
        setSelected(result.configuration);
        setRevisions([result.revision]);
        setSelectedRevision(result.revision);
        setMode("view");
        setNotice("Configuration created.");
        if (filter !== "active") {
          setFilter("active");
        } else {
          setConfigurations(await loadConfigurations("active"));
        }
      } else if (mode === "edit" && selected) {
        const previousRevision = revisions.find(item => item.revision_id === selected.current_revision_id);
        if (!previousRevision) {
          throw new Error("The current configuration revision is missing from the loaded history. Reload before editing.");
        }
        const result = await api<unknown>(
          `/configurations/${encodeURIComponent(selected.configuration_id)}/revisions`,
          json({
            definition: parsed,
            expected_version: selected.version,
            parent_revision_id: selected.current_revision_id,
            change_summary: changeSummary,
            name: name.trim(),
            description,
          }),
        );
        if (!isRevisionResult(result) ||
          result.configuration.configuration_id !== selected.configuration_id ||
          result.configuration.status !== selected.status ||
          result.configuration.name !== name.trim() ||
          result.configuration.description !== description ||
          result.configuration.created_at !== selected.created_at ||
          result.configuration.version !== selected.version + 1 ||
          result.configuration.updated_at === selected.updated_at ||
          result.revision.configuration_id !== selected.configuration_id ||
          result.configuration.current_revision_id !== result.revision.revision_id ||
          result.revision.parent_revision_id !== selected.current_revision_id ||
          result.revision.revision_number !== previousRevision.revision_number + 1 ||
          !result.revision.revision_id ||
          result.revision.revision_id === selected.current_revision_id
        ) {
          throw new Error("Revision creation returned mismatched configuration or revision identity.");
        }
        setSelected(result.configuration);
        setRevisions(previous => [result.revision, ...previous]);
        setSelectedRevision(result.revision);
        setMode("view");
        setNotice(`Revision ${result.revision.revision_number} created.`);
        setConfigurations(await loadConfigurations(filter));
      }
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function inspectRevision(revision: Revision) {
    const generation = detailGeneration.current;
    const request = ++revisionInspectGeneration.current;
    const configurationId = selected?.configuration_id;
    if (!configurationId || revision.configuration_id !== configurationId || saving) return;
    setError("");
    setNotice("");
    try {
      const full = await api<unknown>(
        `/configurations/${encodeURIComponent(configurationId)}/revisions/${encodeURIComponent(revision.revision_id)}`,
      );
      if (!isRevision(full, configurationId) || full.revision_id !== revision.revision_id) {
        throw new Error("Revision detail returned a different configuration revision.");
      }
      if (generation === detailGeneration.current && request === revisionInspectGeneration.current) {
        setSelectedRevision(full);
      }
    } catch (e) {
      if (generation === detailGeneration.current && request === revisionInspectGeneration.current) {
        setError(errorText(e));
      }
    }
  }

  async function restoreRevision(revision: Revision) {
    if (!selected || saving) return;
    const previousRevision = revisions.find(item => item.revision_id === selected.current_revision_id);
    if (!previousRevision || revision.configuration_id !== selected.configuration_id ||
        !revisions.some(item => item.revision_id === revision.revision_id)) {
      setError("The selected revision is not part of the loaded configuration history. Reload before restoring.");
      return;
    }
    const summary = window.prompt(
      `Restore revision ${revision.revision_number} as a new current revision.\n\nDescribe this change:`,
      `Restore revision ${revision.revision_number}`,
    );
    if (summary === null) return;

    setSaving(true);
    revisionInspectGeneration.current += 1;
    setError("");
    setNotice("");
    try {
      const result = await api<unknown>(
        `/configurations/${encodeURIComponent(selected.configuration_id)}/restore/${encodeURIComponent(revision.revision_id)}`,
        json({
          expected_version: selected.version,
          change_summary: summary,
        }),
      );
      if (!isRevisionResult(result) ||
        result.configuration.configuration_id !== selected.configuration_id ||
        result.configuration.status !== selected.status ||
        result.configuration.name !== selected.name ||
        result.configuration.description !== selected.description ||
        result.configuration.created_at !== selected.created_at ||
        result.revision.configuration_id !== selected.configuration_id ||
        result.configuration.current_revision_id !== result.revision.revision_id ||
        result.configuration.version !== selected.version + 1 ||
        result.configuration.updated_at === selected.updated_at ||
        result.revision.parent_revision_id !== selected.current_revision_id ||
        result.revision.revision_number !== previousRevision.revision_number + 1 ||
        !result.revision.revision_id ||
        result.revision.revision_id === revision.revision_id
      ) {
        throw new Error("Revision restore returned mismatched configuration or revision identity.");
      }
      setSelected(result.configuration);
      setRevisions(previous => [result.revision, ...previous]);
      setSelectedRevision(result.revision);
      setNotice(`Restored as new revision ${result.revision.revision_number}. Previous revisions remain intact.`);
      setConfigurations(await loadConfigurations(filter));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function changeStatus() {
    if (!selected || saving) return;
    const nextStatus = selected.status === "active" ? "archived" : "active";
    const action = nextStatus === "archived" ? "Archive" : "Reactivate";
    if (!window.confirm(`${action} "${selected.name || "Untitled configuration"}"?`)) return;

    detailGeneration.current += 1;
    revisionInspectGeneration.current += 1;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await api<unknown>(
        `/configurations/${encodeURIComponent(selected.configuration_id)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: nextStatus, expected_version: selected.version }),
        },
      );
      if (!isConfiguration(updated) || updated.configuration_id !== selected.configuration_id ||
          updated.status !== nextStatus || updated.version !== selected.version + 1 ||
          updated.current_revision_id !== selected.current_revision_id ||
          updated.name !== selected.name || updated.description !== selected.description ||
          updated.created_at !== selected.created_at || updated.updated_at === selected.updated_at) {
        throw new Error("Configuration status update returned an unexpected identity, version, or immutable configuration snapshot.");
      }
      setSelected(updated);
      setNotice(`Configuration ${nextStatus}.`);
      setFilter(nextStatus);
      setConfigurations(previous => previous.filter(item => item.configuration_id !== updated.configuration_id));
      setSelectedId(null);
      setSelected(null);
      setRevisions([]);
      setSelectedRevision(null);
      setMode("view");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  // D-039 batch 2: start/stop reuse the model console's exact safety
  // contract — approval-pinned launch behind an explicit confirmation,
  // confirmed exact-PID stop, and a start that reports "loading", never
  // "ready": a process start is not verified inference.
  async function startBacking(backing: RuntimeBacking) {
    if (!selected || selected.status !== "active" || runtimeBusy || !backing.launch) return;
    const launch = backing.launch;
    const plan = launch.plan;
    const ok = window.confirm(
      "Start the runtime backing this configuration?\n\n" +
      "Model file: " + plan.model_path + "\n" +
      "Backend: " + launch.backend + "\n" +
      "Context: " + plan.context_size + " tokens\n" +
      "Endpoint: http://127.0.0.1:" + plan.port + "\n\n" +
      "Command: " + plan.argv.join(" ") + "\n\n" +
      "Evo starts this process group under your approval and keeps stop control."
    );
    if (!ok) return;
    setRuntimeBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api<{pid: number; endpoint: string}>(
        "/hardware/model-console/launch",
        json({
          model_path: plan.model_path, backend: launch.backend,
          context_size: launch.context_size, port: plan.port,
          backend_executable: launch.backend_executable || undefined,
          fingerprint: plan.fingerprint, approved: true,
        }),
      );
      setNotice(`Started ${backing.model_name || "backing model"} · pid ${result.pid} · loading on ${result.endpoint}`);
      await refreshRuntime(selected.configuration_id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setRuntimeBusy(false);
    }
  }

  async function stopBacking(backing: RuntimeBacking) {
    if (!selected || selected.status !== "active" || runtimeBusy) return;
    const external = backing.server.state === "external";
    const ok = window.confirm(
      "Stop the server backing this configuration?\n\n" +
      (external
        ? "Evo did not start this server. It will verify the exact PID owning " +
          backing.endpoint + " and send SIGTERM to that one process only."
        : "Evo will verify the exact PID owning " +
          backing.endpoint + " and send SIGTERM to that one process only.") +
      "\n\nThe configuration definition stays intact; only this local server stops."
    );
    if (!ok) return;
    setRuntimeBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await api<{stopped: boolean; pid?: number}>(
        "/hardware/model-console/stop",
        json({port: backing.port, confirmed: true}),
      );
      setNotice(result.stopped
        ? `Stopped the server on ${backing.endpoint}.`
        : `Signal sent to the server on ${backing.endpoint} — verify before retrying.`);
      await refreshRuntime(selected.configuration_id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setRuntimeBusy(false);
    }
  }

  const currentRevision = revisions.find(
    item => item.revision_id === selected?.current_revision_id,
  );

  return (
    <div className="workspace-page configuration-page">
      <div className="workspace-heading">
        <div>
          <div className="eyebrow">MODEL AND AGENT SETUP</div>
          <h1>AI Configurations</h1>
          <p>Versioned, immutable configuration definitions. Changes create revisions; they never overwrite history.</p>
        </div>
        <button className="quiet-button" onClick={beginCreate} disabled={saving}>＋ New configuration</button>
      </div>

      {error && <div className="workspace-error" role="alert">{error}</div>}
      {notice && <div className="configuration-notice" role="status">{notice}</div>}

      <div className="configuration-layout">
        <aside className="configuration-list-panel" aria-label="Configuration registry" aria-busy={loading || saving}>
          <div className="configuration-list-head">
            <div className="configuration-filters">
              <button type="button" className={filter === "active" ? "selected" : ""} aria-pressed={filter === "active"} onClick={() => setFilter("active")} disabled={saving}>Active</button>
              <button type="button" className={filter === "archived" ? "selected" : ""} aria-pressed={filter === "archived"} onClick={() => setFilter("archived")} disabled={saving}>Archived</button>
            </div>
            <span role="status" aria-live="polite">{configurations.length}</span>
          </div>
          {loading && <div className="empty-state" role="status">Loading configurations…</div>}
          {!loading && configurations.map(item => (
            <button
              type="button"
              className={`configuration-list-item ${selectedId === item.configuration_id ? "selected" : ""}`}
              key={item.configuration_id}
              onClick={() => void selectConfiguration(item.configuration_id)}
              disabled={saving}
            >
              <strong>{item.name || "Untitled configuration"}</strong>
              <small>Version {item.version} · {item.status}</small>
              <small>{item.description || "No description"}</small>
            </button>
          ))}
          {!loading && configurations.length === 0 && (
            <div className="empty-state" role="status">
              {filter === "active" ? "No active configurations. Create one to get started." : "No archived configurations."}
            </div>
          )}
          <button className="quiet-button configuration-refresh" disabled={loading || saving} onClick={() => void refresh()}>Refresh list</button>
        </aside>

        <section className="configuration-detail">
          {mode === "create" || mode === "edit" ? (
            <form className="configuration-editor" onSubmit={submit}>
              <div className="panel-toolbar">
                <div>
                  <h2>{mode === "create" ? "Create configuration" : "Create new revision"}</h2>
                  <p>{mode === "create" ? "A new configuration starts at revision 1." : `Saving creates a new immutable revision from version ${selected?.version}.`}</p>
                </div>
                <span className="workspace-count">{mode === "create" ? "NEW" : "VERSIONED"}</span>
              </div>

              <label>
                Name
                <input value={name} onChange={e => setName(e.target.value)} maxLength={200} disabled={saving} placeholder="e.g. Local coding agent" />
              </label>
              <label>
                Description
                <textarea value={description} onChange={e => setDescription(e.target.value)} maxLength={4000} rows={2} disabled={saving} />
              </label>
              <label>
                Change summary
                <input value={changeSummary} onChange={e => setChangeSummary(e.target.value)} maxLength={2000} disabled={saving} placeholder="What does this configuration change?" />
              </label>
              <label>
                Configuration definition (JSON object)
                <textarea
                  className="configuration-json-editor"
                  value={definition}
                  onChange={e => setDefinition(e.target.value)}
                  spellCheck={false}
                  rows={18}
                  required
                  disabled={saving}
                />
              </label>
              <div className="inline-actions">
                <button className="quiet-button" type="submit" disabled={saving}>{saving ? "Saving…" : mode === "create" ? "Create configuration" : "Create revision"}</button>
                <button className="quiet-button" type="button" disabled={saving} onClick={() => setMode("view")}>Cancel</button>
              </div>
              <p className="policy-copy">Definitions are stored as JSON. Do not put passwords, API keys, or other raw credentials in this editor; use the backend's supported secret-reference mechanism.</p>
            </form>
          ) : selected ? (
            <>
              <div className="panel-toolbar">
                <div>
                  <h2>{selected.name || "Untitled configuration"}</h2>
                  <p>{selected.description || "No description"}</p>
                </div>
                <span className={`run-status ${selected.status}`}>{selected.status}</span>
              </div>

              <div className="configuration-meta">
                <span>Version <strong>{selected.version}</strong></span>
                <span>Revisions <strong>{revisions.length}</strong></span>
                <span>Created <strong>{date(selected.created_at)}</strong></span>
              </div>

              <div className="inline-actions configuration-actions">
                {selected.status === "active" && <button className="quiet-button" disabled={saving} onClick={beginRevision}>＋ New revision</button>}
                <button className="quiet-button" disabled={saving} onClick={() => void changeStatus()}>{selected.status === "active" ? "Archive" : "Reactivate"}</button>
                <button className="quiet-button" disabled={loading || saving} onClick={() => void refresh()}>Reload from server</button>
              </div>

              <section className="configuration-section" aria-label="Backing runtime" aria-busy={runtimeLoading}>
                <div className="panel-toolbar">
                  <div>
                    <h3>Backing runtime</h3>
                    <p>Local model servers this configuration points at. Start and stop reuse the model console's approval and confirmation gates.</p>
                  </div>
                  {runtime && <span className="workspace-count">{runtime.backing.length} local</span>}
                </div>
                {runtimeLoading && <div className="empty-state" role="status">Checking the backing runtime…</div>}
                {!runtimeLoading && !runtime && (
                  <div className="empty-state" role="status">No backing-runtime information. Use “Reload from server” to retry.</div>
                )}
                {!runtimeLoading && runtime && runtime.backing.length === 0 && (
                  <div className="empty-state" role="status">{runtime.note || "This configuration has no local backing runtime."}</div>
                )}
                {!runtimeLoading && runtime && runtime.backing.map(backing => {
                  const running = backing.server.state === "supervised" ||
                    backing.server.state === "orphaned" || backing.server.state === "external";
                  const owned = backing.server.state === "supervised" || backing.server.state === "orphaned";
                  return (
                    <article className="console-run-row" key={backing.component}>
                      <span className={"console-run-dot" + (owned ? " owned" : "")} aria-hidden="true" />
                      <div className="console-run-copy">
                        <strong>{backing.model_name || backing.component}</strong>
                        <small>
                          {backing.endpoint} · {RUNTIME_STATE_LABEL[backing.server.state]}
                          {backing.server.pid != null ? " · pid " + backing.server.pid : ""}
                        </small>
                        <small>{running ? backing.server.note : (backing.not_launchable_reason || backing.server.note)}</small>
                      </div>
                      {selected.status === "active" && running && (
                        <button type="button" className="console-row-stop" disabled={runtimeBusy || saving}
                          onClick={() => void stopBacking(backing)}>Stop</button>
                      )}
                      {selected.status === "active" && !running && backing.launch && (
                        <button type="button" className="quiet-button" disabled={runtimeBusy || saving}
                          onClick={() => void startBacking(backing)}>Start</button>
                      )}
                    </article>
                  );
                })}
              </section>

              <section className="configuration-section">
                <div className="panel-toolbar">
                  <div><h3>Current revision</h3><p>{currentRevision ? `Revision ${currentRevision.revision_number} · ${currentRevision.change_summary || "No change summary"}` : "Current revision details"}</p></div>
                </div>
                {currentRevision ? (
                  <pre className="configuration-json">{pretty(currentRevision.definition)}</pre>
                ) : (
                  <div className="empty-state" role="status">Loading current revision details, or no revision is available.</div>
                )}
              </section>

              <section className="configuration-section">
                <div className="panel-toolbar">
                  <div><h3>Revision history</h3><p>Select a revision to inspect it or restore it as a new revision.</p></div>
                  <span className="workspace-count">{revisions.length} revisions</span>
                </div>
                <div className="configuration-revisions">
                  {revisions.map(revision => (
                    <article className={`configuration-revision ${selectedRevision?.revision_id === revision.revision_id ? "selected" : ""}`} key={revision.revision_id}>
                      <button type="button" className="configuration-revision-main" disabled={saving} onClick={() => void inspectRevision(revision)}>
                        <strong>Revision {revision.revision_number}</strong>
                        <small>{date(revision.created_at)}</small>
                        <small>{revision.change_summary || "No change summary"}</small>
                        {revision.revision_id === selected.current_revision_id && <span className="revision-current">CURRENT</span>}
                      </button>
                      <div className="inline-actions">
                        <button type="button" className="quiet-button" disabled={saving} onClick={() => void inspectRevision(revision)}>Inspect</button>
                        {selected.status === "active" && revision.revision_id !== selected.current_revision_id && (
                          <button className="quiet-button" disabled={saving} onClick={() => void restoreRevision(revision)}>Restore as new revision</button>
                        )}
                      </div>
                    </article>
                  ))}
                  {revisions.length === 0 && <div className="empty-state" role="status">No revision history returned.</div>}
                </div>
              </section>

              {selectedRevision && (
                <section className="configuration-section">
                  <div className="panel-toolbar">
                    <div><h3>Revision {selectedRevision.revision_number} details</h3><p>Immutable revision content and provenance.</p></div>
                    <button type="button" className="quiet-button" onClick={() => setSelectedRevision(null)}>Close</button>
                  </div>
                  <div className="configuration-meta">
                    <span>Schema <strong>{selectedRevision.schema_version}</strong></span>
                    <span>Hash <strong>{selectedRevision.content_hash.slice(0, 16)}…</strong></span>
                    <span>Parent <strong>{selectedRevision.parent_revision_id || "None"}</strong></span>
                  </div>
                  <pre className="configuration-json">{pretty(selectedRevision.definition)}</pre>
                  <details className="configuration-provenance">
                    <summary>Provenance metadata</summary>
                    <pre className="configuration-json">{pretty(selectedRevision.provenance)}</pre>
                  </details>
                </section>
              )}
            </>
          ) : (
            <div className="configuration-empty">
              <div className="eyebrow">CONFIGURATION REGISTRY</div>
              <h2>Select a configuration</h2>
              <p>Choose an item on the left, or create a new versioned configuration.</p>
              <button className="quiet-button" onClick={beginCreate}>Create configuration</button>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
