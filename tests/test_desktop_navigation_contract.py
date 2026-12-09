import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
API = (ROOT / "src" / "evo_core" / "api.py").read_text(encoding="utf-8")
CONFIGURATIONS = (ROOT / "desktop" / "src" / "ConfigurationsWorkspace.tsx").read_text(encoding="utf-8")
WORKSPACES = (ROOT / "desktop" / "src" / "WorkspaceRegistryWorkspace.tsx").read_text(encoding="utf-8")
AGENT_WORKSPACES = (ROOT / "desktop" / "src" / "Workspaces.tsx").read_text(encoding="utf-8")
# M2: the backend-install and model-acquisition UI moved into the models
# browser file; the pins follow the code (same coordinated-move pattern as
# the B5/D-033 check updates).
MODELS_BROWSER = (ROOT / "desktop" / "src" / "ModelsBrowser.tsx").read_text(encoding="utf-8")
BACKEND_INSTALL_API = (ROOT / "src" / "evo_core" / "backend_install_api.py").read_text(encoding="utf-8")
MANAGED_RUNTIME_API = (ROOT / "src" / "evo_core" / "managed_runtime_api.py").read_text(encoding="utf-8")
STORE = (ROOT / "src" / "evo_core" / "store.py").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
SETTINGS = (ROOT / "desktop" / "src" / "SettingsWorkspace.tsx").read_text(encoding="utf-8")


