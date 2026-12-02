export type AppPreferences = {
  sendOnEnter: boolean;
  compactMode: boolean;
  confirmDestructiveActions: boolean;
  showBuildDiagnostics: boolean;
};

export const APP_PREFERENCES_APP_PREFERENCES_STORAGE_KEY = "evo.desktop.preferences.v1";

export const DEFAULT_APP_PREFERENCES: AppPreferences = {
  sendOnEnter: true,
  compactMode: false,
  confirmDestructiveActions: true,
  showBuildDiagnostics: true,
};

export function loadAppPreferences(): AppPreferences {
  try {
    const raw = window.localStorage.getItem(APP_PREFERENCES_STORAGE_KEY);
    if (!raw) return DEFAULT_APP_PREFERENCES;
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return DEFAULT_APP_PREFERENCES;
    const value = parsed as Record<string, unknown>;
    return {
      sendOnEnter: typeof value.sendOnEnter === "boolean" ? value.sendOnEnter : DEFAULT_APP_PREFERENCES.sendOnEnter,
      compactMode: typeof value.compactMode === "boolean" ? value.compactMode : DEFAULT_APP_PREFERENCES.compactMode,
      confirmDestructiveActions: typeof value.confirmDestructiveActions === "boolean" ? value.confirmDestructiveActions : DEFAULT_APP_PREFERENCES.confirmDestructiveActions,
      showBuildDiagnostics: typeof value.showBuildDiagnostics === "boolean" ? value.showBuildDiagnostics : DEFAULT_APP_PREFERENCES.showBuildDiagnostics,
    };
  } catch {
    return DEFAULT_APP_PREFERENCES;
  }
}

export function saveAppPreferences(preferences: AppPreferences): void {
  try {
    window.localStorage.setItem(APP_PREFERENCES_STORAGE_KEY, JSON.stringify(preferences));
  } catch {
    // Settings remain usable for this session if browser storage is unavailable.
  }
}

function SettingRow({ title, description, checked, onChange }: {
  title: string;
  description: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return <label className="settings-row">
    <span className="settings-copy"><strong>{title}</strong><small>{description}</small></span>
    <input type="checkbox" checked={checked} onChange={event => onChange(event.target.checked)} />
  </label>;
}

export function SettingsWorkspace({ preferences, onChange, onReset }: {
  preferences: AppPreferences;
  onChange: (next: AppPreferences) => void;
  onReset: () => void;
}) {
  const update = (key: keyof AppPreferences, value: boolean) => onChange({ ...preferences, [key]: value });
  return <section className="settings-workspace">
    <header className="settings-heading">
      <div><div className="workspace-eyebrow">PREFERENCES</div><h1>Settings</h1><p>Control how the Evo desktop behaves on this device.</p><p className="settings-shortcut-hint">Keyboard shortcut: <kbd>Ctrl</kbd> / <kbd>⌘</kbd> + <kbd>,</kbd></p></div>
      <button className="settings-reset" onClick={onReset}>Restore defaults</button>
    </header>
    <section className="settings-section">
      <h2>Chat</h2>
      <SettingRow title="Enter sends messages" description="When disabled, Enter adds a new line and Ctrl/⌘ + Enter sends." checked={preferences.sendOnEnter} onChange={value => update("sendOnEnter", value)}/>
    </section>
    <section className="settings-section">
      <h2>Interface</h2>
      <SettingRow title="Compact layout" description="Reduce spacing across the desktop interface to show more content." checked={preferences.compactMode} onChange={value => update("compactMode", value)}/>
      <SettingRow title="Show build diagnostics" description="Display frontend build time and backend revision in the top bar." checked={preferences.showBuildDiagnostics} onChange={value => update("showBuildDiagnostics", value)}/>
    </section>
    <section className="settings-section">
      <h2>Safety</h2>
      <SettingRow title="Confirm destructive actions" description="Ask before deleting conversations and their messages." checked={preferences.confirmDestructiveActions} onChange={value => update("confirmDestructiveActions", value)}/>
    </section>
    <aside className="settings-storage-note"><strong>Storage and control</strong><p>These preferences are saved in this browser on this device. They are not uploaded to Evo's backend, included in model prompts, or synchronized to other devices. Browser storage restrictions may prevent persistence; changes still apply for the current session.</p><p>Conversational settings changes and backend-wide configuration controls are a separate capability and are not implied by this first settings release.</p></aside>
  </section>;
}
