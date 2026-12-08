import { useCallback, useEffect, useMemo, useState } from "react";

const API = (import.meta.env.VITE_EVO_API_BASE || "http://127.0.0.1:8765/api/v1").replace(/\/$/, "");

type Setting = {
  key: string;
  label: string;
  description: string;
  category: string;
  type: "integer" | "number" | "text";
  value: number | string;
  default: number | string;
  revision: number;
  updated_at: string | null;
  minimum: number | null;
  maximum: number | null;
  step: number | null;
  unit: string;
  requires_restart: boolean;
};

type SettingChange = {
  change_id: number;
  key: string;
  previous_value: unknown;
  new_value: unknown;
  revision: number;
  source: string;
  conversation_id: string | null;
  change_summary: string;
  created_at: string;
};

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
      // Preserve the HTTP status when the response is not JSON.
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function validateSettings(value: unknown): Setting[] {
  if (!isRecord(value) || !Array.isArray(value.items) ||
      value.items.some(item => !isRecord(item) ||
        typeof item.key !== "string" || !item.key.trim() ||
        typeof item.label !== "string" || typeof item.description !== "string" ||
        typeof item.category !== "string" ||
        !["integer", "number", "text"].includes(String(item.type)) ||
        (item.type === "text" ? typeof item.value !== "string" : typeof item.value !== "number") ||
        !Number.isInteger(item.revision) || (item.revision as number) < 0 ||
        typeof item.requires_restart !== "boolean")) {
    throw new Error("Evo returned an invalid settings registry.");
  }
  return value.items as Setting[];
}

function validateHistory(value: unknown): SettingChange[] {
  if (!isRecord(value) || !Array.isArray(value.items) ||
      value.items.some(item => !isRecord(item) ||
        !Number.isInteger(item.change_id) || typeof item.key !== "string" ||
        typeof item.created_at !== "string" || !Number.isFinite(Date.parse(item.created_at)))) {
    throw new Error("Evo returned invalid settings history.");
  }
  return value.items as SettingChange[];
}

function displayValue(value: unknown): string {
  if (typeof value === "string") return value.length > 100 ? value.slice(0, 97) + "…" : value;
  return String(value);
}

// F4: which settings are everyday "Basic" versus "Advanced" context/memory
// internals. A presentation split over the real registry — every setting stays
// reachable in its view; nothing is hidden behind a mode that removes it and
// nothing is fabricated. The split is a UX curation, not a capability claim.
const BASIC_KEYS = new Set(["assistant.temperature", "assistant.max_tokens", "system.prompt"]);