class DesktopNavigationContractTests(unittest.TestCase):
    def test_active_model_status_is_subtle_and_connectable(self):
        self.assertIn('<details className="model-status" onToggle=', APP)
        self.assertIn('<summary className="model-pill" aria-label="Active model details">', APP)
        self.assertIn('className="model-status-panel" role="group" aria-label="Active model connection details"', APP)
        self.assertIn('{health?.provider || "Unavailable"}', APP)
        self.assertIn('{health?.endpoint || "Unavailable"}', APP)
        self.assertIn("/hardware/model-connections/connect", APP)
        self.assertIn("/hardware/model-connections", APP)
        self.assertIn("Running models", APP)
        self.assertIn("Connecting changes Evo chat for this backend session only", APP)
        self.assertIn('.model-status-panel{position:absolute', CSS)
        self.assertIn('.model-status>summary::-webkit-details-marker', CSS)
        self.assertIn('.model-connections{', CSS)

    def test_settings_history_is_progressively_disclosed_and_remains_restorable(self):
        self.assertIn('<details className="settings-group settings-history">', SETTINGS)
        self.assertIn('<summary className="settings-history-toggle">', SETTINGS)
        self.assertIn('{history.length} {history.length === 1 ? "change" : "changes"}', SETTINGS)
        self.assertNotIn('<details className="settings-group settings-history" open', SETTINGS)
        self.assertIn('history.map(change => {', SETTINGS)
        self.assertIn('onClick={() => void restore(change)}', SETTINGS)
        self.assertIn(":where(button,a,input,select,textarea,summary,[tabindex]):focus-visible", CSS)
        self.assertIn('.settings-history[open] .settings-history-toggle::after', CSS)

    def test_workspace_registry_search_and_filters_are_accessible(self):
        self.assertIn('const [search, setSearch] = useState("")', WORKSPACES)
        self.assertIn('const searchTerms = search.trim().toLocaleLowerCase().split(', WORKSPACES)
        self.assertIn('item.name,', WORKSPACES)
        self.assertIn('item.description,', WORKSPACES)
        self.assertIn('item.project_id,', WORKSPACES)
        self.assertIn('item.configuration_id,', WORKSPACES)
        self.assertIn('item.configuration_revision_id,', WORKSPACES)
        self.assertIn('return searchTerms.every(term => searchable.includes(term))', WORKSPACES)
        self.assertIn('aria-pressed={filter === "active"}', WORKSPACES)
        self.assertIn('aria-pressed={filter === "archived"}', WORKSPACES)
        self.assertIn('aria-label="Search workspaces"', WORKSPACES)
        self.assertIn('aria-controls="workspace-registry-results"', WORKSPACES)
        self.assertIn('aria-label="Clear workspace search"', WORKSPACES)
        self.assertIn('id="workspace-registry-results"', WORKSPACES)
        self.assertIn('No workspaces match this search.', WORKSPACES)

    def test_workspace_detail_and_runtime_inspection_reject_cross_workspace_data(self):
        self.assertIn('result.workspace_id !== id', WORKSPACES)
        self.assertIn('Workspace detail returned invalid or conflicting registry ownership.', WORKSPACES)
        self.assertIn('if (result.workspace_id !== selected.workspace_id)', WORKSPACES)
        self.assertIn('Runtime inspection returned a different workspace.', WORKSPACES)
        self.assertIn('result.configuration_revision_id !== selected.configuration_revision_id', WORKSPACES)
        self.assertIn("!Array.isArray(result.participants)", WORKSPACES)
        self.assertIn("item.configuration_id !== selected.configuration_id", WORKSPACES)
        self.assertIn("item.configuration_revision_id !== selected.configuration_revision_id", WORKSPACES)
        self.assertIn('Runtime inspection returned invalid participant metadata or duplicate identities.', WORKSPACES)
        self.assertIn('workspace_id: string;', WORKSPACES[WORKSPACES.index('type ParticipantAvailability = {'):WORKSPACES.index('class ApiError extends Error')])
        self.assertIn('result.workspace_id !== selected.workspace_id', WORKSPACES[WORKSPACES.index('async function checkParticipantAvailability'):])
        self.assertIn('result.participant_id !== participantId', WORKSPACES[WORKSPACES.index('async function checkParticipantAvailability'):])
        self.assertIn('value.ephemeral === true', WORKSPACES)
        self.assertIn('typeof value.probe_performed === "boolean"', WORKSPACES)
        self.assertIn('value.probe_kind === "metadata_only"', WORKSPACES)
        self.assertIn('value.probe_kind === "local_binding" && value.availability === "available"', WORKSPACES)
        self.assertIn("value.timeout_seconds as number) <= 10", WORKSPACES)
        self.assertIn("value.compliance_reference === undefined || value.compliance_reference === null", WORKSPACES)
        self.assertIn('Participant availability returned mismatched workspace, participant, or evidence.', WORKSPACES)


    def test_created_workspace_is_added_to_visible_active_registry(self):
        create_start = WORKSPACES.index('async function submit(event: FormEvent)')
        create_end = WORKSPACES.index('async function changeStatus()', create_start)
        create = WORKSPACES[create_start:create_end]
        self.assertIn('setWorkspaces(previous => [', create)
        self.assertIn('created,', create)
        self.assertIn('setSearch("");', create)
        self.assertIn('setSelectedId(created.workspace_id);', create)
        self.assertIn('setFilter("active");', create)


    def test_workspace_registry_navigation_is_locked_during_save(self):
        self.assertIn('onClick={beginCreate} disabled={saving}', WORKSPACES)
        self.assertIn('onClick={() => setFilter("active")} disabled={saving}', WORKSPACES)
        self.assertIn('onClick={() => setFilter("archived")} disabled={saving}', WORKSPACES)
        self.assertIn('aria-controls="workspace-registry-results" disabled={saving}', WORKSPACES)
        self.assertIn('disabled={saving}\n              onClick={() => void selectWorkspace(item.workspace_id)}', WORKSPACES)
        self.assertIn('disabled={loading || saving}', WORKSPACES)
        self.assertIn('aria-busy={loading || saving}', WORKSPACES)
        self.assertIn('maxLength={200}\n                  disabled={saving}', WORKSPACES)
        self.assertIn('maxLength={4000}\n                  disabled={saving}', WORKSPACES)
        self.assertIn('required disabled={saving}', WORKSPACES)
        self.assertIn('disabled={!projectId || saving}', WORKSPACES)
        self.assertIn('disabled={!configurationId || revisions.length === 0 || saving}', WORKSPACES)


    def test_workspace_registry_validates_related_response_ownership(self):
        self.assertIn('item.status !== status', WORKSPACES)
        self.assertIn('Workspace list returned invalid items for the requested status.', WORKSPACES)
        self.assertIn("new Set(result.items.map(item => (item as Workspace).workspace_id)).size !== result.items.length", WORKSPACES)
        self.assertIn("new Set(projectResult.items.map(item => (item as Project).project_id)).size !== projectResult.items.length", WORKSPACES)
        self.assertIn("new Set(configurationResult.items.map(item => (item as Configuration).configuration_id)).size !== configurationResult.items.length", WORKSPACES)
        self.assertIn("new Set(result.items.map(item => (item as Checkout).checkout_id)).size !== result.items.length", WORKSPACES)
        self.assertIn("new Set(result.items.map(item => (item as Revision).revision_id)).size !== result.items.length", WORKSPACES)
        self.assertIn("new Set(result.participants.map(item => (item as ParticipantDescriptor).participant_id)).size !== result.participants.length", WORKSPACES)
        self.assertIn('Project options returned an invalid item list.', WORKSPACES)
        self.assertIn('Configuration options returned an invalid item list.', WORKSPACES)
        self.assertIn('Checkout list returned invalid project ownership or identities.', WORKSPACES)
        self.assertIn('Revision list returned invalid configuration ownership.', WORKSPACES)
        self.assertIn('!isWorkspace(created)', WORKSPACES)
        self.assertIn('created.version !== 1', WORKSPACES)
        self.assertIn('created.configuration_revision_id !== revisionId', WORKSPACES)
        self.assertIn('updated.workspace_id !== selected.workspace_id', WORKSPACES)
        self.assertIn('updated.status !== next', WORKSPACES)
        self.assertIn('updated.project_id !== selected.project_id', WORKSPACES)
        self.assertIn('updated.configuration_id !== selected.configuration_id', WORKSPACES)
        self.assertIn('updated.configuration_revision_id !== selected.configuration_revision_id', WORKSPACES)
        self.assertIn('updated.checkout_id !== selected.checkout_id', WORKSPACES)
        self.assertIn('item.configuration_revision_id !== selected.configuration_revision_id', WORKSPACES)

    def test_long_conversation_transcripts_load_older_messages_incrementally(self):
        self.assertIn('limit: int = 500, offset: int = 0', API)
        self.assertIn('offset=min(max(offset, 0), 1000000)', API)
        self.assertIn('visible_only=True', API)
        self.assertIn("role IN ('user','assistant')", STORE)
        self.assertIn('ORDER BY id DESC LIMIT ? OFFSET ?', STORE)
        self.assertIn('params.set("limit", "100")', APP)
        self.assertIn('params.set("before_id", String(oldestMessageId))', APP)
        self.assertIn('const oldestMessageId = messages[0]?.id', APP)
        self.assertIn('!Number.isInteger(message.id)', APP)
        self.assertIn('"id": row["id"]', API)
        self.assertIn('before_id: int | None = None', API)
        self.assertIn('id < ?', STORE)
        self.assertIn('include_id=True', API)
        project_open_start = APP.index("async function openProjectConversation")
        project_open_end = APP.index("const healthInFlight", project_open_start)
        project_open = APP[project_open_start:project_open_end]
        self.assertIn('new URLSearchParams({ limit: "100", project_id: projectId })', project_open)
        self.assertIn("setHasMoreMessages(rows.length === 100)", project_open)
        self.assertIn('Load earlier messages', APP)
        self.assertIn('setMessages(current => [...rows, ...current])', APP)
        self.assertIn('preserveTranscriptPositionRef.current = true', APP)
        self.assertIn('setHasMoreMessages(rows.length === 100)', APP)
        self.assertIn('setLoadingOlderMessages(false)', APP)
        self.assertIn("const loadingOlderRequestRef = useRef<number | null>(null)", APP)
        self.assertIn("if (loadingOlderRequestRef.current === openRequestId) return", APP)
        self.assertIn("loadingOlderRequestRef.current = openRequestId", APP)
        self.assertIn("if (rows.length > 100) throw new Error", APP)
        self.assertIn("if (loadingOlderRequestRef.current === openRequestId) loadingOlderRequestRef.current = null", APP)
        self.assertIn('if (preserveTranscriptPositionRef.current)', APP)
        self.assertIn('transcriptAnchorRef.current = { scrollTop: transcript.scrollTop, scrollHeight: transcript.scrollHeight }', APP)
        self.assertIn('transcript.scrollTop = anchor.scrollTop + (transcript.scrollHeight - anchor.scrollHeight)', APP)
        self.assertIn('useLayoutEffect(() =>', APP)
        self.assertIn('const following = element.scrollHeight - element.scrollTop - element.clientHeight < 96', APP)
        self.assertIn('if (shouldAutoScrollRef.current)', APP)
        self.assertIn('↓ Jump to latest', APP)
        # The jump button mirrors the follow state rather than the raw
        # distance: follow is only cancelled by upward movement away from
        # the bottom, so the button appears exactly when follow is off.
        self.assertIn('setShowJumpToLatest(!shouldAutoScrollRef.current)', APP)
        self.assertIn('.jump-to-latest{', CSS)
        self.assertIn('overflow-anchor:none', CSS)
        self.assertIn('function messageKey(message: Message, index: number): string', APP)
        self.assertIn('key={messageKey(message, index)}', APP)
        self.assertIn('client_id: crypto.randomUUID()', APP)
        self.assertIn('const [copied, setCopied] = useState<string | null>(null)', APP)
        self.assertIn('copyMessage(messageKey(message, index), message.content)', APP)
        self.assertIn('new Set(ids).size !== ids.length', APP)
        self.assertIn('id <= ids[index - 1]', APP)

    def test_transcript_follow_scroll_survives_fast_output_and_composer_keeps_focus(self):
        # Chat UX: the transcript must keep following streamed output, and
        # the cursor must stay in the composer between turns.
        # Fast token bursts grow the transcript faster than a smooth
        # animation can chase, and the animation's own scroll events would
        # trip a distance-only detector; the follow scroll therefore pins
        # to the bottom instantly, and only upward movement away from the
        # bottom may cancel follow (the follow scroll itself only moves
        # toward the bottom, so a burst cannot disable it mid-stream).
        self.assertIn('const transcriptScrollTopRef = useRef(0)', APP)
        self.assertIn('const movedUp = element.scrollTop < transcriptScrollTopRef.current', APP)
        self.assertIn('transcriptScrollTopRef.current = element.scrollTop', APP)
        self.assertIn('endRef.current?.scrollIntoView({ block: "end" });', APP)
        # The jump button keeps its smooth motion.
        self.assertIn('endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });', APP)
        # The composer is disabled while a turn is in flight, which drops
        # focus; between turns the cursor returns unless the user focused
        # something else in the meantime.
        self.assertIn('const prevBusyRef = useRef(false)', APP)
        self.assertIn('if (prevBusyRef.current && !busy && document.activeElement === document.body)', APP)
        self.assertIn('prevBusyRef.current = busy;', APP)

    def test_conversation_history_supports_incremental_pagination(self):
        self.assertIn('offset: int = 0', API)
        self.assertIn('offset=min(max(offset, 0), 1000000)', API)
        self.assertIn('max(0, int(offset))', STORE)
        self.assertIn('before_updated_at: cursor.updated_at', APP)
        self.assertIn('before_id: cursor.id', APP)
        self.assertIn('conversationCursorRef.current = lastItem ? { updated_at: lastItem.updated_at!, id: lastItem.id } : null', APP)
        self.assertIn('const cursor = conversationCursorRef.current', APP)
        self.assertIn('before_updated_at=before_updated_at, before_id=before_id', API)
        self.assertIn('c.updated_at < ? OR (c.updated_at = ? AND c.id < ?)', STORE)
        self.assertIn('if (loadingConversations || loadingMoreConversations || !hasMoreConversations) return', APP)
        self.assertIn('loadMoreConversations', APP)
        self.assertIn('Load older conversations', APP)
        self.assertIn('setHasMoreConversations(items.length === 100)', APP)
        load_more_start = APP.index("const loadMoreConversations = useCallback")
        load_more_end = APP.index("const openConversation = useCallback", load_more_start)
        load_more = APP[load_more_start:load_more_end]
        self.assertIn("catch (e)", load_more)
        self.assertIn("activeScopeKeyRef.current === requestedScope", load_more)
        self.assertIn('conversationListRequestRef.current += 1; setLoadingMoreConversations(false); setSearch(e.target.value)', APP)
        self.assertIn('conversationListRequestRef.current += 1; setLoadingMoreConversations(false); setShowArchived(value => !value)', APP)
        self.assertIn('if (requestId === conversationListRequestRef.current) setLoadingMoreConversations(false)', APP)
        self.assertNotIn('refreshConversations("")', APP)

    def test_older_message_cursor_callback_tracks_conversation_identity(self):
        start = APP.index("const oldestMessageId = messages[0]?.id;")
        end = APP.index("useEffect(() => {", start)
        loader = APP[start:end]
        self.assertIn("const loadOlderMessages = useCallback(async () =>", loader)
        self.assertIn("if (!Number.isInteger(oldestMessageId)", loader)
        self.assertIn("[hasMoreMessages, oldestMessageId, scopeParamsFor]", loader)
        self.assertNotIn("[hasMoreMessages, messages.length, scopeParamsFor]", loader)

    def test_stale_conversation_and_transcript_page_errors_are_ignored(self):
        self.assertIn("if (requestId === conversationListRequestRef.current && activeScopeKeyRef.current === requestedScope)", APP)
        self.assertIn("if (activeRef.current === conversationId && openRequestId === conversationOpenRequestRef.current)", APP)
        load_more_start = APP.index("const loadMoreConversations = useCallback")
        load_more_end = APP.index("const openConversation = useCallback", load_more_start)
        load_more = APP[load_more_start:load_more_end]
        self.assertIn("catch (e)", load_more)
        self.assertIn("activeScopeKeyRef.current === requestedScope", load_more)
        older_start = APP.index("const loadOlderMessages = useCallback")
        older_end = APP.index("useEffect(() => {", older_start)
        older = APP[older_start:older_end]
        self.assertIn("catch (e)", older)
        self.assertIn("activeRef.current === conversationId", older)

    def test_archiving_active_conversation_clears_active_refs_without_losing_draft(self):
        archive_start = APP.index("async function setConversationArchived")
        archive_end = APP.index("async function copyMessage", archive_start)
        archive = APP[archive_start:archive_end]
        self.assertIn("activeRef.current = null;", archive)
        self.assertIn("conversationOpenRequestRef.current += 1;", archive)
        self.assertIn('setDraft(draftsByKeyRef.current[`scope:${scopeKey}`] || "")', archive)
        self.assertIn("setConversationScope(null);", archive)
        self.assertIn("setMessages([]);", archive)

    def test_new_conversation_creation_is_single_flight_and_cannot_steal_navigation(self):
        start = APP.index("const createConversation = useCallback")
        end = APP.index("async function startProjectConversation", start)
        create = APP[start:end]
        self.assertIn("conversationCreateInFlightRef.current || projectConversationStartRef.current || busy", create)
        self.assertIn("busy || projectConversationStartRef.current || conversationCreateInFlightRef.current", APP[APP.index("async function startProjectConversation"):APP.index("async function openProjectConversation")])
        project_start = APP.index("async function startProjectConversation")
        project_end = APP.index("async function openProjectConversation", project_start)
        project_create = APP[project_start:project_end]
        self.assertIn("setCreatingConversation(true)", project_create)
        self.assertIn("setCreatingConversation(false)", project_create)
        self.assertIn("conversationCreateInFlightRef.current = true", create)
        self.assertIn("const requestId = ++conversationOpenRequestRef.current", create)
        self.assertIn("setLoadingMessages(false);", create)
        self.assertIn("setLoadingOlderMessages(false);", create)
        self.assertIn("requestId === conversationOpenRequestRef.current && activeScopeKeyRef.current === requestedScope", create)
        self.assertIn("if (activeScopeKeyRef.current === requestedScope && !showArchived)", create)
        self.assertIn("conversationCreateInFlightRef.current = false", create)
        self.assertIn("disabled={busy || creatingConversation}", APP)
        self.assertIn("if (!text || busy || creatingConversation || exportingConversation) return", APP)
        self.assertIn("disabled={status !== \"connected\" || busy || creatingConversation || exportingConversation}", APP)

    def test_conversation_creation_and_transcript_responses_are_validated(self):
        self.assertIn("function validateCreatedConversation(conversation: Conversation, scope: ConversationScope)", APP)
        self.assertIn('typeof conversation?.id !== "string" || !conversation.id.trim()', APP)
        self.assertIn('(conversation.project_id ?? null) !== scope.projectId', APP)
        self.assertIn('(conversation.workspace_id ?? null) !== scope.workspaceId', APP)
        self.assertIn("function assertMessageList(value: unknown): asserts value is Message[]", APP)
        self.assertIn('message.role !== "user" && message.role !== "assistant"', APP)
        self.assertIn('typeof message.content !== "string"', APP)
        self.assertIn('typeof message.created_at !== "string" || !isTimestamp(message.created_at)', APP)
        self.assertGreaterEqual(APP.count("assertMessageList(rows);"), 3)
        self.assertIn('}), targetScope);', APP)
        self.assertIn('body: JSON.stringify(scopeBodyFor(targetScope))', APP)
        self.assertIn('}), { projectId, workspaceId: null });', APP)
        self.assertIn("function assertConversationList(value: unknown, scope: ConversationScope, allowAnyScope = false)", APP)
        self.assertIn("(!allowAnyScope && (conversation.project_id ?? null) !== scope.projectId)", APP)
        self.assertIn("(!allowAnyScope && (conversation.workspace_id ?? null) !== null && (conversation.workspace_id ?? null) !== scope.workspaceId)", APP)
        self.assertIn('typeof conversation.title !== "string"', APP)
        self.assertIn("!isTimestamp(conversation.created_at)", APP)
        self.assertIn("!isTimestamp(conversation.updated_at)", APP)
        self.assertIn("!Number.isInteger(conversation.message_count)", APP)
        self.assertIn("conversation.archived_at !== undefined && conversation.archived_at !== null && !isTimestamp(conversation.archived_at)", APP)
        self.assertIn('(conversation.project_id ?? null) !== scope.projectId', APP)
        self.assertIn('new Set(value.map(conversation => conversation.id)).size !== value.length', APP)
        self.assertGreaterEqual(APP.count("assertConversationList(items,"), 4)
        refresh_start = APP.index("const refreshConversations = useCallback")
        refresh_end = APP.index("const loadMoreConversations = useCallback", refresh_start)
        self.assertIn("assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId }, true);", APP[refresh_start:refresh_end])
        more_end = APP.index("const openConversation = useCallback", refresh_end)
        self.assertIn("assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId }, true);", APP[refresh_end:more_end])
        project_start = APP.index("async function startProjectConversation")
        project_end = APP.index("async function openProjectConversation", project_start)
        self.assertIn("assertConversationList(items, { projectId, workspaceId: null });", APP[project_start:project_end])
        open_start = APP.index("async function openProjectConversation")
        open_end = APP.index("const healthInFlight", open_start)
        self.assertIn("assertConversationList(items, { projectId, workspaceId });", APP[open_start:open_end])

    def test_conversation_history_and_pagination_status_are_accessible(self):
        self.assertIn('className="history" role="region" aria-label={search.trim() ? "Search results across all conversations" : scopeProjectId ? "Project conversation history" : showArchived ? "Archived conversations" : "Conversation history"}', APP)
        self.assertIn('aria-busy={loadingConversations || loadingMoreConversations}', APP)
        self.assertIn('className="history-load-more" onClick={() => void loadMoreConversations()} disabled={loadingMoreConversations} aria-live="polite"', APP)
        self.assertIn('className="history-load-more transcript-load-older" onClick={() => void loadOlderMessages()} disabled={loadingOlderMessages} aria-controls="conversation-transcript" aria-busy={loadingOlderMessages} aria-live="polite"', APP)
        self.assertIn('id="conversation-transcript" role="region" aria-label="Conversation transcript" tabIndex={0}', APP)
        self.assertIn('className="jump-to-latest" aria-controls="conversation-transcript"', APP)

    def test_conversation_pagination_is_invalidated_on_destination_changes(self):
        self.assertGreaterEqual(APP.count("conversationListRequestRef.current += 1;"), 7)
        switch_start = APP.index("const switchScope = useCallback")
        switch_end = APP.index("const refreshConversations", switch_start)
        switch_scope = APP[switch_start:switch_end]
        self.assertIn("conversationListRequestRef.current += 1;", switch_scope)
        self.assertIn("setLoadingMoreConversations(false);", switch_scope)
        self.assertIn("activeScopeKeyRef.current = requestedScope;", APP)
        self.assertIn("if (requestId === conversationListRequestRef.current) setLoadingMoreConversations(false)", APP)

    def test_mobile_toggle_exposes_navigation_relationship_and_state(self):
        self.assertIn('id="primary-navigation"', APP)
        self.assertIn('role="navigation" aria-label="Primary navigation"', APP)
        self.assertIn('aria-controls="primary-navigation"', APP)
        self.assertIn('aria-expanded={mobileNavOpen}', APP)
        self.assertIn('aria-label={mobileNavOpen ? "Close navigation" : "Open navigation"}', APP)

    def test_mobile_drawer_keeps_conversation_history_and_navigation_available(self):
        self.assertIn('.sidebar.mobile-open .history{display:flex', CSS)
        # B8: the dead .project-context scope control is gone from the drawer.
        self.assertIn('.sidebar.mobile-open .nav-item:not(.selected){display:flex', CSS)
        self.assertIn('.mobile-nav-toggle[aria-expanded="true"]{position:relative;z-index:32}', CSS)

    def test_mobile_drawer_has_backdrop_escape_and_focus_return(self):
        self.assertIn('className="mobile-nav-backdrop"', APP)
        self.assertIn('event.key === "Escape" && mobileNavOpen', APP)
        self.assertIn('firstFocusable?.focus()', APP)
        self.assertIn('mobileNavToggleRef.current?.focus()', APP)

    def test_mobile_drawer_traps_keyboard_focus(self):
        self.assertIn('mobileNavOpen && event.key === "Tab"', APP)
        self.assertIn('...(mobileNavToggleRef.current ? [mobileNavToggleRef.current] : []),', APP)
        self.assertIn('event.shiftKey && document.activeElement === first', APP)
        self.assertIn('!event.shiftKey && document.activeElement === last', APP)
        self.assertIn('last.focus()', APP)
        self.assertIn('first.focus()', APP)

    def test_deleting_active_conversation_invalidates_pending_transcript_work(self):
        start = APP.index("async function submitConversationDialog()")
        end = APP.index("async function setConversationArchived", start)
        submit = APP[start:end]
        delete_start = submit.index('await request(path, { method: "DELETE" })')
        cleanup = submit[delete_start:]
        self.assertIn('dialog.kind === "delete" && (busy || exportingConversation)', submit)
        self.assertIn("conversationOpenRequestRef.current += 1", cleanup)
        self.assertIn("setLoadingMessages(false)", cleanup)
        self.assertIn("setHasMoreMessages(false)", cleanup)
        self.assertIn("setLoadingOlderMessages(false)", cleanup)
        self.assertIn("setCopied(null)", cleanup)
        self.assertIn('delete draftsByKeyRef.current[`conversation:${dialog.conversation.id}`]', cleanup)
        self.assertIn('setConversationScope(null)', cleanup)
        self.assertIn('conversationDialog.kind === "delete" && (busy || exportingConversation)', APP)
        self.assertIn('active === conversation.id && (busy || exportingConversation)', APP)

    def test_conversation_dialog_traps_focus_and_restores_its_opener(self):
        self.assertIn('role="dialog" aria-modal="true"', APP)
        self.assertIn('conversationDialogRef.current', APP)
        self.assertIn('event.key === "Escape"', APP)
        self.assertIn('event.key !== "Tab"', APP)
        self.assertIn('!dialog?.contains(document.activeElement)', APP)
        self.assertIn('if (opener?.isConnected) opener.focus()', APP)
        self.assertIn('else newConversationButtonRef.current?.focus()', APP)
        self.assertIn('conversationDialogOpenerRef.current = document.activeElement', APP)

    def test_conversation_dialog_uses_safe_focus_fallback_when_opener_is_removed(self):
        self.assertIn("const opener = conversationDialogOpenerRef.current", APP)
        self.assertIn("if (opener?.isConnected) opener.focus()", APP)
        self.assertIn("else newConversationButtonRef.current?.focus()", APP)
        self.assertIn("ref={newConversationButtonRef}", APP)

    def test_conversation_dialog_exposes_contextual_description(self):
        self.assertIn('aria-describedby={conversationDialog.kind === "delete" ? "conversation-dialog-description" : "conversation-dialog-help"}', APP)
        self.assertIn('id="conversation-dialog-description"', APP)
        self.assertIn('id="conversation-dialog-help"', APP)

    def test_mobile_drawer_respects_reduced_motion(self):
        self.assertIn('@media(prefers-reduced-motion:reduce)', CSS)
        self.assertIn('.sidebar{transition:none}', CSS)

    def test_secondary_navigation_closes_the_mobile_drawer(self):
        nav_lines = [line for line in APP.splitlines() if 'className={"nav-item "' in line]
        for destination in ("memory", "hardware", "experiments", "configurations", "workspaces"):
            line = next((item for item in nav_lines if f'view === "{destination}"' in item), "")
            self.assertTrue(line, destination)
            self.assertIn("setMobileNavOpen(false)", line)
            self.assertIn(f'setView("{destination}")', line)

    def test_memory_workspace_follows_open_conversation_scope(self):
        self.assertIn('<MemoryWorkspace projectId={active ? activeConversationScope?.projectId ?? null : scopeProjectId}', APP)
        self.assertIn('workspaceId={active ? activeConversationScope?.workspaceId ?? null : scopeWorkspaceId}/>', APP)

    def test_conversation_actions_remain_discoverable_without_hover(self):
        self.assertIn('role="menuitem" disabled={conversationActionBusy} onClick={() => { setConversationActionMenu(null); openConversationDialog("rename", conversation); }}>Rename…</button>', APP)
        self.assertIn('role="menu" aria-label={`Actions for ${conversation.title}`}', APP)
        self.assertIn('aria-label={`Actions for ${conversation.title}`}', APP)
        self.assertIn('role="menuitem" className="conversation-delete-action" disabled={conversationActionBusy || (active === conversation.id && (busy || exportingConversation))} onClick={() => { setConversationActionMenu(null); openConversationDialog("delete", conversation); }}>Delete…</button>', APP)
        self.assertIn("@media(hover:none){.history-actions{opacity:1}", CSS)
        self.assertIn(".history-actions button:focus-visible{outline:2px solid", CSS)

    def test_conversation_history_announces_empty_state_and_marks_current_conversation(self):
        self.assertIn('aria-current="page" onClick={() => openConversation(activeConversation)}', APP)
        self.assertIn('aria-current={active === conversation.id ? "page" : undefined}', APP)
        self.assertIn('className="history-empty" role="status">{showArchived ? "No archived conversations"', APP)

    def test_conversation_history_rows_prioritize_recency_over_message_counts(self):
        self.assertIn('formatConversationTime(conversation.updated_at)', APP)
        self.assertNotIn('conversation.message_count === undefined ? formatConversationTime', APP)
        self.assertNotIn('conversation.message_count === 1 ? "message" : "messages"', APP)

    def test_composer_drafts_follow_their_conversation_when_navigating(self):
        self.assertIn("const [initialDraftCache] = useState(() => loadPersistedDrafts());", APP)
        self.assertIn("useRef<Record<string, string>>(initialDraftCache)", APP)
        self.assertIn('setDraft(draftsByKeyRef.current[`conversation:${conversation.id}`] || "")', APP)
        self.assertIn('const key = active ? `conversation:${active}` : `scope:${scopeKey}`', APP)
        self.assertIn('draftsByKeyRef.current[key] = value', APP)
        self.assertIn('if (!activeRef.current) setDraft(draftsByKeyRef.current[`scope:${nextKey}`] || "")', APP)
        self.assertIn('draftsByKeyRef.current[draftStorageKey] = ""', APP)
        self.assertIn('persistDrafts(draftsByKeyRef.current)', APP)

    def test_active_conversation_can_be_archived_and_restored_from_chat_header(self):
        self.assertIn('setConversationArchived(activeConversation, !activeConversation.archived_at)', APP)
        self.assertIn('aria-label={activeConversation.archived_at ? "Restore active conversation" : "Archive active conversation"}', APP)
        self.assertIn('{activeConversation.archived_at ? "Restore chat" : "Archive chat"}', APP)
        self.assertIn('if (!archived && showArchived) setShowArchived(false)', APP)
        self.assertIn('setActiveConversation(current => current?.id === conversation.id ? { ...current, archived_at: null } : current)', APP)
        self.assertIn('disabled={conversationActionBusy || busy || exportingConversation}', APP)

    def test_conversation_search_is_debounced_and_invalidates_stale_requests(self):
        health_start = APP.index("const interval = window.setInterval", APP.index("const refreshHealth"))
        health_end = APP.index("useEffect(() => {", health_start)
        health_effect = APP[health_start:health_end]
        self.assertIn('}, [refreshHealth]);', health_effect)
        self.assertNotIn('refreshConversations', health_effect)
        self.assertIn('void refreshConversations().catch(error => {', APP)
        self.assertIn('window.clearTimeout(debounce)', APP)
        self.assertIn('debounce = undefined;', APP)
        self.assertIn('window.addEventListener("focus", onFocus)', APP)
        self.assertIn('window.removeEventListener("focus", onFocus)', APP)
        self.assertIn('conversationListRequestRef.current += 1;', APP)
        self.assertIn("setLoadingMoreConversations(false);", APP[APP.index("not only after the replacement request's debounce expires."):APP.index("}, [refreshConversations, search, scopeProjectId, scopeWorkspaceId])")])
        self.assertIn('if (alive && activeScopeKeyRef.current === requestedScope)', APP)
        self.assertIn('const [loadingConversations, setLoadingConversations] = useState(false)', APP)
        self.assertIn('setLoadingConversations(true)', APP)
        self.assertIn('if (requestId === conversationListRequestRef.current) setLoadingConversations(false)', APP)
        self.assertIn('A superseded search/scope request must not surface an error over newer results.', APP)
        self.assertIn('if (requestId !== conversationListRequestRef.current || activeScopeKeyRef.current !== requestedScope) return;', APP)
        self.assertIn('aria-busy={loadingConversations || loadingMoreConversations}', APP)
        self.assertIn('aria-label="Clear conversation search"', APP)
        self.assertIn('role="status">Updating conversations…</div>', APP)
        self.assertIn('.search-clear-button:focus-visible{', CSS)

    def test_archived_project_name_remains_in_chat_breadcrumb(self):
        self.assertIn(
            'projectNames[headerProjectId] || projects.find(project => project.project_id === headerProjectId)?.name || "Project"',
            APP,
        )

    def test_conversation_rename_and_delete_use_the_conversations_owning_scope(self):
        self.assertIn('const fallbackScope = activeRef.current === dialog.conversation.id', APP)
        self.assertIn('const params = scopeParamsFor(conversationScope);', APP)


    def test_active_conversation_can_export_complete_markdown_history(self):
        self.assertIn('view === "chat" && active && <button', APP)
        self.assertIn('async function exportActiveConversation()', APP)
        self.assertIn('pageParams.set("limit", "500")', APP)
        self.assertIn('if (page.length < 500) break', APP)
        self.assertIn('pageParams.set("before_id", String(beforeId))', APP)
        self.assertIn('const messages = pages.reverse().flat()', APP)
        self.assertIn('new Blob([markdown], { type: "text/markdown;charset=utf-8" })', APP)
        self.assertIn('link.download = `${filename}.md`', APP)
        self.assertIn('activeRef.current === conversationId', APP)
        self.assertIn('setExportingConversation(false)', APP)
        self.assertIn('if (!text || busy || creatingConversation || exportingConversation) return;', APP)
        self.assertIn('disabled={exportingConversation || busy}', APP)
        self.assertIn('aria-busy={exportingConversation}', APP)
        self.assertIn('const conversationScope = activeConversationScopeRef.current', APP)
        self.assertIn('const params = scopeParamsFor(conversationScope)', APP)
        self.assertIn('if (messageCount + page.length > 1_000_000)', APP)
        self.assertIn('activeRef.current === conversationId &&', APP)
        self.assertIn('const exportRequestId = conversationOpenRequestRef.current', APP)
        self.assertIn('conversationOpenRequestRef.current === exportRequestId', APP)
        self.assertIn('scopeKeyFor(activeConversationScopeRef.current || conversationScope)', APP)
        self.assertIn('if (!isCurrentExport()) return;', APP)
        self.assertIn('if (isCurrentExport()) setError', APP)
        self.assertIn('!Number.isNaN(parsedTimestamp.getTime())', APP)
        self.assertIn('setExportingConversation(true)', APP)
        self.assertIn('setExportingConversation(false)', APP)
        self.assertIn('if (!text || busy || creatingConversation || exportingConversation) return;', APP)
        self.assertIn('disabled={status !== "connected" || busy || creatingConversation || exportingConversation}', APP)
        export_start = APP.index("async function exportActiveConversation")
        export_end = APP.index("const headerProjectId", export_start)
        self.assertNotIn('method: "DELETE"', APP[export_start:export_end])


    def test_chat_request_acceptance_precedes_draft_clear_and_optimistic_messages(self):
        send_start = APP.index("async function send()")
        send_end = APP.index("function openConversationDialog", send_start)
        send = APP[send_start:send_end]
        request_index = send.index('const response = await fetch(API + "/chat"')
        accepted_index = send.index("if (!response.ok || !response.body)")
        clear_index = send.index('setDraft("");')
        optimistic_index = send.index("setMessages(previous => [...previous,")
        optimistic = send[optimistic_index:send.index("const reader = response.body.getReader()", optimistic_index)]
        self.assertIn('client_id: crypto.randomUUID(), role: "user", content: text', optimistic)
        self.assertIn('client_id: crypto.randomUUID(), role: "assistant", content: ""', optimistic)
        self.assertLess(request_index, accepted_index)
        self.assertLess(accepted_index, clear_index)
        self.assertLess(clear_index, optimistic_index)
        self.assertIn("Keep the persisted composer draft until the API accepts the turn.", send)
        self.assertIn("persistDrafts(draftsByKeyRef.current)", send)
        self.assertIn('draftStorageKey = `conversation:${conversationId}`', send)
        self.assertIn('delete draftsByKeyRef.current[`scope:${scopeKey}`]', send)

    def test_conversation_export_uses_stable_message_cursors_and_chronological_pages(self):
        start = APP.index("async function exportActiveConversation()")
        end = APP.index("const headerProjectId", start)
        export = APP[start:end]
        self.assertIn('pageParams.set("limit", "500")', export)
        self.assertIn('pageParams.set("before_id", String(beforeId))', export)
        self.assertIn("beforeId = page[0].id!", export)
        self.assertIn("const messages = pages.reverse().flat()", export)
        self.assertIn("pages.push(page)", export)
        self.assertIn("messageCount + page.length > 1_000_000", export)
        self.assertIn("page[page.length - 1].id! >= beforeId", export)
        self.assertNotIn('pageParams.set("offset"', export)

    def test_unsent_drafts_persist_locally_with_bounded_retention(self):
        self.assertIn('const DRAFT_STORAGE_KEY = "evo.desktop.drafts.v1"', APP)
        self.assertIn('const DRAFT_RETENTION_MS = 30 * 24 * 60 * 60 * 1000', APP)
        self.assertIn('const DRAFT_MAX_ENTRIES = 100', APP)
        self.assertIn('const DRAFT_MAX_CHARS = 100_000', APP)
        self.assertIn('const DRAFT_MAX_STORAGE_CHARS = 1_000_000', APP)
        self.assertIn('function loadPersistedDrafts(): Record<string, string>', APP)
        self.assertIn('localStorage.getItem(DRAFT_STORAGE_KEY)', APP)
        self.assertIn('localStorage.setItem(DRAFT_STORAGE_KEY', APP)
        self.assertIn('parsed.version !== 1', APP)
        self.assertIn('key.startsWith("conversation:") || key.startsWith("scope:")', APP)
        self.assertIn('now - item.updatedAt <= DRAFT_RETENTION_MS', APP)
        self.assertIn('prior?.content === content', APP)
        self.assertIn('.slice(0, DRAFT_MAX_ENTRIES)', APP)
        self.assertIn('total + value.content.length > DRAFT_MAX_STORAGE_CHARS', APP)
        self.assertIn('persistDrafts(draftsByKeyRef.current, key)', APP)
        self.assertIn('delete draftsByKeyRef.current[`conversation:${dialog.conversation.id}`]', APP)
        self.assertIn('persistDrafts(draftsByKeyRef.current)', APP)


    def test_chat_header_identifies_the_open_conversation_and_secondary_navigation_exposes_current_page(self):
        self.assertIn('className="conversation-header-title" title={activeConversation?.title || "New conversation"}', APP)
        self.assertIn('{activeConversation?.title || "New conversation"}', APP)
        for destination in ("memory", "hardware", "experiments", "configurations", "workspaces"):
            self.assertIn(f'aria-current={{view === "{destination}" ? "page" : undefined}}', APP)


    def test_configuration_detail_and_revision_responses_are_identity_checked(self):
        self.assertIn('Configuration detail returned an invalid, different, or stale configuration snapshot.', CONFIGURATIONS)
        self.assertIn('item.status !== status', CONFIGURATIONS)
        self.assertIn('new Set(result.items.map(item => (item as Configuration).configuration_id)).size !== result.items.length', CONFIGURATIONS)
        self.assertIn('historyResult.items.some(item => !isRevision(item, id))', CONFIGURATIONS)
        self.assertIn('new Set(historyResult.items.map(item => (item as Revision).revision_id)).size !== historyResult.items.length', CONFIGURATIONS)
        self.assertIn('Configuration history returned invalid ownership, duplicate revisions, or a missing current revision.', CONFIGURATIONS)
        self.assertIn('Revision detail returned a different configuration revision.', CONFIGURATIONS)
        self.assertIn('Configuration creation returned mismatched configuration or revision identity.', CONFIGURATIONS)
        self.assertIn('Revision creation returned mismatched configuration or revision identity.', CONFIGURATIONS)
        self.assertIn('Revision restore returned mismatched configuration or revision identity.', CONFIGURATIONS)
        self.assertIn('result.configuration.current_revision_id !== result.revision.revision_id', CONFIGURATIONS)
        self.assertIn('result.configuration.description !== description', CONFIGURATIONS)
        self.assertIn('result.configuration.name !== selected.name', CONFIGURATIONS)
        self.assertIn('result.configuration.description !== selected.description', CONFIGURATIONS)
        self.assertIn('result.revision.parent_revision_id !== selected.current_revision_id', CONFIGURATIONS)
        self.assertIn('result.revision.revision_number !== 1', CONFIGURATIONS)
        self.assertIn('result.configuration.configuration_id !== selected.configuration_id', CONFIGURATIONS)
        self.assertIn('result.revision.configuration_id !== selected.configuration_id', CONFIGURATIONS)
        self.assertIn('revision.configuration_id !== configurationId || saving', CONFIGURATIONS)
        self.assertIn('const revisionInspectGeneration = useRef(0)', CONFIGURATIONS)
        self.assertIn('request === revisionInspectGeneration.current', CONFIGURATIONS)
        self.assertIn('generation === detailGeneration.current && request === revisionInspectGeneration.current', CONFIGURATIONS)
        self.assertIn('updated.version !== selected.version + 1', CONFIGURATIONS)
        self.assertIn('updated.current_revision_id !== selected.current_revision_id', CONFIGURATIONS)
        self.assertIn('updated.created_at !== selected.created_at', CONFIGURATIONS)
        self.assertIn('updated.updated_at === selected.updated_at', CONFIGURATIONS)
        self.assertIn('Configuration status update returned an unexpected identity, version, or immutable configuration snapshot.', CONFIGURATIONS)
        self.assertIn('updated.version !== selected.version + 1', WORKSPACES)
        self.assertIn('updated.configuration_revision_id !== selected.configuration_revision_id', WORKSPACES)
        self.assertIn('updated.created_at !== selected.created_at', WORKSPACES)
        self.assertIn('updated.updated_at === selected.updated_at', WORKSPACES)
        self.assertIn('Workspace status update returned an unexpected identity, version, or immutable workspace snapshot.', WORKSPACES)

    def test_configuration_registry_is_accessible_and_locked_during_saves(self):
        self.assertIn('aria-label="Configuration registry" aria-busy={loading || saving}', CONFIGURATIONS)
        self.assertIn('aria-pressed={filter === "active"}', CONFIGURATIONS)
        self.assertIn('aria-pressed={filter === "archived"}', CONFIGURATIONS)
        self.assertIn('disabled={saving}', CONFIGURATIONS)
        self.assertIn('disabled={loading || saving}', CONFIGURATIONS)
        self.assertIn('role="status">Loading configurations…</div>', CONFIGURATIONS)
        self.assertIn('role="status" aria-live="polite">{configurations.length}', CONFIGURATIONS)
        self.assertIn('role="status">No revision history returned.</div>', CONFIGURATIONS)
        self.assertIn('disabled={saving} placeholder="e.g. Local coding agent"', CONFIGURATIONS)


    def test_configuration_runtime_surface_reuses_the_console_safety_contract(self):
        # D-039 batch 2: the configurations view starts/stops the local
        # runtime its configuration points at, reusing the model console's
        # exact safety contract — approval-pinned launch, confirmed
        # exact-PID stop, explicit per-action confirmation, and honest
        # ownership disclosure. A process start is never reported "ready".
        self.assertIn('/configurations/${encodeURIComponent(id)}/runtime', CONFIGURATIONS)
        self.assertIn('Start the runtime backing this configuration?', CONFIGURATIONS)
        self.assertIn('Stop the server backing this configuration?', CONFIGURATIONS)
        self.assertIn('fingerprint: plan.fingerprint, approved: true', CONFIGURATIONS)
        self.assertIn('confirmed: true', CONFIGURATIONS)
        self.assertIn('· loading on ', CONFIGURATIONS)
        self.assertIn('aria-label="Backing runtime"', CONFIGURATIONS)
        self.assertIn('running · not started by Evo', CONFIGURATIONS)
        self.assertIn('running · supervised by Evo', CONFIGURATIONS)


    def test_chat_shell_validates_remaining_api_responses_and_avoids_duplicate_history_refreshes(self):
        self.assertIn('typeof conversation.title !== "string" || !conversation.title.trim()', APP)
        self.assertIn("function isTimestamp(value: unknown): value is string", APP)
        self.assertIn("!isTimestamp(message.created_at)", APP)
        self.assertIn("function assertProjectRegistry(value: unknown)", APP)
        self.assertIn('Project selector returned invalid or duplicate active projects.', APP)
        self.assertIn("function assertWorkspaceRegistry(value: unknown, projectId: string)", APP)
        self.assertIn('item.project_id !== projectId || item.status !== "active"', APP)

        send_start = APP.index("async function send()")
        send_end = APP.index("function openConversationDialog", send_start)
        send = APP[send_start:send_end]
        self.assertIn("validateCreatedConversation(await request<Conversation>", send)
        self.assertIn("}), turnScope);", send)
        self.assertIn("assertMessageList(persisted)", send)
        self.assertIn("shouldRefreshConversations = true", send)
        self.assertEqual(send.count("refreshConversations("), 1)

        self.assertIn('request<unknown>("/projects?status=active")', APP)
        self.assertIn("assertProjectRegistry(result)", APP)
        self.assertIn('request<unknown>(`/workspaces?project_id=', APP)
        self.assertIn("assertWorkspaceRegistry(result, scopeProjectId)", APP)
        self.assertNotIn("refreshConversations(search).catch", APP)

    def test_conversation_mutations_and_export_validate_server_results(self):
        self.assertIn("function assertConversationRenameResult(value: unknown", APP)
        self.assertIn("function assertConversationArchiveResult(value: unknown", APP)
        self.assertIn("assertConversationRenameResult(result, dialog.conversation.id, title)", APP)
        self.assertIn("assertConversationArchiveResult(result, conversation.id, archived)", APP)
        export_start = APP.index("async function exportActiveConversation()")
        export_end = APP.index("const headerProjectId", export_start)
        export = APP[export_start:export_end]
        self.assertIn("const page = await request<unknown>", export)
        self.assertIn("assertMessageList(page)", export)

    def test_workspace_registry_validates_full_records_dependencies_and_runtime_evidence(self):
        self.assertIn("function isWorkspace(value: unknown): value is Workspace", WORKSPACES)
        self.assertIn('typeof value.configuration_revision_id === "string"', WORKSPACES)
        self.assertIn('Number.isInteger(value.version)', WORKSPACES)
        self.assertIn('api<unknown>(`/workspaces?status=${status}`)', WORKSPACES)
        self.assertIn('!isWorkspace(result) || result.workspace_id !== id', WORKSPACES)
        self.assertIn('api<unknown>("/projects?status=active")', WORKSPACES)
        self.assertIn('typeof item.current_revision_id !== "string"', WORKSPACES)
        self.assertIn('typeof item.canonical_path !== "string"', WORKSPACES)
        self.assertIn("!isTimestamp(item.created_at)", WORKSPACES)
        self.assertIn("isTimestamp(value.created_at) && isTimestamp(value.updated_at)", WORKSPACES)
        self.assertIn('value.checkout_id.trim().length > 0', WORKSPACES)
        self.assertIn('never silently bind an older revision.', WORKSPACES)
        self.assertNotIn('setRevisionId(result.items[0].revision_id)', WORKSPACES)
        self.assertIn("function isParticipantDescriptor(value: unknown): value is ParticipantDescriptor", WORKSPACES)
        self.assertIn("value.input_contract_versions.every(item => Number.isInteger(item) && item > 0)", WORKSPACES)
        self.assertIn("value.output_contract_versions.every(item => Number.isInteger(item) && item > 0)", WORKSPACES)
        self.assertIn("new Set(value.capabilities).size === value.capabilities.length", WORKSPACES)
        self.assertIn("new Set(value.input_contract_versions).size === value.input_contract_versions.length", WORKSPACES)
        self.assertIn("new Set(value.output_contract_versions).size === value.output_contract_versions.length", WORKSPACES)
        self.assertIn("typeof entry === \"number\" && Number.isFinite(entry)", WORKSPACES)
        self.assertIn("function isParticipantAvailability(value: unknown): value is ParticipantAvailability", WORKSPACES)
        self.assertIn('item.configuration_id !== selected.configuration_id', WORKSPACES)
        self.assertIn('item.configuration_revision_id !== selected.configuration_revision_id', WORKSPACES)
        self.assertIn('result.project_id !== selected.project_id || result.configuration_id !== selected.configuration_id', WORKSPACES)
        self.assertIn('triState(value.completion_verified)', WORKSPACES)
        self.assertIn('value.ephemeral === true', WORKSPACES)


    def test_workspace_creation_revalidates_all_selected_bindings_before_post(self):
        start = WORKSPACES.index("async function submit(event: FormEvent)")
        end = WORKSPACES.index("async function changeStatus()", start)
        submit = WORKSPACES[start:end]
        self.assertIn('projects.find(item => item.project_id === projectId && item.status === "active")', submit)
        self.assertIn('item.configuration_id === configurationId && item.status === "active"', submit)
        self.assertIn('item.revision_id === revisionId && item.configuration_id === configurationId', submit)
        self.assertIn('item.project_id === projectId && item.availability_status === "available"', submit)
        self.assertLess(submit.index("if (!selectedProject || !selectedConfiguration || !selectedRevision"), submit.index('const created = await api<unknown>'))
        self.assertIn("!isWorkspace(created)", submit)
        self.assertIn('created.checkout_id !== (checkoutId || null)', submit)


    def test_workspace_detail_must_match_the_selected_registry_record(self):
        self.assertIn("async (id: string, token: number, expected?: Workspace)", WORKSPACES)
        for field in ("project_id", "configuration_id", "configuration_revision_id", "checkout_id", "status", "version"):
            self.assertIn(f"result.{field} !== expected.{field}", WORKSPACES)
        self.assertIn("const expected = workspaces.find(item => item.workspace_id === id)", WORKSPACES)
        self.assertIn("await loadDetail(id, token, expected)", WORKSPACES)


    def test_configuration_registry_loads_are_generation_safe_and_revision_complete(self):
        self.assertIn("function isConfiguration(value: unknown): value is Configuration", CONFIGURATIONS)
        self.assertIn("function isRevision(value: unknown, configurationId?: string): value is Revision", CONFIGURATIONS)
        self.assertIn('value.configuration_id.trim().length > 0', CONFIGURATIONS)
        self.assertIn('value.content_hash.trim().length > 0', CONFIGURATIONS)
        self.assertIn('value.parent_revision_id.trim().length > 0', CONFIGURATIONS)
        self.assertIn("isTimestamp(value.created_at)", CONFIGURATIONS)
        self.assertIn("isTimestamp(value.created_at) && isTimestamp(value.updated_at)", CONFIGURATIONS)
        self.assertIn("async (id: string, generation: number, expected?: Configuration)", CONFIGURATIONS)
        self.assertIn("configurationResult.version !== expected.version", CONFIGURATIONS)
        self.assertIn("configurationResult.status !== expected.status", CONFIGURATIONS)
        self.assertIn("The selected configuration is no longer in the loaded registry.", CONFIGURATIONS)
        self.assertIn("function isRevisionResult(value: unknown): value is RevisionResult", CONFIGURATIONS)
        self.assertIn('!historyResult.items.some(item => (item as Revision).revision_id === configurationResult.current_revision_id)', CONFIGURATIONS)
        self.assertIn('new Set(historyResult.items.map(item => (item as Revision).revision_number)).size !== historyResult.items.length', CONFIGURATIONS)
        load_start = CONFIGURATIONS.index("const loadConfigurations = useCallback")
        load_end = CONFIGURATIONS.index("const loadDetail = useCallback", load_start)
        loader = CONFIGURATIONS[load_start:load_end]
        self.assertIn("return result.items as Configuration[]", loader)
        self.assertNotIn("setConfigurations(", loader)
        self.assertIn("setConfigurations(items);", CONFIGURATIONS[CONFIGURATIONS.index("const refresh = useCallback"):CONFIGURATIONS.index("useEffect(() =>", CONFIGURATIONS.index("const refresh = useCallback"))])
        self.assertIn("if (!alive || generation !== detailGeneration.current) return;\n        setConfigurations(items);", CONFIGURATIONS)
        self.assertIn("!isRevisionResult(result)", CONFIGURATIONS)
        self.assertIn("!isRevision(full, configurationId)", CONFIGURATIONS)
        self.assertIn("!isConfiguration(updated)", CONFIGURATIONS)


    def test_configuration_mutations_invalidate_revision_inspection_and_enforce_monotonic_history(self):
        submit_start = CONFIGURATIONS.index("async function submit(event: FormEvent)")
        submit_end = CONFIGURATIONS.index("async function inspectRevision", submit_start)
        submit = CONFIGURATIONS[submit_start:submit_end]
        self.assertIn("revisionInspectGeneration.current += 1", submit)
        self.assertIn("result.configuration.version !== selected.version + 1", submit)
        self.assertIn("result.revision.revision_number !== previousRevision.revision_number + 1", submit)
        self.assertIn("The current configuration revision is missing from the loaded history.", submit)
        self.assertIn('if (filter !== "active")', submit)
        restore_start = CONFIGURATIONS.index("async function restoreRevision")
        restore_end = CONFIGURATIONS.index("async function changeStatus", restore_start)
        restore = CONFIGURATIONS[restore_start:restore_end]
        self.assertIn("revisionInspectGeneration.current += 1", restore)
        self.assertIn("!revisions.some(item => item.revision_id === revision.revision_id)", restore)
        self.assertIn("result.configuration.version !== selected.version + 1", restore)
        self.assertIn("result.revision.revision_number !== previousRevision.revision_number + 1", restore)


    def test_task_workspace_review_validates_nested_execution_evidence(self):
        self.assertIn("summary.applied) + Number(summary.pending)", AGENT_WORKSPACES)
        self.assertIn("observedCounts.applied === summary.applied", AGENT_WORKSPACES)
        self.assertIn("new Set(history.map(item => (item as Record<string, unknown>).change_id)).size !== history.length", AGENT_WORKSPACES)

        self.assertIn("function isTaskWorkspaceExecutionEvidence(value: unknown)", AGENT_WORKSPACES)
        self.assertIn("value.execution_evidence.length > 20", AGENT_WORKSPACES)
        self.assertIn("value.execution_evidence.every(isTaskWorkspaceExecutionEvidence)", AGENT_WORKSPACES)
        self.assertIn("isVerificationEvidenceSummary", AGENT_WORKSPACES)
        self.assertIn("isManagedExecution(check.managed_execution, false)", AGENT_WORKSPACES)
        self.assertIn("check.workspace_snapshot_stable === null || typeof check.workspace_snapshot_stable === \"boolean\"", AGENT_WORKSPACES)

    def test_execution_evidence_preserves_exact_argv_boundaries(self):
        # The managed-execution history (WorkloadSchedulerPanel) renders each
        # command's argv as JSON so array boundaries stay exact. The removed
        # task-review execution-evidence surface no longer exists (D-038).
        self.assertIn("JSON.stringify(item.argv)", AGENT_WORKSPACES)
        self.assertNotIn('item.argv.join(" ")', AGENT_WORKSPACES)


    def test_task_review_details_remain_readable_and_responsive(self):
        self.assertIn(".conversation-task-review>summary", CSS)
        self.assertIn("font-size:11px;line-height:1.5", CSS)
        self.assertIn(".conversation-task-review summary:focus-visible", CSS)
        self.assertIn("@media(max-width:620px){\n  .conversation-task-review-toolbar", CSS)
        self.assertIn(".conversation-task-review-toolbar .quiet-button{width:100%;min-height:38px}", CSS)


    def test_intermediate_width_shell_uses_compact_rail_with_overlay_navigation(self):
        self.assertIn("@media(min-width:621px) and (max-width:850px){", CSS)
        self.assertIn(".sidebar{width:68px;padding:20px 10px 12px;align-items:center}", CSS)
        # B1: the dead .mobile-scope-controls CSS was removed (nothing rendered
        # it); scope targeting lives in the project navigation, which the band
        # overlay reuses. The rail toggle and overlay contract replace it.
        self.assertIn(".mobile-nav-toggle{display:inline-flex", CSS)
        self.assertIn(".sidebar.mobile-open{position:fixed;inset:0 auto 0 0;z-index:31;width:min(310px,88vw)", CSS)
        self.assertIn("@media(min-width:621px) and (max-width:760px){", CSS)

    def test_desktop_sidebar_can_collapse_and_persists_preference(self):
        self.assertIn('const [sidebarCollapsed, setSidebarCollapsed] = useState(() =>', APP)
        self.assertIn('localStorage.getItem("evo.desktop.sidebar-collapsed.v1")', APP)
        self.assertIn('localStorage.setItem("evo.desktop.sidebar-collapsed.v1", String(sidebarCollapsed))', APP)
        self.assertIn('className={`sidebar ${sidebarCollapsed ? "collapsed" : ""} ${mobileNavOpen ? "mobile-open" : ""}`}', APP)
        self.assertIn('aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}', APP)
        self.assertIn(".sidebar.collapsed{width:68px", CSS)
        self.assertIn("@media(max-width:620px){.desktop-sidebar-toggle{display:none}", CSS)

    def test_composer_announces_distinct_send_and_response_states(self):
        self.assertIn('const [turnPhase, setTurnPhase] = useState<"idle" | "sending" | "waiting" | "streaming">("idle")', APP)
        self.assertIn('setTurnPhase("sending")', APP)
        self.assertIn('setTurnPhase("waiting")', APP)
        self.assertIn('setTurnPhase("streaming")', APP)
        self.assertIn('setTurnPhase("idle")', APP)
        self.assertIn('role="status" aria-live="polite" aria-atomic="true">{turnPhase === "sending" ? "Sending message…" : turnPhase === "waiting" ? "Waiting for model response…" : turnPhase === "streaming" ? "Generating response…" : ""}', APP)
        self.assertIn(".composer-turn-status{color:#a8bfd8;font-weight:600;min-width:0}", CSS)

    def test_fenced_code_blocks_have_individual_accessible_copy_controls(self):
        self.assertIn("function markdownNodeText(node: ReactNode): string", APP)
        self.assertIn("function CodeBlock({ children }: { children: ReactNode })", APP)
        self.assertIn('navigator.clipboard.writeText(code)', APP)
        self.assertIn('className="code-copy-button"', APP)
        self.assertIn('aria-label={label} title={label}', APP)
        self.assertIn('pre: ({ children }) => <CodeBlock>{children}</CodeBlock>', APP)
        self.assertIn(".code-block-wrap{position:relative;margin:12px 0}", CSS)
        self.assertIn(".code-copy-button:disabled", CSS)


    def test_keyboard_focus_indicator_is_available_across_interactive_controls(self):
        self.assertIn(":where(button,a,input,select,textarea,summary,[tabindex]):focus-visible", CSS)
        self.assertIn("outline:2px solid #83a9d2", CSS)
        self.assertIn("outline-offset:3px", CSS)

    def test_reduced_motion_preference_disables_global_animation_and_smooth_scrolling(self):
        self.assertIn("@media(prefers-reduced-motion:reduce)", CSS)
        self.assertIn("scroll-behavior:auto!important", CSS)
        self.assertIn("animation-duration:.01ms!important", CSS)
        self.assertIn("transition-duration:.01ms!important", CSS)


    def test_existing_conversation_navigation_remains_available_during_generation(self):
        switch_start = APP.index("const switchScope = useCallback")
        switch_end = APP.index("const refreshConversations", switch_start)
        switch_scope = APP[switch_start:switch_end]
        self.assertIn("if (busy && !activeRef.current) return;", switch_scope)
        history_start = APP.index('<div className="history"')
        history_end = APP.index('<div className="nav-label">CAPABILITIES</div>', history_start)
        history = APP[history_start:history_end]
        self.assertIn("onClick={() => openConversation(conversation)}", history)
        self.assertNotIn("onClick={() => openConversation(conversation)} disabled={busy}", history)
        self.assertIn('disabled={(busy && !active) || scopeLoading}', APP)
        send_start = APP.index("async function send()")
        send_end = APP.index("async function checkInterruptedTurn()", send_start)
        send = APP[send_start:send_end]
        self.assertIn("if (!text || busy || creatingConversation || exportingConversation) return;", send)
        self.assertIn("const isCurrentTurn = () => activeRef.current === conversationId", send)

    def test_sidebar_groups_capabilities_separately_from_local_ai_views(self):
        # B1: the empty SYSTEM eyebrow was removed (it rendered no content and
        # was hidden by positional CSS); LOCAL AI is the single honest group
        # header for the local-model views. Grouping and order stay contracted.
        # D-038 removed the Agents nav item; Memory is now the sole CAPABILITIES
        # entry, so it anchors the group-before-items ordering contract.
        self.assertIn('<div className="nav-label">CAPABILITIES</div>', APP)
        self.assertIn('<div className="nav-label">LOCAL AI</div>', APP)
        self.assertNotIn('<div className="nav-label">SYSTEM</div>', APP)
        self.assertLess(APP.index('<div className="nav-label">CAPABILITIES</div>'), APP.index('title="Memory"'))
        self.assertLess(APP.index('title="Memory"'), APP.index('<div className="nav-label">LOCAL AI</div>'))
        self.assertLess(APP.index('<div className="nav-label">LOCAL AI</div>'), APP.index('title="Models"'))
        self.assertLess(APP.index('title="Hardware"'), APP.index('<details className="sidebar-more-tools"'))

    def test_runtime_profiles_feed_scheduler_resource_admission(self):
        self.assertIn("resident_vram_mib", API)
        self.assertIn("estimated_ram_mib", API)
        self.assertIn("runtime_profile_id", API)
        self.assertIn("runtime_profile_id:runtimeProfileId||null", AGENT_WORKSPACES)
        self.assertIn("explicit resident VRAM plus architecture-derived KV cache", AGENT_WORKSPACES)
        self.assertIn("resource_estimates_complete", API)
        self.assertIn("kv_cache_estimate_mib(*dims)", (ROOT / "src" / "evo_experiments" / "scheduler.py").read_text(encoding="utf-8"))

    def test_hardware_runtime_profiles_are_persistent_editable_and_advisory(self):
        self.assertIn("function RuntimeProfilesPanel()", AGENT_WORKSPACES)
        self.assertIn('api<RuntimeProfile[]>("/hardware/profiles")', AGENT_WORKSPACES)
        self.assertIn('method:selectedId?"PUT":"POST"', AGENT_WORKSPACES)
        self.assertIn('"/estimate"', AGENT_WORKSPACES)
        self.assertIn("context_size", AGENT_WORKSPACES)
        self.assertIn("kv_heads", AGENT_WORKSPACES)
        self.assertIn("head_dim", AGENT_WORKSPACES)
        self.assertIn("Unknown means Evo lacks enough validated information to claim that the profile fits.", AGENT_WORKSPACES)
        self.assertIn('@app.put("/api/v1/hardware/profiles/{profile_id}")', API)
        self.assertIn('@app.get("/api/v1/hardware/profiles/{profile_id}/estimate")', API)
        self.assertIn('if exists is None:', API)
        self.assertIn('fit_assessment = "unknown"', (ROOT / "src" / "evo_experiments" / "intelligence.py").read_text(encoding="utf-8"))
        self.assertIn('"fit_assessment":fit_assessment', (ROOT / "src" / "evo_experiments" / "intelligence.py").read_text(encoding="utf-8"))
        self.assertIn("No runtime is started or changed.", AGENT_WORKSPACES)


    def test_qwen4_deployment_planner_is_exposed_as_read_only_evidence(self):
        self.assertIn('function DeploymentPlanPanel()', AGENT_WORKSPACES)
        self.assertIn('/hardware/model-deployment-plan?quantization=', AGENT_WORKSPACES)
        self.assertIn('plan.fit_assessment.reason', AGENT_WORKSPACES)
        self.assertIn('plan.required_evidence_before_execution', AGENT_WORKSPACES)
        self.assertIn('plan.unknowns', AGENT_WORKSPACES)
        self.assertIn('<DeploymentPlanPanel/>', AGENT_WORKSPACES)
        self.assertIn('READ ONLY', AGENT_WORKSPACES)

    def test_acquisition_area_is_a_searchable_curated_catalog_with_honest_fit_labels(self):
        # The acquisition disclosure browses Evo's curated catalog by
        # default and searches ALL of Hugging Face live when the user
        # types (user directive 2026-12-09 — the catalog must not be
        # capped at the curated 28). Both modes render weights-only fit
        # verdicts labeled conservative (SSD-streaming runtimes exceed
        # them — a weights-only estimate is not final), and wired Qwen4
        # entries keep the approval-gated acquisition workflows reachable
        # from their rows — including when they surface in search results.
        self.assertIn("/hardware/model-catalog", MODELS_BROWSER)
        self.assertIn("/hardware/hf-search", MODELS_BROWSER)
        self.assertIn('aria-label="Search models"', MODELS_BROWSER)
        self.assertIn("Fits in VRAM", MODELS_BROWSER)
        self.assertIn("Fits with offload", MODELS_BROWSER)
        self.assertIn("Likely over budget", MODELS_BROWSER)
        self.assertIn("Browse only", MODELS_BROWSER)
        self.assertIn("approximate", MODELS_BROWSER)
        self.assertIn("<NativeModelCard flow={flow}/>", MODELS_BROWSER)
        # The GGUF card is repo-scoped (see the dedicated pin below): it
        # receives the catalog row's repository and display name.
        self.assertIn("<GgufModelCard discovery={discovery} discoveryError={discoveryError} repository={row.id} name={row.name}/>", MODELS_BROWSER)
        self.assertIn(".catalog-list{", CSS)

    def test_gguf_acquisition_card_is_repo_scoped_for_any_wired_repository(self):
        # User directive 2026-12-09: the acquisition flow must present the
        # repository being acquired (Inkling-2-Mini GGUF for testing), not
        # Qwen4-hardcoded copy. The native Basalt card stays Qwen4-specific
        # because the Basalt pack is Qwen4-only; its "35B params · A3B
        # active" chip therefore remains the only such chip.
        self.assertIn("repository={row.id}", MODELS_BROWSER)
        self.assertIn("r.repository===repository", MODELS_BROWSER)
        self.assertNotIn('badge="GGUF · llama.cpp" title="Qwen4-35B-A3B"', MODELS_BROWSER)
        self.assertEqual(MODELS_BROWSER.count("35B params · A3B active"), 1)

    def test_acquisition_covers_any_gguf_repository_from_search(self):
        # Owner decision 2026-12-09: acquisition is not limited to a
        # reviewed shortlist. Search rows that look like GGUF repositories
        # offer the same approval-gated flow; the card discovers a repo's
        # own quantization sets on demand when the shared discovery report
        # does not cover it. Repos without GGUF weights stay honestly
        # browse-only — the flow downloads GGUF quantizations.
        self.assertIn("/hardware/model-discovery?repository=", MODELS_BROWSER)
        self.assertIn("Browse only — acquisition downloads GGUF weights", MODELS_BROWSER)
        self.assertNotIn("acquisition not wired yet", MODELS_BROWSER)

    def test_backend_installations_are_listed_as_verified_managed_inventory(self):
        self.assertIn('@router.get("/api/v1/hardware/backend-installations")', BACKEND_INSTALL_API)
        self.assertIn("WHERE status='completed' ORDER BY updated_at DESC LIMIT 100", BACKEND_INSTALL_API)
        self.assertIn('api<{items:InstalledBackend[]}>("/hardware/backend-installations")', AGENT_WORKSPACES)
        self.assertIn("Installed Evo-managed backends", MODELS_BROWSER)
        self.assertIn("Listing a backend does not execute or activate it.", MODELS_BROWSER)

    def test_deployment_evidence_snapshots_can_be_opened_for_reproduction(self):
        self.assertIn('/hardware/deployment-profiles/"+encodeURIComponent(id)', AGENT_WORKSPACES)
        self.assertIn('Inspect evidence', AGENT_WORKSPACES)
        self.assertIn('Deployment evidence detail', AGENT_WORKSPACES)
        self.assertIn('JSON.stringify(snapshotDetail,null,2)', AGENT_WORKSPACES)

    def test_backend_install_uses_background_worker_and_durable_status_polling(self):
        self.assertIn('def build_backend_install_router(connection, lock, executor=None):', BACKEND_INSTALL_API)
        self.assertIn('executor.submit(', BACKEND_INSTALL_API)
        self.assertIn('def _install_backend_job(', BACKEND_INSTALL_API)
        self.assertIn('backend_install_executor = ThreadPoolExecutor', API)
        self.assertIn('build_backend_install_router(lab_db.connection, lab_db.lock, backend_install_executor)', API)
        self.assertIn('job.status!=="installing"', MODELS_BROWSER)
        self.assertIn('/hardware/backend-installations/"+encodeURIComponent(job.id)', MODELS_BROWSER)
        self.assertIn('def backend_install_cancel(job_id: str):', BACKEND_INSTALL_API)
        self.assertIn('progress_bytes', BACKEND_INSTALL_API)
        self.assertIn('promotion_marker_sha256', BACKEND_INSTALL_API)
        self.assertIn('Request cancellation', MODELS_BROWSER)
        self.assertIn('job.current_stage', MODELS_BROWSER)
        self.assertIn('<progress', MODELS_BROWSER)
        self.assertIn('_verify_promoted_installation', BACKEND_INSTALL_API)

    def test_ready_managed_runtime_exposes_exact_model_api_identity_discovery(self):
        self.assertIn('def _discover_model_api_ids(port):', MANAGED_RUNTIME_API)
        self.assertIn('http://127.0.0.1:', MANAGED_RUNTIME_API)
        self.assertIn('def managed_runtime_models(runtime_id: str, profile_id: str):', MANAGED_RUNTIME_API)
        self.assertIn('provider_identity_guessed', MANAGED_RUNTIME_API)
        self.assertIn('Discover model API IDs', AGENT_WORKSPACES)
        self.assertIn('Model IDs reported by this local runtime', AGENT_WORKSPACES)
        self.assertIn('These identifiers were returned by the endpoint, not inferred', AGENT_WORKSPACES)
        self.assertIn('sampler=lambda: sample_runtime_resources(connection, lock, runtime_id)', MANAGED_RUNTIME_API)
        self.assertIn('peak_owned_process_gpu_mib', MANAGED_RUNTIME_API)
        self.assertIn('peak_owned_process_pss_mib', MANAGED_RUNTIME_API)
        self.assertIn('peak_owned_process_gpu_mib', AGENT_WORKSPACES)
        self.assertIn('peak_owned_process_pss_mib', AGENT_WORKSPACES)

    def test_installed_backend_can_be_selected_for_a_profile_without_auto_activation(self):
        self.assertIn('api<{items:InstalledBackend[]}>("/hardware/backend-installations")', AGENT_WORKSPACES)
        self.assertIn('Installed Evo-managed backend', AGENT_WORKSPACES)
        self.assertIn('update("executable_path",selected.result.executable_path)', AGENT_WORKSPACES)
        self.assertIn('The runtime profile changes only when you explicitly save it', AGENT_WORKSPACES)
        self.assertIn('activation still requires a separate managed-runtime approval', AGENT_WORKSPACES)

    def test_verified_model_acquisitions_can_be_selected_for_runtime_profiles(self):
        self.assertIn('def hardware_model_acquisition_list(limit: int = 50):', API)
        self.assertIn('WHERE status=\'completed\' AND result_json IS NOT NULL', API)
        self.assertIn('api<{items:AcquiredModel[]}>("/hardware/model-acquisitions")', AGENT_WORKSPACES)
        self.assertIn('Acquired Evo model artifact', AGENT_WORKSPACES)
        self.assertIn('update("model_file",model.result.destination+"/"+artifactPath)', AGENT_WORKSPACES)
        self.assertIn('The profile changes only when you explicitly save it', AGENT_WORKSPACES)
        self.assertIn('model acquisition itself never activates a runtime', AGENT_WORKSPACES)

    def test_profile_editor_exposes_read_only_configuration_candidates(self):
        self.assertIn('/hardware/profiles/"+encodeURIComponent(selectedId)+"/experiment-candidates', AGENT_WORKSPACES)
        self.assertIn('function planCandidates()', AGENT_WORKSPACES)
        self.assertIn('Bounded configuration candidates · not executed', AGENT_WORKSPACES)
        self.assertIn('Load into new profile', AGENT_WORKSPACES)
        self.assertIn('Loading a candidate only fills the unsaved profile editor', AGENT_WORKSPACES)
        self.assertIn('candidatePlan.limitations', AGENT_WORKSPACES)

if __name__ == "__main__":
    unittest.main()