export function SettingsWorkspace() {
  const [items, setItems] = useState<Setting[]>([]);
  const [history, setHistory] = useState<SettingChange[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<string | null>(null);
  const [restoring, setRestoring] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // F4: search + basic/advanced views over the real settings registry.
  const [search, setSearch] = useState("");
  const [view, setView] = useState<"basic" | "advanced">("basic");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [settingsResult, historyResult] = await Promise.all([
        api<unknown>("/settings"),
        api<unknown>("/settings/history?limit=30"),
      ]);
      const nextItems = validateSettings(settingsResult);
      const nextHistory = validateHistory(historyResult);
      setItems(nextItems);
      setHistory(nextHistory);
      setDrafts(Object.fromEntries(nextItems.map(item => [item.key, String(item.value)])));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const visibleItems = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter(item => {
      const inView = view === "basic" ? BASIC_KEYS.has(item.key) : !BASIC_KEYS.has(item.key);
      if (!inView) return false;
      if (!q) return true;
      return item.label.toLowerCase().includes(q) || item.description.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q) || item.key.toLowerCase().includes(q);
    });
  }, [items, view, search]);
  const groups = useMemo(() => {
    const result = new Map<string, Setting[]>();
    for (const item of visibleItems) {
      const current = result.get(item.category) || [];
      current.push(item);
      result.set(item.category, current);
    }
    return [...result.entries()];
  }, [visibleItems]);

  async function save(item: Setting) {
    if (saving) return;
    let value: string | number = drafts[item.key] ?? String(item.value);
    if (item.type !== "text") {
      value = Number(value);
      if (!Number.isFinite(value) || (item.type === "integer" && !Number.isInteger(value))) {
        setError(item.label + " must be a valid " + (item.type === "integer" ? "whole number" : "number") + ".");
        return;
      }
    }
    setSaving(item.key);
    setError("");
    setNotice("");
    try {
      const result = await api<unknown>("/settings/" + encodeURIComponent(item.key), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          value,
          expected_revision: item.revision,
          change_summary: "Changed in Settings",
        }),
      });
      if (!isRecord(result) || !isRecord(result.setting) || result.setting.key !== item.key) {
        throw new Error("Evo returned an unexpected settings update.");
      }
      setNotice(item.label + " saved. The change applies to subsequent messages.");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(null);
    }
  }

  async function restore(change: SettingChange) {
    const current = items.find(item => item.key === change.key);
    if (!current || restoring !== null) return;
    setRestoring(change.change_id);
    setError("");
    setNotice("");
    try {
      await api<unknown>("/settings/history/" + change.change_id + "/restore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: current.revision }),
      });
      setNotice("Restored " + current.label + ". The previous value is now a new revision; history was preserved.");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRestoring(null);
    }
  }

  return (
    <div className="workspace-page settings-page">
      <div className="workspace-heading">
        <div>
          <div className="eyebrow">YOUR EVO EXPERIENCE</div>
          <h1>Settings</h1>
          <p>Adjust Evo's behavior here or ask Evo to make the same changes in conversation.</p>
        </div>
        <button className="quiet-button" type="button" onClick={() => void refresh()} disabled={loading || saving !== null}>Refresh</button>
      </div>

      {error && <div className="workspace-error" role="alert">{error}</div>}
      {notice && <div className="configuration-notice" role="status">{notice}</div>}

      <section className="settings-chat-hint">
        <div>
          <span className="settings-hint-label">TRY IT IN CHAT</span>
          <strong>“Make your responses shorter.”</strong>
          <p>Or be precise: “Set response temperature to 0.3” or “Use a 64,000-token context budget.”</p>
        </div>
        <span className="settings-hint-mark">✳</span>
      </section>

      <div className="settings-toolbar">
        <div className="settings-search-wrap">
          <input type="search" aria-label="Search settings" placeholder="Search settings…"
            value={search} onChange={event => setSearch(event.target.value)} disabled={loading} />
        </div>
        <div className="settings-view-toggle" role="group" aria-label="Settings view">
          <button type="button" className={"quiet-button" + (view === "basic" ? " settings-view-active" : "")}
            aria-pressed={view === "basic"} onClick={() => setView("basic")}>Basic</button>
          <button type="button" className={"quiet-button" + (view === "advanced" ? " settings-view-active" : "")}
            aria-pressed={view === "advanced"} onClick={() => setView("advanced")}>Advanced</button>
        </div>
      </div>
      <p className="settings-view-note">{view === "basic"
        ? "Everyday controls: response style, length, and assistant instructions."
        : "Context and memory internals: retrieval, history, and context budget. These do not resize the inference server."}</p>

      {loading ? <div className="empty-state" role="status">Loading settings…</div> : groups.length === 0 ? (
        <div className="empty-state" role="status">No settings match {search.trim() ? `"{search.trim()}"` : "this view"}.</div>
      ) : (
        <div className="settings-groups">
          {groups.map(([category, settings]) => (
            <section className="settings-group" key={category}>
              <div className="settings-group-heading">
                <div><h2>{category}</h2><p>Changes are validated and saved in Evo's local database.</p></div>
              </div>
              {settings.map(item => {
                const dirty = String(item.value) !== (drafts[item.key] ?? String(item.value));
                return (
                  <div className="settings-row" key={item.key}>
                    <div className="settings-copy">
                      <div className="settings-copy-head">
                        <label htmlFor={"setting-" + item.key}>{item.label}</label>
                        <span className={"settings-origin" + (item.revision > 0 ? " settings-origin-changed" : "")}>{item.revision > 0 ? "Changed" : "Default"}</span>
                      </div>
                      <p>{item.description}</p>
                      <small>{item.revision > 0 ? "Changed" : "Default"} · Default: {displayValue(item.default)}{item.unit ? " " + item.unit : ""} · Revision {item.revision} · {item.requires_restart ? "restart required" : "no restart"}</small>
                    </div>
                    <div className="settings-control">
                      {item.type === "text" ? (
                        <textarea
                          id={"setting-" + item.key}
                          value={drafts[item.key] ?? String(item.value)}
                          maxLength={Number(item.maximum) || 12000}
                          rows={5}
                          onChange={event => setDrafts(current => ({ ...current, [item.key]: event.target.value }))}
                          disabled={saving !== null}
                        />
                      ) : (
                        <input
                          id={"setting-" + item.key}
                          type="number"
                          min={item.minimum ?? undefined}
                          max={item.maximum ?? undefined}
                          step={item.step ?? (item.type === "integer" ? 1 : 0.05)}
                          value={drafts[item.key] ?? String(item.value)}
                          onChange={event => setDrafts(current => ({ ...current, [item.key]: event.target.value }))}
                          disabled={saving !== null}
                        />
                      )}
                      {dirty && <span className="settings-dirty">Unsaved</span>}
                      <button type="button" className="quiet-button" onClick={() => void save(item)}
                        disabled={saving !== null || !dirty}>
                        {saving === item.key ? "Saving…" : "Save"}
                      </button>
                    </div>
                  </div>
                );
              })}
            </section>
          ))}
        </div>
      )}

      <details className="settings-group settings-history">
        <summary className="settings-history-toggle">
          <span className="settings-history-toggle-copy">
            <strong>Change history</strong>
            <small>Review or restore earlier settings</small>
          </span>
          <span className="settings-history-count">{history.length} {history.length === 1 ? "change" : "changes"}</span>
        </summary>
        <div className="settings-history-content">
          <div className="settings-group-heading">
            <div><h2>Change history</h2><p>Changes from the Settings screen and chat are recorded here. Restoring creates a new revision.</p></div>
          </div>
          {history.length === 0 ? <div className="empty-state">No settings changes yet.</div> : history.map(change => {
            const setting = items.find(item => item.key === change.key);
            return (
              <div className="settings-history-row" key={change.change_id}>
                <div>
                  <strong>{setting?.label || change.key}</strong>
                  <p>{displayValue(change.previous_value)} <span>→</span> {displayValue(change.new_value)}</p>
                  <small>{new Date(change.created_at).toLocaleString()} · {change.source.replaceAll("_", " ")}{change.change_summary ? " · " + change.change_summary : ""}</small>
                </div>
                <button type="button" className="quiet-button" disabled={!setting || restoring !== null || saving !== null}
                  onClick={() => void restore(change)}>
                  {restoring === change.change_id ? "Restoring…" : "Restore"}
                </button>
              </div>
            );
          })}
        </div>
      </details>

      <p className="settings-footnote">These settings affect Evo's assistant behavior on subsequent turns. They do not restart or reconfigure your inference server. Provider credentials and versioned model/agent configurations remain in AI Configurations.</p>
    </div>
  );
}
