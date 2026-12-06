import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
API = (ROOT / "src" / "evo_core" / "api.py").read_text(encoding="utf-8")
PROJECTS = (ROOT / "desktop" / "src" / "ProjectsWorkspace.tsx").read_text(encoding="utf-8")
CONFIGURATIONS = (ROOT / "desktop" / "src" / "ConfigurationsWorkspace.tsx").read_text(encoding="utf-8")
WORKSPACES = (ROOT / "desktop" / "src" / "WorkspaceRegistryWorkspace.tsx").read_text(encoding="utf-8")
AGENT_WORKSPACES = (ROOT / "desktop" / "src" / "Workspaces.tsx").read_text(encoding="utf-8")
BACKEND_INSTALL_API = (ROOT / "src" / "evo_core" / "backend_install_api.py").read_text(encoding="utf-8")
MANAGED_RUNTIME_API = (ROOT / "src" / "evo_core" / "managed_runtime_api.py").read_text(encoding="utf-8")
STORE = (ROOT / "src" / "evo_core" / "store.py").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")
SETTINGS = (ROOT / "desktop" / "src" / "SettingsWorkspace.tsx").read_text(encoding="utf-8")


class DesktopNavigationContractTests(unittest.TestCase):
    def test_active_model_status_is_subtle_and_details_are_disclosed_on_demand(self):
        self.assertIn('<details className="model-status">', APP)
        self.assertIn('<summary className="model-pill" aria-label="Active model details">', APP)
        self.assertIn('className="model-status-panel" role="group" aria-label="Active model connection details"', APP)
        self.assertIn('{health?.provider || "Unavailable"}', APP)
        self.assertIn('{health?.endpoint || "Unavailable"}', APP)
        self.assertIn("This panel reports the active connection; it does not change model or provider settings.", APP)
        self.assertIn('.model-status-panel{position:absolute', CSS)
        self.assertIn('.model-status>summary::-webkit-details-marker', CSS)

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
        self.assertIn('setShowJumpToLatest(!following)', APP)
        self.assertIn('.jump-to-latest{', CSS)
        self.assertIn('overflow-anchor:none', CSS)
        self.assertIn('function messageKey(message: Message, index: number): string', APP)
        self.assertIn('key={messageKey(message, index)}', APP)
        self.assertIn('client_id: crypto.randomUUID()', APP)
        self.assertIn('const [copied, setCopied] = useState<string | null>(null)', APP)
        self.assertIn('copyMessage(messageKey(message, index), message.content)', APP)
        self.assertIn('new Set(ids).size !== ids.length', APP)
        self.assertIn('id <= ids[index - 1]', APP)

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
        project_end = APP.index("function openProjectRun", project_start)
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

    def test_mobile_drawer_keeps_conversation_history_and_scope_controls_available(self):
        self.assertIn('.sidebar.mobile-open .history{display:flex', CSS)
        self.assertIn('.sidebar.mobile-open .project-context{display:block}', CSS)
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
        for destination in ("agents", "memory", "hardware", "experiments", "configurations", "workspaces"):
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

    def test_project_recent_work_can_open_the_matching_agent_run(self):
        self.assertIn('onOpenRun?: (projectId: string, runId: string) => void', PROJECTS)
        self.assertIn('onOpenRun?.(selected.project_id, run.id)', PROJECTS)
        self.assertIn('>Inspect</button>', PROJECTS)
        self.assertIn("function openProjectRun(projectId: string, runId: string)", APP)
        handler_start = APP.index("function openProjectRun(")
        handler_end = APP.index("async function openProjectConversation", handler_start)
        handler = APP[handler_start:handler_end]
        self.assertIn('setFocusedAgentRun(runId)', handler)
        self.assertIn('setScopeProjectId(projectId)', handler)
        self.assertIn('setScopeWorkspaceId(null)', handler)
        self.assertIn('activeRef.current = null', handler)
        self.assertIn('setActiveConversation(null)', handler)
        self.assertIn('setDraft(draftsByKeyRef.current[`scope:${projectId}:`] || "")', handler)
        self.assertIn('conversationOpenRequestRef.current += 1', handler)
        self.assertIn('setMessages([])', handler)

    def test_project_activity_identifies_each_workspace_scope(self):
        self.assertIn('workspace_name?: string | null', PROJECTS)
        self.assertIn('workspaceName: item.name', PROJECTS)
        self.assertIn('const workspaceNames = new Map(workspaces.map(workspace => [workspace.workspace_id, workspace.name]))', PROJECTS)
        self.assertIn('const workspaceId = conversation.workspace_id ?? null', PROJECTS)
        self.assertIn('const rawWorkspaceId = run.metadata?.workspace_id', PROJECTS)
        self.assertIn('workspace_name: workspaceId', PROJECTS)
        self.assertIn('workspace_id: workspaceId', PROJECTS)
        self.assertIn('(conversation.workspace_id ? "Execution workspace" : "Project-wide")', PROJECTS)
        self.assertIn('(run.workspace_id ? "Execution workspace" : "Project-wide")', PROJECTS)
        self.assertIn('Conversation scope: {conversation.workspace_name', PROJECTS)
        self.assertIn('Parent scope: {run.workspace_name', PROJECTS)
        self.assertIn('role="status" aria-live="polite"', PROJECTS)
        self.assertIn('{conversation.workspace_name || (conversation.workspace_id ? "Execution workspace" : "Project-wide")}', PROJECTS)
        self.assertIn('{run.workspace_name || (run.workspace_id ? "Execution workspace" : "Project-wide")}', PROJECTS)
        self.assertIn('aria-label={`Continue conversation: ${conversation.title || "Untitled conversation"}`}', PROJECTS)
        self.assertIn('aria-label={`Inspect task: ${String(run.metadata?.request || run.summary || run.kind)}`}', PROJECTS)
        self.assertIn('(Date.parse(right || "") || 0) - (Date.parse(left || "") || 0)', PROJECTS)
        self.assertIn('aria-busy={projectActivityLoading}', PROJECTS)
        activity_effect = PROJECTS[PROJECTS.index('if (!selectedId) {'):PROJECTS.index('useEffect(() => {\n    if (!provisionMode)')]
        self.assertIn('setRecentConversations([])', activity_effect)
        self.assertIn('setRecentRuns([])', activity_effect)
        self.assertIn('setProjectActivityRefresh(current => current + 1)', PROJECTS)
        self.assertIn('{projectActivityLoading ? "Refreshing…" : "Refresh activity"}', PROJECTS)
        self.assertIn('const checkoutAvailability = checkouts.reduce(', PROJECTS)
        self.assertIn('aria-label="Checkout directory availability"', PROJECTS)
        self.assertIn('.project-overview-activity>.panel-toolbar{grid-column:1/-1', CSS)
        self.assertIn('{checkoutAvailability.available} available', PROJECTS)
        self.assertIn('{checkoutAvailability.missing} missing', PROJECTS)
        self.assertIn('{checkoutAvailability.unavailable} unavailable', PROJECTS)

    def test_project_activity_preserves_null_scope_and_rejects_cross_scope_records(self):
        activity_start = PROJECTS.index("const workspaceNames = new Map(")
        activity_end = PROJECTS.index("const newestFirst =", activity_start)
        activity = PROJECTS[activity_start:activity_end]
        self.assertIn("conversation.workspace_id ?? null", activity)
        self.assertIn("const rawWorkspaceId = run.metadata?.workspace_id", activity)
        self.assertIn("run.metadata.project_id !== selectedId", activity)
        self.assertIn("conversation.project_id !== selectedId", activity)
        self.assertIn("value.project_id === projectId", PROJECTS)
        self.assertIn("!isProjectWorkspace(item, selectedId)", PROJECTS)
        self.assertIn("workspaceId !== scopes[index].workspaceId", activity)
        self.assertIn("value.metadata.workspace_id === null || value.metadata.workspace_id === undefined", PROJECTS)
        self.assertIn("typeof value.metadata.workspace_id === \"string\"", PROJECTS)
        self.assertIn("the API returned an invalid item list.", activity)
        self.assertIn("the API returned an item outside the requested project/workspace scope.", activity)
        self.assertIn("workspace_name: workspaceId ? workspaceNames.get(workspaceId) ?? null : null", activity)
        self.assertNotIn("scopes[index].workspaceName", activity)

    def test_project_registry_supports_search_and_deterministic_order(self):
        self.assertIn('projectSearch, setProjectSearch', PROJECTS)
        self.assertIn('const visibleProjects = useMemo(() => {', PROJECTS)
        self.assertIn('[project.name, project.description, project.project_type || ""]', PROJECTS)
        self.assertIn('left.name.localeCompare(right.name)', PROJECTS)
        self.assertIn('visibleProjects.map(project => (', PROJECTS)
        self.assertIn('Find a project', PROJECTS)
        self.assertIn('No projects match this search.', PROJECTS)
        self.assertIn('.project-list-search input{', CSS)

    def test_checkout_filters_reset_when_switching_projects(self):
        select_start = PROJECTS.index("async function selectProject(")
        select_end = PROJECTS.index("function beginCreateProject()", select_start)
        select_project = PROJECTS[select_start:select_end]
        self.assertIn('setCheckoutFilter("all")', select_project)
        self.assertIn('setCheckoutSearch("")', select_project)
        provision_start = PROJECTS.index("async function submitProvision(")
        provision_end = PROJECTS.index("async function submitProject(", provision_start)
        provision = PROJECTS[provision_start:provision_end]
        self.assertIn('setCheckoutFilter("all")', provision)
        self.assertIn('setCheckoutSearch("")', provision)
        self.assertIn('setSelectedCheckout(null)', provision)

    def test_project_checkouts_support_search_filtering_and_path_copy(self):
        self.assertIn('checkoutFilter, setCheckoutFilter', PROJECTS)
        self.assertIn('checkoutSearch, setCheckoutSearch', PROJECTS)
        self.assertIn('const visibleCheckouts = useMemo(() => {', PROJECTS)
        self.assertIn('checkout.canonical_path, checkout.branch_or_ref || "", checkout.last_known_commit || ""', PROJECTS)
        self.assertIn('checkoutFilter === "attention" && status !== "available"', PROJECTS)
        self.assertIn('localeCompare(right.canonical_path)', PROJECTS)
        self.assertIn('navigator.clipboard.writeText(checkout.canonical_path)', PROJECTS)
        self.assertIn('Could not copy the checkout path.', PROJECTS)
        self.assertIn('aria-label={`Copy path: ${checkout.canonical_path}`}', PROJECTS)
        self.assertIn('aria-label={`Edit checkout metadata: ${checkout.canonical_path}`}', PROJECTS)
        self.assertIn('aria-label={`Refresh availability: ${checkout.canonical_path}`}', PROJECTS)
        self.assertIn('aria-label={`Unregister checkout: ${checkout.canonical_path}`}', PROJECTS)
        self.assertIn('No checkouts match your search and filter.', PROJECTS)
        self.assertIn('No checkouts match your search.', PROJECTS)
        self.assertIn('No checkouts in this filter.', PROJECTS)
        self.assertIn('role="group" aria-label="Filter checkouts"', PROJECTS)
        self.assertIn('aria-pressed={checkoutFilter === "available"}', PROJECTS)
        self.assertIn('.checkout-toolbar{display:flex;', CSS)
        self.assertIn('.checkout-search input{', CSS)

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

    def test_project_registry_search_supports_multi_term_queries_and_accessible_filters(self):
        self.assertIn("function matchesSearch(searchable: string, query: string): boolean", PROJECTS)
        self.assertIn(".split(/\\s+/).filter(Boolean)", PROJECTS)
        self.assertIn(".every(term => normalized.includes(term))", PROJECTS)
        self.assertIn('aria-label="Project list" aria-busy={loading}', PROJECTS)
        self.assertIn('aria-pressed={filter === "active"}', PROJECTS)
        self.assertIn('aria-pressed={filter === "archived"}', PROJECTS)
        self.assertIn('aria-pressed={selectedId === project.project_id}', PROJECTS)
        self.assertIn('className="project-list-search-row"', PROJECTS)
        self.assertIn('aria-label="Clear project search"', PROJECTS)
        self.assertIn('onClick={() => setProjectSearch("")}', PROJECTS)
        self.assertIn('className="checkout-search-row"', PROJECTS)
        self.assertIn('aria-label="Clear checkout search"', PROJECTS)
        self.assertIn('onClick={() => setCheckoutSearch("")}', PROJECTS)
        self.assertIn('aria-label="Registered checkouts" aria-busy={saving}', PROJECTS)
        self.assertIn('role="status">No projects match this search.', PROJECTS)
        self.assertIn('role="status">{checkoutSearch && checkoutFilter !== "all" ?', PROJECTS)
        self.assertIn(".project-list-search-row{", CSS)
        self.assertIn(".checkout-search-row{", CSS)
        self.assertIn(".search-clear{", CSS)

    def test_project_and_checkout_search_feedback_is_consistent_and_accessible(self):
        self.assertIn('role="status" aria-live="polite">{visibleProjects.length} shown of {projects.length}', PROJECTS)
        self.assertIn('aria-controls="project-list-results"', PROJECTS)
        self.assertIn('id="project-list-results" role="region" aria-label="Project list"', PROJECTS)
        self.assertIn('role="status">Loading projects…</div>', PROJECTS)
        self.assertIn('className="empty-state" role="status">\n              {filter === "active" ? "No active projects. Create one to get started." : "No archived projects."}', PROJECTS)
        self.assertIn('role="status" aria-live="polite">{visibleCheckouts.length} shown of {checkouts.length} checkouts', PROJECTS)
        self.assertIn('aria-controls="registered-checkout-results"', PROJECTS)
        self.assertIn('id="registered-checkout-results" role="region" aria-label="Registered checkouts"', PROJECTS)
        self.assertIn('No checkouts match your search and filter.', PROJECTS)
        self.assertIn('No checkouts match your search.', PROJECTS)
        self.assertIn('No checkouts in this filter.', PROJECTS)
        self.assertIn('role="status">No checkouts registered to this project.</div>', PROJECTS)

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
        for destination in ("agents", "memory", "hardware", "experiments", "configurations", "workspaces"):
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

    def test_project_and_checkout_responses_are_identity_checked(self):
        self.assertIn('item.status !== status', PROJECTS)
        self.assertIn('Project list returned invalid items for the requested status.', PROJECTS)
        self.assertIn('new Set(result.items.map(item => (item as Project).project_id)).size !== result.items.length', PROJECTS)
        self.assertIn('Project detail returned invalid or conflicting registry identity.', PROJECTS)
        self.assertIn('checkoutResult.items.some(item => !isCheckout(item) || item.project_id !== id)', PROJECTS)
        self.assertIn("function isTimestamp(value: unknown): value is string", PROJECTS)
        self.assertIn("isTimestamp(value.created_at) && isTimestamp(value.updated_at)", PROJECTS)
        self.assertIn("isTimestamp(value.started_at)", PROJECTS)
        self.assertIn('new Set(checkoutResult.items.map(item => (item as Checkout).checkout_id)).size !== checkoutResult.items.length', PROJECTS)
        self.assertIn('Project checkout list returned invalid project ownership or duplicate identities.', PROJECTS)
        self.assertIn('Project workspace activity returned invalid or duplicate workspace identities.', PROJECTS)
        self.assertIn('isTimestamp(value.created_at) && isTimestamp(value.updated_at)', PROJECTS)
        self.assertIn('Number.isInteger(value.version) && (value.version as number) > 0', PROJECTS)
        self.assertIn('Project creation returned mismatched project identity or fields.', PROJECTS)
        self.assertIn('created.version !== 1', PROJECTS)
        self.assertIn('isTimestamp(workspace.created_at) && isTimestamp(workspace.updated_at)', PROJECTS)
        self.assertIn('Number.isInteger(workspace.version)', PROJECTS)
        self.assertIn('result.workspace.version !== 1', PROJECTS)
        self.assertIn('updated.version !== selected.version + 1', PROJECTS)
        self.assertIn('updated.description !== projectDescription', PROJECTS)
        self.assertIn('updated.git_remote !== nullable(gitRemote)', PROJECTS)
        self.assertIn('updated.default_ref !== nullable(defaultRef)', PROJECTS)
        self.assertIn('updated.project_type !== nullable(projectType)', PROJECTS)
        self.assertIn('updated.updated_at === selected.updated_at', PROJECTS)
        self.assertIn('updated.created_at !== selected.created_at', PROJECTS)
        self.assertIn('Project update returned an unexpected identity, version, or metadata snapshot.', PROJECTS)
        self.assertIn('updated.version !== selected.version + 1', PROJECTS)
        self.assertIn('updated.git_remote !== selected.git_remote', PROJECTS)
        self.assertIn('updated.updated_at === selected.updated_at', PROJECTS)
        self.assertIn('Project status update returned an unexpected identity, version, or immutable project snapshot.', PROJECTS)
        self.assertIn('updated.version !== selectedCheckout.version + 1', PROJECTS)
        self.assertIn('updated.branch_or_ref !== nullable(checkoutBranch)', PROJECTS)
        self.assertIn('updated.last_known_commit !== nullable(checkoutCommit)', PROJECTS)
        self.assertIn('updated.updated_at === selectedCheckout.updated_at', PROJECTS)
        self.assertIn('Checkout update returned an unexpected identity, version, or metadata snapshot.', PROJECTS)
        self.assertIn('updated.version !== checkout.version + 1', PROJECTS)
        self.assertIn('updated.availability_status !== checkout.availability_status', PROJECTS)
        self.assertIn('Availability refresh returned an unexpected checkout identity, version, or state transition.', PROJECTS)
        self.assertIn('Checkout registration returned a different project or missing checkout identity.', PROJECTS)
        self.assertIn('created.version !== 1', PROJECTS)
        self.assertIn('Checkout update returned an unexpected identity, version, or metadata snapshot.', PROJECTS)
        self.assertIn('Availability refresh returned an unexpected checkout identity, version, or state transition.', PROJECTS)
        self.assertIn('Checkout unregister returned an unexpected identity or outcome.', PROJECTS)

    def test_project_provisioning_validates_configuration_revision_and_created_bindings(self):
        self.assertIn('type ProjectProvisionResult = {', PROJECTS)
        self.assertIn('type ProvisionConfiguration =', PROJECTS)
        self.assertIn('type ProvisionRevision =', PROJECTS)
        self.assertIn('function isProvisionConfiguration(value: unknown): value is ProvisionConfiguration', PROJECTS)
        self.assertIn('function isProvisionRevision(value: unknown, configurationId: string): value is ProvisionRevision', PROJECTS)
        self.assertIn('value.configuration_id === configurationId', PROJECTS)
        self.assertIn('Provisioning configuration options returned invalid identities or status.', PROJECTS)
        self.assertIn('Provisioning revision list returned invalid configuration ownership or duplicate identities.', PROJECTS)
        self.assertIn('Choose both a configuration and an exact revision, or leave both unset.', PROJECTS)
        self.assertIn('The selected configuration revision is no longer available.', PROJECTS)
        provision_start = PROJECTS.index('async function submitProvision')
        provision_end = PROJECTS.index('async function submitProject', provision_start)
        provision = PROJECTS[provision_start:provision_end]
        validation_index = provision.index('Project provisioning returned incomplete or mismatched project, checkout, or workspace state.')
        clear_index = provision.index('setProvisionMode(false);')
        self.assertLess(validation_index, clear_index)
        self.assertIn('result.status !== "completed"', provision)
        self.assertIn("result.error !== null", provision)
        self.assertIn('result.project.version !== 1', provision)
        self.assertIn('result.checkout.version !== 1', provision)
        self.assertIn('result.workspace.version !== 1', provision)
        self.assertIn('result.checkout.canonical_path !== result.canonical_path', provision)
        self.assertIn('result.workspace.configuration_revision_id !== revisionId', provision)
        self.assertIn('result.workspace.checkout_id !== result.checkout.checkout_id', provision)
        self.assertIn('result.workspace_bound !== Boolean(configurationId)', provision)
        self.assertIn('const items = await fetchProjects(filter);', provision)
        self.assertNotIn('api<ProjectList>("/projects?status=" + filter)', provision)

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


    def test_chat_shell_validates_remaining_api_responses_and_avoids_duplicate_history_refreshes(self):
        self.assertIn('typeof conversation.title !== "string" || !conversation.title.trim()', APP)
        self.assertIn("function isTimestamp(value: unknown): value is string", APP)
        self.assertIn("!isTimestamp(message.created_at)", APP)
        self.assertIn("!isTimestamp(run.started_at)", APP)
        self.assertIn("!isTimestamp(event.created_at)", APP)
        self.assertIn("Number.isInteger(event.id)", APP)
        self.assertIn("function assertProjectRegistry(value: unknown)", APP)
        self.assertIn('Project selector returned invalid or duplicate active projects.', APP)
        self.assertIn("function assertWorkspaceRegistry(value: unknown, projectId: string)", APP)
        self.assertIn('item.project_id !== projectId || item.status !== "active"', APP)
        self.assertIn("function assertConversationRunList(value: unknown)", APP)
        self.assertIn('typeof run.kind !== "string" || !run.kind.trim()', APP)
        self.assertIn('(run.summary !== undefined && run.summary !== null && typeof run.summary !== "string")', APP)
        self.assertIn('summary?: string | null', APP)
        self.assertIn('function assertConversationRunDetail(value: unknown, runId: string, conversationId: string)', APP)
        self.assertIn('value.id !== runId', APP)
        self.assertIn('value.metadata.conversation_id !== conversationId', APP)
        self.assertIn('new Set(value.events.map(event => (event as { id: number }).id)).size !== value.events.length', APP)
        self.assertIn('new Set(value.background_events.map(event => (event as { id: number }).id)).size !== value.background_events.length', APP)
        self.assertIn('assertConversationRunDetail(detail, run.id, active)', APP)

        send_start = APP.index("async function send()")
        send_end = APP.index("function openConversationDialog", send_start)
        send = APP[send_start:send_end]
        self.assertIn("validateCreatedConversation(await request<Conversation>", send)
        self.assertIn("}), turnScope);", send)
        self.assertIn("assertMessageList(persisted)", send)
        self.assertIn("shouldRefreshConversations = true", send)
        self.assertEqual(send.count("refreshConversations("), 1)

        activity_start = APP.index('const rows = await request<unknown>(`/agents?')
        activity_end = APP.index("setConversationRuns(detailed)", activity_start)
        activity = APP[activity_start:activity_end]
        self.assertIn("assertConversationRunList(rows)", activity)
        self.assertIn("assertConversationRunDetail(detail, run.id, active)", activity)
        self.assertIn('const detail = await request<unknown>(`/agents/${encodeURIComponent(run.id)}?${params.toString()}`)', activity)

        self.assertIn('request<unknown>("/projects?status=active")', APP)
        self.assertIn("assertProjectRegistry(result)", APP)
        self.assertIn('request<unknown>(`/workspaces?project_id=', APP)
        self.assertIn("assertWorkspaceRegistry(result, scopeProjectId)", APP)
        self.assertNotIn("refreshConversations(search).catch", APP)

    def test_conversation_mutations_and_export_validate_server_results(self):
        self.assertIn("function assertConversationRenameResult(value: unknown", APP)
        self.assertIn("function assertConversationArchiveResult(value: unknown", APP)
        self.assertIn("function assertConversationApprovalResult(value: unknown", APP)
        self.assertIn("assertConversationApprovalResult(result, approved)", APP)
        self.assertIn("assertConversationRenameResult(result, dialog.conversation.id, title)", APP)
        self.assertIn("assertConversationArchiveResult(result, conversation.id, archived)", APP)
        export_start = APP.index("async function exportActiveConversation()")
        export_end = APP.index("const headerProjectId", export_start)
        export = APP[export_start:export_end]
        self.assertIn("const page = await request<unknown>", export)
        self.assertIn("assertMessageList(page)", export)

    def test_project_activity_validates_records_and_detects_duplicate_or_conflicting_identities(self):
        self.assertIn("function isRecord(value: unknown): value is Record<string, unknown>", PROJECTS)
        self.assertIn("type ProjectConversation = { id: string; title: string; created_at: string; updated_at: string; message_count: number; project_id: string;", PROJECTS)
        self.assertIn('type ProjectWorkspace = { workspace_id: string; name: string; status: "active" | "archived"; project_id: string; checkout_id: string | null; configuration_id: string; configuration_revision_id: string; created_at: string; updated_at: string; version: number }', PROJECTS)
        self.assertIn("function isProjectConversation(value: unknown): value is ProjectConversation", PROJECTS)
        conversation_guard_start = PROJECTS.index("function isProjectConversation")
        conversation_guard_end = PROJECTS.index("function isProjectRun", conversation_guard_start)
        self.assertIn("isTimestamp(value.created_at) && isTimestamp(value.updated_at)", PROJECTS[conversation_guard_start:conversation_guard_end])
        self.assertIn("function isProjectRun(value: unknown): value is ProjectRun", PROJECTS)
        self.assertIn("Number.isInteger(value.version) && (value.version as number) > 0", PROJECTS)
        self.assertIn("typeof value.metadata.project_id === \"string\"", PROJECTS)
        self.assertIn("the API returned a malformed activity record.", PROJECTS)
        self.assertIn("const responseIds = new Set<string>();", PROJECTS)
        self.assertIn("the API returned a duplicate identity in one scope response.", PROJECTS)
        self.assertIn("the same identity returned conflicting ownership or content across scopes.", PROJECTS)
        self.assertIn("the same identity returned conflicting ownership or state across scopes.", PROJECTS)
        self.assertIn("previous.workspace_id !== workspaceId", PROJECTS)
        self.assertIn("previous.updated_at !== conversation.updated_at", PROJECTS)
        self.assertIn("Number.isInteger(value.message_count)", PROJECTS)
        self.assertIn("previous.message_count !== conversation.message_count", PROJECTS)
        self.assertIn("JSON.stringify(previous.metadata) !== JSON.stringify(run.metadata)", PROJECTS)
        self.assertIn("previous.started_at !== run.started_at", PROJECTS)


    def test_project_provisioning_never_substitutes_an_unrequested_configuration_revision(self):
        self.assertIn("function isProvisionConfiguration(value: unknown): value is ProvisionConfiguration", PROJECTS)
        self.assertIn('typeof value.configuration_id === "string" && value.configuration_id.trim().length > 0', PROJECTS)
        self.assertIn('typeof value.current_revision_id === "string" && value.current_revision_id.trim().length > 0', PROJECTS)
        self.assertIn("function isProvisionRevision(value: unknown, configurationId: string): value is ProvisionRevision", PROJECTS)
        self.assertIn("value.configuration_id === configurationId", PROJECTS)
        self.assertIn("Never silently substitute an older revision for the configuration's current pin.", PROJECTS)
        self.assertNotIn("setProvisionRevisionId(result.items[0].revision_id)", PROJECTS)


    def test_project_and_checkout_registry_records_validate_full_response_shapes(self):
        self.assertIn("function isProject(value: unknown): value is Project", PROJECTS)
        self.assertIn('typeof value.description === "string"', PROJECTS)
        self.assertIn('value.status === "active" || value.status === "archived"', PROJECTS)
        self.assertIn("Number.isInteger(value.version)", PROJECTS)
        self.assertIn("function isCheckout(value: unknown): value is Checkout", PROJECTS)
        self.assertIn('typeof value.canonical_path === "string"', PROJECTS)
        self.assertIn('typeof value.availability_status === "string"', PROJECTS)
        self.assertIn('api<unknown>(`/projects?status=${status}`)', PROJECTS)
        self.assertIn('!Number.isInteger(result.total)', PROJECTS)
        self.assertIn('result.items.some(item => !isProject(item) || item.status !== status)', PROJECTS)
        self.assertIn('api<unknown>(`/projects/${encodeURIComponent(id)}`)', PROJECTS)
        self.assertIn('!isProject(projectResult) || projectResult.project_id !== id', PROJECTS)
        self.assertIn('checkoutResult.items.some(item => !isCheckout(item) || item.project_id !== id)', PROJECTS)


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


    def test_project_detail_must_match_the_selected_registry_snapshot(self):
        self.assertIn("async (id: string, token: number, expected?: Project)", PROJECTS)
        self.assertIn("projectResult.status !== expected.status", PROJECTS)
        self.assertIn("projectResult.version !== expected.version", PROJECTS)
        self.assertIn("const expected = projects.find(item => item.project_id === id)", PROJECTS)
        self.assertIn("await loadDetail(id, token, expected)", PROJECTS)


    def test_project_and_checkout_mutations_validate_complete_records(self):
        self.assertIn('const created = await api<unknown>("/projects"', PROJECTS)
        self.assertIn("!isProject(created)", PROJECTS)
        self.assertIn("!isProject(updated)", PROJECTS)
        self.assertIn("!isCheckout(created)", PROJECTS)
        self.assertIn("!isCheckout(updated)", PROJECTS)
        self.assertIn('const result = await api<unknown>(', PROJECTS)
        self.assertIn('!isRecord(result) || result.checkout_id !== checkout.checkout_id || result.unregistered !== true', PROJECTS)


    def test_project_activity_requires_complete_workspace_scope_records(self):
        self.assertIn("function isProjectWorkspace(value: unknown, projectId: string)", PROJECTS)
        self.assertIn("typeof value.workspace_id === \"string\" && value.workspace_id.trim().length > 0", PROJECTS)
        self.assertIn("value.project_id === projectId", PROJECTS)
        self.assertIn("!Number.isInteger(result.total) || (result.total as number) < result.items.length", PROJECTS)
        self.assertIn("result.items.some(item => !isProjectWorkspace(item, selectedId))", PROJECTS)
        self.assertIn("value.project_id.trim().length > 0", PROJECTS)
        self.assertIn("value.metadata.project_id.trim().length > 0", PROJECTS)


    def test_project_provisioning_uses_complete_dependency_and_result_guards(self):
        self.assertIn("function isProvisionConfiguration(value: unknown)", PROJECTS)
        self.assertIn("function isProvisionRevision(value: unknown, configurationId: string)", PROJECTS)
        self.assertIn("function isProvisionResult(value: unknown): value is ProjectProvisionResult", PROJECTS)
        self.assertIn("const result = await api<unknown>(\n        \"/projects/provision\",", PROJECTS)
        self.assertIn("!isProvisionResult(result)", PROJECTS)
        self.assertIn("new Set(result.items.map(item => (item as ProvisionRevision).revision_number)).size !== result.items.length", PROJECTS)

    def test_agent_detail_responses_must_match_the_selected_run_and_plan(self):
        refresh_start = AGENT_WORKSPACES.index("const refreshDetail = useCallback")
        refresh_end = AGENT_WORKSPACES.index("useEffect(() => {", refresh_start)
        refresh_detail = AGENT_WORKSPACES[refresh_start:refresh_end]
        self.assertIn("selectedRunRef.current !== id", refresh_detail)
        self.assertIn("isRunDetail(result, id)", refresh_detail)
        self.assertIn("Agent run detail returned invalid or mismatched event evidence.", refresh_detail)
        load_plan = AGENT_WORKSPACES[AGENT_WORKSPACES.index("const loadPlan = useCallback"):refresh_start]
        self.assertIn("isAgentPlanDetail(result, id)", load_plan)
        self.assertIn("Agent plan detail returned invalid or mismatched lifecycle evidence.", load_plan)

    def test_task_workspace_inspection_invalidates_stale_run_requests(self):
        self.assertIn("function resetTaskWorkspaceInspection()", AGENT_WORKSPACES)
        reset = AGENT_WORKSPACES[AGENT_WORKSPACES.index("function resetTaskWorkspaceInspection()"):AGENT_WORKSPACES.index("const [registryWorkspaces", AGENT_WORKSPACES.index("function resetTaskWorkspaceInspection()"))]
        self.assertIn("taskReviewGeneration.current += 1", reset)
        self.assertIn("taskFileGeneration.current += 1", reset)
        self.assertIn("taskFileChangesGeneration.current += 1", reset)
        self.assertIn("resetTaskWorkspaceInspection();", AGENT_WORKSPACES[AGENT_WORKSPACES.index("useEffect(() => {\n    runsGeneration.current"):])
        self.assertIn("selectedRunRef.current !== requestedRunId", AGENT_WORKSPACES[AGENT_WORKSPACES.index("async function loadTaskFiles"):])
        self.assertIn("taskFileGeneration.current !== requestGeneration", AGENT_WORKSPACES[AGENT_WORKSPACES.index("async function createTaskFile"):])
        self.assertIn("taskFileGeneration.current !== requestGeneration", AGENT_WORKSPACES[AGENT_WORKSPACES.index("async function saveTaskFile"):])

    def test_agent_start_and_plan_mutations_validate_returned_identities(self):
        self.assertIn("Agent start returned invalid run or task workspace identity evidence.", AGENT_WORKSPACES)
        self.assertIn("Agent plan proposal returned invalid lifecycle or step evidence.", AGENT_WORKSPACES)
        self.assertIn("Agent plan execution returned invalid plan or run identity evidence.", AGENT_WORKSPACES)
        self.assertIn('api<unknown>("/agents", json(', AGENT_WORKSPACES)
        self.assertIn('api<unknown>("/agents/plans", json(', AGENT_WORKSPACES)
        self.assertIn('result.plan_id !== plan.id', AGENT_WORKSPACES)

    def test_task_workspace_review_evidence_is_validated_before_display(self):
        self.assertIn("function isTaskWorkspaceReview(value: unknown, operationId: string)", AGENT_WORKSPACES)
        self.assertIn("Task workspace review returned invalid or mismatched change evidence.", AGENT_WORKSPACES)
        self.assertIn("(value.patch_bytes as number) !== new TextEncoder().encode(value.patch).length", AGENT_WORKSPACES)
        self.assertIn("item.operation_id === operationId", AGENT_WORKSPACES)
        review_start = AGENT_WORKSPACES.index("async function loadTaskReview")
        review_end = AGENT_WORKSPACES.index("async function start(", review_start)
        review = AGENT_WORKSPACES[review_start:review_end]
        self.assertIn("api<unknown>", review)
        self.assertIn("isTaskWorkspaceReview(result, operationId)", review)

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

    def test_agent_run_and_plan_detail_responses_validate_nested_evidence(self):
        self.assertIn("function isRunDetail(value: unknown, runId: string)", AGENT_WORKSPACES)
        self.assertIn("function isAgentPlanDetail(value: unknown, planId: string)", AGENT_WORKSPACES)
        self.assertIn("Agent run detail returned invalid or mismatched event evidence.", AGENT_WORKSPACES)
        self.assertIn("Agent plan detail returned invalid or mismatched lifecycle evidence.", AGENT_WORKSPACES)
        self.assertIn("Number.isSafeInteger(event.id)", AGENT_WORKSPACES)
        self.assertIn("const stepIds = new Set<string>()", AGENT_WORKSPACES)
        self.assertIn("(step.position as number) < 0", AGENT_WORKSPACES)
        self.assertIn("const eventIds = new Set<number>()", AGENT_WORKSPACES)
        self.assertIn("api<unknown>(\"/agents/plans/\"", AGENT_WORKSPACES)
        self.assertIn("api<unknown>(\"/agents/\"", AGENT_WORKSPACES)

    def test_agent_run_and_plan_lists_validate_records_and_reject_duplicate_ids(self):
        self.assertIn("function isRunRecord(value: unknown)", AGENT_WORKSPACES)
        self.assertIn("function isRunList(value: unknown)", AGENT_WORKSPACES)
        self.assertIn("function isAgentPlanSummary(value: unknown)", AGENT_WORKSPACES)
        self.assertIn("function isAgentPlanSummaryList(value: unknown)", AGENT_WORKSPACES)
        self.assertIn("Agent run list returned invalid or duplicate records.", AGENT_WORKSPACES)
        self.assertIn("Agent plan list returned invalid or duplicate records.", AGENT_WORKSPACES)
        self.assertIn("new Set(value.map(item => (item as Run).id)).size === value.length", AGENT_WORKSPACES)
        self.assertIn("new Set(value.map(item => (item as AgentPlanSummary).id)).size === value.length", AGENT_WORKSPACES)

    def test_task_workspace_lifecycle_records_are_validated_and_inspection_is_generation_safe(self):
        self.assertIn("function isTaskWorkspaceOperation(value: unknown)", AGENT_WORKSPACES)
        self.assertIn("function isTaskWorkspaceOperationList(value: unknown, projectId: string | null)", AGENT_WORKSPACES)
        self.assertIn("function isTaskWorkspaceOperationDetail(value: unknown, operationId: string, expected: TaskWorkspaceOperation)", AGENT_WORKSPACES)
        self.assertIn("value.destination_path !== expected.destination_path", AGENT_WORKSPACES)
        self.assertIn("(expected.task_workspace_id !== null && value.task_workspace_id !== expected.task_workspace_id)", AGENT_WORKSPACES)
        self.assertIn("(expected.checkout_id !== null && value.checkout_id !== expected.checkout_id)", AGENT_WORKSPACES)
        self.assertIn("const expected = taskOperations.find(item => item.operation_id === operationId)", AGENT_WORKSPACES)
        self.assertIn("Task workspace operation list returned invalid, duplicate, or cross-project records.", AGENT_WORKSPACES)
        self.assertIn("Task workspace operation detail returned invalid, changed, or mismatched lifecycle evidence.", AGENT_WORKSPACES)
        inspect_start = AGENT_WORKSPACES.index("async function inspectTaskOperation")
        inspect_end = AGENT_WORKSPACES.index("async function loadTaskFiles", inspect_start)
        inspect = AGENT_WORKSPACES[inspect_start:inspect_end]
        self.assertIn("const token = ++taskOperationGeneration.current", inspect)
        self.assertIn("token !== taskOperationGeneration.current", inspect)
        self.assertIn("if (token === taskOperationGeneration.current) setTaskOperationBusy(false)", inspect)
        scope_start = AGENT_WORKSPACES.index("useEffect(() => {\n    runsGeneration.current")
        self.assertIn("taskOperationGeneration.current += 1", AGENT_WORKSPACES[scope_start:])

    def test_task_workspace_file_responses_are_validated_before_use(self):
        self.assertIn("function isTaskWorkspaceFileListing(value: unknown, operationId: string, path: string)", AGENT_WORKSPACES)
        self.assertIn("function isTaskWorkspaceFileContent(value: unknown, operationId: string, path: string)", AGENT_WORKSPACES)
        self.assertIn("function isTaskWorkspaceFileChange(value: unknown, operationId: string, path: string, expectedSourceRevision?: string)", AGENT_WORKSPACES)
        self.assertIn("function isTaskWorkspaceFileChanges(value: unknown, operationId: string)", AGENT_WORKSPACES)
        self.assertIn("source_revision?:string", AGENT_WORKSPACES)
        self.assertIn("value.source_revision === undefined && expectedSourceRevision !== undefined", AGENT_WORKSPACES)
        self.assertIn("isTaskWorkspaceFileChange(item, operationId, String(item.path), String(value.source_revision))", AGENT_WORKSPACES)
        self.assertIn("new Set(value.items.map(item => (item as TaskWorkspaceFileChange).change_id)).size === value.items.length", AGENT_WORKSPACES)
        self.assertIn("api<unknown>(\"/task-workspaces/\" + encodeURIComponent(operationId) + \"/files?\"", AGENT_WORKSPACES)
        self.assertIn("Task workspace file listing returned invalid or mismatched data.", AGENT_WORKSPACES)
        self.assertIn("Task workspace file content returned invalid or mismatched data.", AGENT_WORKSPACES)
        self.assertIn("Task workspace file change history returned invalid or mismatched data.", AGENT_WORKSPACES)
        self.assertIn("verify the workspace before retrying.", AGENT_WORKSPACES)

    def test_task_file_listing_exposes_scan_budget_and_inexact_totals(self):
        self.assertIn("total_exact:boolean;scan_truncated:boolean;scan_limit:number;omitted_unreadable:number", AGENT_WORKSPACES)
        self.assertIn("At least \"+taskFiles.total+\" entries", AGENT_WORKSPACES)
        self.assertIn("scan budget \"+taskFiles.scan_limit+\" reached", AGENT_WORKSPACES)
        self.assertIn("unreadable entries omitted", AGENT_WORKSPACES)

    def test_coding_work_starts_through_conversation_without_separate_launcher(self):
        self.assertNotIn("ConversationTaskLauncher", APP)
        self.assertNotIn("onStartTask=", APP)
        self.assertIn("ConversationTaskReview", APP)
        self.assertIn("New conversation", PROJECTS)
        self.assertNotIn("New coding task", PROJECTS)
        self.assertNotIn("onStartTask", PROJECTS)
        self.assertIn('selected.status !== "active"', PROJECTS)
        self.assertIn("onOpenWorkspaces: () => void", AGENT_WORKSPACES)
        self.assertIn("Manage workspaces", AGENT_WORKSPACES)
        self.assertIn('setView("workspaces")', APP)
        self.assertIn("export function ConversationTaskReview", AGENT_WORKSPACES)
        self.assertIn('"/task-workspaces/" + encodeURIComponent(operationId) + "/review"', AGENT_WORKSPACES)
        self.assertIn("isTaskWorkspaceReview(result, operationId)", AGENT_WORKSPACES)
        self.assertIn('"/task-workspaces/" + encodeURIComponent(operationId)', AGENT_WORKSPACES)
        self.assertIn('operation.status !== "completed"', AGENT_WORKSPACES)
        self.assertIn('operationStatus === "provisioning"', AGENT_WORKSPACES)
        self.assertIn("window.setInterval(() => void refresh(), 5000)", AGENT_WORKSPACES)
        self.assertIn("recovery_required", AGENT_WORKSPACES)
        self.assertIn("Review changes · ", AGENT_WORKSPACES)
        self.assertIn('review.status !== "ok"', AGENT_WORKSPACES)
        self.assertIn("review.unstable", AGENT_WORKSPACES)
        self.assertIn("review.excluded_files", AGENT_WORKSPACES)
        self.assertIn("review.unreadable_files", AGENT_WORKSPACES)
        self.assertIn("review.truncation_reason", AGENT_WORKSPACES)
        self.assertIn("verification_evidence_summary", AGENT_WORKSPACES)
        self.assertIn("run.managed_executions", AGENT_WORKSPACES)
        self.assertIn("run.managed_executions_omitted", AGENT_WORKSPACES)
        self.assertIn("JSON.stringify(execution.argv)", AGENT_WORKSPACES)
        self.assertIn("execution.returncode", AGENT_WORKSPACES)
        self.assertIn("execution.stdout_truncated", AGENT_WORKSPACES)
        self.assertIn("execution.stderr_truncated", AGENT_WORKSPACES)
        self.assertIn("execution.artifacts", AGENT_WORKSPACES)
        self.assertIn("review.file_change_history", AGENT_WORKSPACES)
        self.assertIn("change.before_sha256", AGENT_WORKSPACES)
        self.assertIn("change.after_sha256", AGENT_WORKSPACES)
        self.assertIn("change.error_code", AGENT_WORKSPACES)
        self.assertIn("Inspect ", AGENT_WORKSPACES)
        self.assertIn(".conversation-task-review-write-history", CSS)
        self.assertIn("verification_evidence_summary.denied_checks", AGENT_WORKSPACES)
        self.assertIn("verification_evidence_summary.timed_out_checks", AGENT_WORKSPACES)
        self.assertIn(".conversation-task-review-commands", CSS)
        self.assertIn(".conversation-task-review-evidence-summary", CSS)
        self.assertIn("run.summary", APP)
        self.assertIn("Finished", APP)
        self.assertIn(".conversation-run-summary", CSS)
        self.assertIn(".conversation-task-review-warning", CSS)
        self.assertIn(".conversation-task-review", CSS)
        self.assertNotIn("taskLauncherOpen", APP)
        self.assertNotIn("setTaskLauncherOpen", APP)
        self.assertIn("window.setInterval(() => void refresh(), 5000)", APP)
        self.assertIn("setConversationRuns(detailed)", APP)
        self.assertIn("export function ConversationTaskLauncher", AGENT_WORKSPACES)
        self.assertIn('api<unknown>("/workspaces?status=active")', AGENT_WORKSPACES)
        self.assertIn('api<unknown>("/configurations?status=active")', AGENT_WORKSPACES)
        self.assertIn("current_revision_id", AGENT_WORKSPACES)
        self.assertIn("configuration_revision_id", AGENT_WORKSPACES)
        self.assertIn("configuration_name: string", AGENT_WORKSPACES)
        self.assertIn("configuration_name: configurationNames.get(item.configuration_id)", AGENT_WORKSPACES)
        self.assertIn("{item.name} · {item.configuration_name} — {item.checkout_path}", AGENT_WORKSPACES)
        self.assertIn("identityMatchedProjectWorkspaces", AGENT_WORKSPACES)
        self.assertIn("not its current revision", AGENT_WORKSPACES)
        self.assertIn("readinessCheckFailed", AGENT_WORKSPACES)
        self.assertIn("Retry readiness check", AGENT_WORKSPACES)
        self.assertIn("setWorkspaces([])", AGENT_WORKSPACES)
        self.assertIn("setSelectedWorkspaceId(\"\")", AGENT_WORKSPACES)
        self.assertIn('"/checkouts/" + encodeURIComponent(id)', AGENT_WORKSPACES)
        self.assertIn("conversation_id: conversationId", AGENT_WORKSPACES)
        self.assertIn("isolate_workspace: isolateWorkspace", AGENT_WORKSPACES)
        self.assertIn("onStarted(result.run_id)", AGENT_WORKSPACES)
        self.assertIn('aria-label="Start a coding task"', AGENT_WORKSPACES)
        self.assertIn(".conversation-task-launcher", CSS)

    def test_chat_task_activity_exposes_scoped_cancellation_and_live_status(self):
        self.assertIn("background_task?: { status: string; cancel_requested: boolean }", APP)
        self.assertIn('"background_task" | "events" | "background_events"', APP)
        self.assertIn('typeof value.background_task.cancel_requested !== "boolean"', APP)
        self.assertIn("value.background_task !== null", APP)
        self.assertIn("background_task: detail.background_task", APP)
        self.assertIn("async function cancelConversationRun(runId: string)", APP)
        self.assertIn('`/agents/${encodeURIComponent(runId)}/cancel${suffix}`', APP)
        self.assertIn("cancellationScope", APP)
        self.assertIn("result.cancelled !== \"boolean\"", APP)
        self.assertIn("run.background_task?.status || run.status", APP)
        self.assertIn('run.background_task.status === "cancel_requested"', APP)
        self.assertIn('"Cancel task"', APP)
        self.assertIn('"Cancellation requested"', APP)



    def test_chat_task_history_does_not_repeat_expanded_older_entries(self):
        self.assertIn("recentBackgroundEvents(run.background_events ?? []).slice(-8).map", APP)
        self.assertIn("recentToolEvents(run.events ?? []).slice(-8).map", APP)
        self.assertIn("recentBackgroundEvents(run.background_events ?? [], (run.background_events ?? []).length).slice(0, -8).map", APP)
        self.assertIn("recentToolEvents(run.events ?? [], (run.events ?? []).length).slice(0, -8).map", APP)


    def test_chat_task_progress_history_is_bounded_chronological_and_transparent(self):
        self.assertIn("function recentBackgroundEvents(events:", APP)
        self.assertIn(".sort((left, right) =>", APP)
        self.assertIn(".slice(-limit)", APP)
        self.assertIn("Showing the latest 8 updates;", APP)
        self.assertIn("summary.length > 240", APP)
        self.assertIn("function recentToolEvents(events:", APP)
        self.assertIn("Showing the latest 8 recorded actions;", APP)
        self.assertIn("Show {(run.background_events ?? []).length - 8} earlier updates", APP)
        self.assertIn("Show {(run.events?.length ?? 0) - 8} earlier recorded actions", APP)
        self.assertIn(".slice(0, -8)", APP)
        self.assertIn(".conversation-run-older-events", CSS)


    def test_project_overview_explains_coding_task_prerequisites(self):
        self.assertIn('aria-label="Coding task prerequisites"', PROJECTS)
        self.assertIn('aria-live="polite" aria-atomic="false"', PROJECTS)
        self.assertIn("Connect a working directory to start coding tasks", PROJECTS)
        self.assertIn("Register existing checkout", PROJECTS)
        self.assertIn("No checkout is currently confirmed available", PROJECTS)
        self.assertIn("active workspace and configuration", PROJECTS)
        self.assertIn(".project-task-readiness", CSS)


    def test_project_task_activity_uses_readable_lifecycle_labels(self):
        self.assertIn("function projectTaskStatusLabel(status: string)", PROJECTS)
        self.assertIn('case "awaiting_approval": return "Waiting for approval"', PROJECTS)
        self.assertIn("aria-label={`Task status: ${projectTaskStatusLabel(run.status)}`}", PROJECTS)


    def test_project_overview_reports_workspace_readiness_without_guessing(self):
        self.assertIn("projectWorkspacesLoaded", PROJECTS)
        self.assertIn("setProjectWorkspacesLoaded(true)", PROJECTS)
        self.assertIn("active execution workspace", PROJECTS)
        self.assertIn("workspace/configuration link", PROJECTS)
        self.assertIn("The launcher still checks checkout availability and the selected scope before execution.", PROJECTS)
        self.assertIn("Workspace readiness could not be confirmed", PROJECTS)
        self.assertIn("onOpenWorkspaces(selected.project_id)", PROJECTS)
        self.assertIn("activeConfigurationsLoaded", PROJECTS)
        self.assertIn('typeof value.configuration_id === "string"', PROJECTS)
        self.assertIn('typeof value.configuration_revision_id === "string"', PROJECTS)
        self.assertIn("activeConfigurationWorkspaceCount", PROJECTS)
        self.assertIn("configuration.current_revision_id === workspace.configuration_revision_id", PROJECTS)
        self.assertIn("activeConfigurationIdentityMatchCount", PROJECTS)
        self.assertIn("not its current revision", PROJECTS)
        self.assertIn("No active project workspace is linked to an active configuration", PROJECTS)


    def test_conversation_activity_explains_terminal_task_outcomes(self):
        self.assertIn("function terminalTaskOutcome(status: string)", APP)
        self.assertIn('case "completed":', APP)
        self.assertIn('case "failed":', APP)
        self.assertIn('case "cancelled":', APP)
        self.assertIn('case "interrupted":', APP)
        self.assertIn("Outcome: {terminalTaskOutcome", APP)
        self.assertIn('aria-label={`Task status:', APP)
        self.assertIn(".conversation-run-outcome", CSS)


    def test_conversation_task_detail_uses_latest_bounded_lifecycle_events(self):
        self.assertIn("background_events_omitted?: number", APP)
        self.assertIn("value.background_events_omitted", APP)
        self.assertIn("detail.background_events_omitted ?? 0", APP)
        self.assertIn("outside the detail response limit", APP)
        self.assertIn("background_agent.recent_events", API)
        self.assertIn("background_agent.event_count", API)
        self.assertIn("background_events_omitted", API)


    def test_project_task_activity_can_return_to_its_conversation(self):
        self.assertIn("finished_at?: string | null", PROJECTS)
        self.assertIn("run.finished_at", PROJECTS)
        self.assertIn("run.metadata.conversation_id", PROJECTS)
        self.assertIn("recentConversations.find(conversation => conversation.id === run.metadata.conversation_id)", PROJECTS)
        self.assertIn("Open conversation", PROJECTS)
        self.assertIn("project-overview-row-summary", CSS)


    def test_agent_task_inspection_can_return_to_originating_conversation(self):
        self.assertIn("onOpenConversation?: (projectId: string, conversationId: string) => void", AGENT_WORKSPACES)
        self.assertIn("Open originating conversation", AGENT_WORKSPACES)
        self.assertIn("onOpenConversation(projectId, detail.metadata.conversation_id)", AGENT_WORKSPACES)
        self.assertIn("async function openOriginatingConversation(projectId: string, conversationId: string)", APP)
        self.assertIn("/workspaces?project_id=", APP)
        self.assertIn("assertConversationList(items, { projectId, workspaceId })", APP)
        self.assertIn("Promise.allSettled(workspaceIds.map", APP)
        self.assertIn("matches.length > 1", APP)
        self.assertIn("refusing to guess its owner", APP)
        self.assertIn("new Set(workspaceItems.map", APP)
        self.assertIn('include_archived: "true"', APP)
        self.assertIn("Wait for the current chat response to finish", APP)
        self.assertIn("onOpenConversation={openOriginatingConversation}", APP)


    def test_task_launcher_reports_specific_missing_prerequisites(self):
        self.assertIn("activeProjectWorkspaces.length === 0", AGENT_WORKSPACES)
        self.assertIn("configurations.length === 0", AGENT_WORKSPACES)
        self.assertIn("configuredProjectWorkspaces.length === 0", AGENT_WORKSPACES)
        self.assertIn("scopedWorkspaces.length === 0 && conversationWorkspaceId", AGENT_WORKSPACES)
        self.assertIn("No registered checkout is attached", AGENT_WORKSPACES)
        self.assertIn("not confirmed available", AGENT_WORKSPACES)
        self.assertIn("{readinessMessage ||", AGENT_WORKSPACES)


    def test_conversation_activity_auto_opens_for_approval_without_forcing_closed_state(self):
        self.assertIn('open={conversationRuns.some(run => Boolean(run.pending_approval)) || undefined}', APP)


    def test_collapsed_task_activity_summary_reports_active_state(self):
        self.assertIn("function conversationActivitySummary(runs: ConversationRun[])", APP)
        self.assertIn("Action needs approval", APP)
        self.assertIn("Tasks in progress", APP)
        self.assertIn("Recent task activity", APP)
        self.assertIn("const latestEvent = events.reduce", APP)
        self.assertIn("lifecycleEventSummary(latestEvent.payload)", APP)
        self.assertIn("conversationActivitySummary(conversationRuns)", APP)
        self.assertIn("Task activity unavailable", APP)


    def test_conversation_task_activity_is_inside_the_transcript(self):
        self.assertLess(APP.index('className="conversation-activity"'), APP.index("<div ref={endRef}/>"))
        self.assertIn('id="conversation-transcript"', APP)
        self.assertIn('aria-label="Conversation transcript"', APP)


    def test_conversation_task_review_surfaces_verification_outcomes_when_collapsed(self):
        self.assertIn("function taskReviewVerificationLabel(review: TaskWorkspaceReview)", AGENT_WORKSPACES)
        self.assertIn("verification not recorded", AGENT_WORKSPACES)
        self.assertIn("check outcomes unavailable", AGENT_WORKSPACES)
        self.assertIn("invalid_checks", AGENT_WORKSPACES)
        self.assertIn("denied_checks", AGENT_WORKSPACES)
        self.assertIn("timed_out_checks", AGENT_WORKSPACES)
        self.assertIn("Verification: ${passed} passed · ${failed} failed · ${otherIssues} other evidence flags · ${notRun} not run/unrecorded", AGENT_WORKSPACES)
        self.assertIn("taskReviewVerificationLabel(review)", AGENT_WORKSPACES)


    def test_task_review_exposes_read_only_recovery_filesystem_evidence(self):
        self.assertIn("function isTaskWorkspaceOperationStatusDetail", AGENT_WORKSPACES)
        self.assertIn("setOperationDetail(operation)", AGENT_WORKSPACES)
        self.assertIn('operationDetail.status === "recovery_required"', AGENT_WORKSPACES)
        self.assertIn('operationDetail.status === "completed" && !review', AGENT_WORKSPACES)
        self.assertIn("Workspace created; review evidence unavailable", AGENT_WORKSPACES)
        self.assertIn("operationDetail.recovery_guidance", AGENT_WORKSPACES)
        self.assertIn("operationDetail.filesystem.path_is_symlink", AGENT_WORKSPACES)
        self.assertIn("operationDetail.filesystem.path_is_directory", AGENT_WORKSPACES)
        self.assertIn("operationDetail.error_recorded", AGENT_WORKSPACES)
        self.assertIn("conversation-task-review-recovery", AGENT_WORKSPACES)
        self.assertIn(".conversation-task-review-recovery", CSS)


    def test_task_review_exposes_failed_workspace_destination_evidence(self):
        self.assertIn("function taskWorkspaceDestinationObservation", AGENT_WORKSPACES)
        self.assertIn('operationDetail.status === "failed"', AGENT_WORKSPACES)
        self.assertIn("Workspace creation failed; inspect destination before retrying", AGENT_WORKSPACES)
        self.assertIn("taskWorkspaceDestinationObservation(operationDetail)", AGENT_WORKSPACES)
        self.assertIn("operationDetail.error_recorded", AGENT_WORKSPACES)


    def test_task_review_summary_discloses_partial_verification_evidence(self):
        self.assertIn("verification_evidence_summary?.passed_checks ?? run.verification_summary?.passed", AGENT_WORKSPACES)
        self.assertIn("verification_evidence_summary?.failed_checks ?? run.verification_summary?.failed", AGENT_WORKSPACES)
        self.assertIn("unavailableRuns = evidence.filter", AGENT_WORKSPACES)
        self.assertIn("execution records without check summaries", AGENT_WORKSPACES)
        self.assertIn("Verification check outcomes were not recorded for this execution.", AGENT_WORKSPACES)


    def test_task_review_marks_previous_evidence_when_refresh_fails(self):
        self.assertIn("const [reviewRefreshFailed, setReviewRefreshFailed] = useState(false)", AGENT_WORKSPACES)
        self.assertIn("setReviewRefreshFailed(true)", AGENT_WORKSPACES)
        self.assertIn("setReviewRefreshFailed(false)", AGENT_WORKSPACES)
        self.assertIn("earlier snapshot", AGENT_WORKSPACES)
        self.assertIn("Showing previously loaded review evidence; the latest refresh failed.", AGENT_WORKSPACES)


    def test_task_review_polling_pauses_while_a_refresh_is_in_flight(self):
        self.assertIn('if (refreshing || review || operationStatus === "completed"', AGENT_WORKSPACES)
        self.assertIn("}, [refresh, review, operationStatus, refreshing]);", AGENT_WORKSPACES)


    def test_task_review_refresh_disables_duplicate_manual_requests(self):
        self.assertIn("const [refreshing, setRefreshing] = useState(false)", AGENT_WORKSPACES)
        self.assertIn("setRefreshing(true)", AGENT_WORKSPACES)
        self.assertIn("disabled={refreshing}", AGENT_WORKSPACES)
        self.assertIn('{refreshing ? "Refreshing…" : "Refresh review"}', AGENT_WORKSPACES)


    def test_task_review_empty_file_state_requires_no_omitted_paths(self):
        self.assertIn("review.changed_files.length === 0 && review.changed_files_omitted === 0", AGENT_WORKSPACES)


    def test_task_review_discloses_client_collapsed_changed_files(self):
        self.assertIn("review.changed_files.length > 12", AGENT_WORKSPACES)
        self.assertIn("Show {review.changed_files.length - 12} more changed files", AGENT_WORKSPACES)
        self.assertIn("aria-label=\"Additional changed files\"", AGENT_WORKSPACES)
        self.assertIn("review.changed_files_omitted > 0", AGENT_WORKSPACES)


    def test_task_review_evidence_groups_have_accessible_list_semantics(self):
        self.assertIn('role="list" aria-label="Changed files"', AGENT_WORKSPACES)
        self.assertIn('role="listitem"><span>{file.status}', AGENT_WORKSPACES)
        self.assertIn('role="list" aria-label="Recorded file writes"', AGENT_WORKSPACES)
        self.assertIn('aria-label={"Verification evidence for " + run.kind}', AGENT_WORKSPACES)
        self.assertIn('role="list" aria-label="Command executions"', AGENT_WORKSPACES)
        self.assertIn('role="list" aria-label="Execution artifacts"', AGENT_WORKSPACES)


    def test_agent_plan_and_execution_details_preserve_exact_argv(self):
        self.assertIn("JSON.stringify(command)", AGENT_WORKSPACES)
        self.assertIn("JSON.stringify(check.command)", AGENT_WORKSPACES)
        self.assertIn("JSON.stringify(execution.argv)", AGENT_WORKSPACES)
        self.assertNotIn('command.join(" ")', AGENT_WORKSPACES)
        self.assertNotIn('check.command.join(" ")', AGENT_WORKSPACES)
        self.assertNotIn('execution.argv.join(" ")', AGENT_WORKSPACES)


    def test_execution_evidence_preserves_exact_argv_boundaries(self):
        self.assertIn("JSON.stringify(execution.argv)", AGENT_WORKSPACES)
        self.assertNotIn('execution.argv.join(" ")', AGENT_WORKSPACES)
        self.assertIn("JSON.stringify(item.argv)", AGENT_WORKSPACES)


    def test_task_review_details_remain_readable_and_responsive(self):
        self.assertIn(".conversation-task-review>summary", CSS)
        self.assertIn("font-size:11px;line-height:1.5", CSS)
        self.assertIn(".conversation-task-review summary:focus-visible", CSS)
        self.assertIn("@media(max-width:620px){\n  .conversation-task-review-toolbar", CSS)
        self.assertIn(".conversation-task-review-toolbar .quiet-button{width:100%;min-height:38px}", CSS)


    def test_task_file_navigation_confirms_before_discarding_unsaved_edits(self):
        self.assertIn("function confirmTaskFileNavigation(): boolean", AGENT_WORKSPACES)
        self.assertIn('window.confirm("Discard unsaved edits to " + taskFileContent.path + " and continue?")', AGENT_WORKSPACES)
        self.assertIn("function navigateTaskFileDirectory(operationId: string, path = \"\")", AGENT_WORKSPACES)
        self.assertIn("function inspectTaskFile(operationId: string, path: string)", AGENT_WORKSPACES)
        self.assertIn("if (!confirmTaskFileNavigation()) return;", AGENT_WORKSPACES)
        self.assertIn("disabled={taskFileBusy||taskFileSaving}", AGENT_WORKSPACES)
        self.assertIn("disabled={taskFileSaving||taskFileBusy||!newTaskFilePath.trim()}", AGENT_WORKSPACES)
        self.assertIn("disabled={taskFileSaving||taskFileBusy} placeholder=", AGENT_WORKSPACES)
        self.assertIn("if(!confirmTaskFileNavigation())return;void loadTaskFiles", AGENT_WORKSPACES)
        self.assertIn("navigateTaskFileDirectory(String(detail.metadata.task_workspace_operation_id),item.path)", AGENT_WORKSPACES)
        self.assertIn("inspectTaskFile(String(detail.metadata.task_workspace_operation_id),item.path)", AGENT_WORKSPACES)


    def test_task_file_write_busy_state_is_scoped_to_the_active_request(self):
        self.assertIn("const taskFileWriteGeneration = useRef(0)", AGENT_WORKSPACES)
        self.assertIn("taskFileWriteGeneration.current += 1", AGENT_WORKSPACES)
        self.assertEqual(AGENT_WORKSPACES.count("if (taskFileWriteGeneration.current === writeToken) setTaskFileSaving(false)"), 2)
        self.assertGreaterEqual(AGENT_WORKSPACES.count("const writeToken = ++taskFileWriteGeneration.current"), 2)
        self.assertLess(AGENT_WORKSPACES.index("if (!path || taskFileSaving) return;"), AGENT_WORKSPACES.index("const writeToken = ++taskFileWriteGeneration.current"))
        self.assertLess(AGENT_WORKSPACES.index("if (!taskFileContent || taskFileContent.operation_id !== operationId || taskFileSaving) return;"), AGENT_WORKSPACES.index("const writeToken = ++taskFileWriteGeneration.current", AGENT_WORKSPACES.index("async function saveTaskFile")))


    def test_task_file_editor_refuses_to_save_truncated_previews(self):
        self.assertIn("typeof value.truncated !== \"boolean\"", AGENT_WORKSPACES)
        self.assertIn("const contentBytes = new TextEncoder().encode(value.content).length", AGENT_WORKSPACES)
        self.assertIn("contentBytes < (value.size_bytes as number)", AGENT_WORKSPACES)
        self.assertIn("contentBytes === value.size_bytes", AGENT_WORKSPACES)
        self.assertIn("if (taskFileContent.truncated)", AGENT_WORKSPACES)
        self.assertIn("Saving a partial preview could destroy content", AGENT_WORKSPACES)
        self.assertIn("taskFileContent.truncated&&<p className=\"failed-note\" role=\"alert\">", AGENT_WORKSPACES)
        self.assertIn("readOnly={taskFileContent.truncated}", AGENT_WORKSPACES)
        self.assertIn("disabled={taskFileSaving}", AGENT_WORKSPACES)
        self.assertIn("disabled={taskFileContent.truncated||taskFileSaving", AGENT_WORKSPACES)


    def test_task_review_polling_stops_after_terminal_workspace_state(self):
        self.assertIn('if (refreshing || review || operationStatus === "completed" || operationStatus === "failed" || operationStatus === "recovery_required") return;', AGENT_WORKSPACES)
        self.assertIn('"Review artifact unavailable"', AGENT_WORKSPACES)
        self.assertIn('"Refresh review"', AGENT_WORKSPACES)


    def test_agent_task_inspection_uses_human_readable_lifecycle_labels(self):
        self.assertIn("function taskStatusLabel(status: string)", AGENT_WORKSPACES)
        self.assertIn('case "awaiting_approval": return "Waiting for approval"', AGENT_WORKSPACES)
        self.assertIn('case "cancel_requested": return "Cancellation requested"', AGENT_WORKSPACES)
        self.assertIn("aria-label={`Task status: ${taskStatusLabel(detail.background_task?.status || detail.status)}`}", AGENT_WORKSPACES)
        self.assertIn("taskStatusLabel(run.status)", AGENT_WORKSPACES)


    def test_conversation_task_statuses_use_human_readable_labels(self):
        self.assertIn("function taskStatusLabel(status: string)", APP)
        self.assertIn('case "awaiting_approval": return "Waiting for approval"', APP)
        self.assertIn('case "cancel_requested": return "Cancellation requested"', APP)
        self.assertIn("taskStatusLabel(run.background_task?.status || run.status)", APP)

    def test_intermediate_width_shell_uses_compact_rail_and_keeps_scope_selectors(self):
        self.assertIn("@media(min-width:621px) and (max-width:850px){", CSS)
        self.assertIn(".sidebar{width:68px;padding:20px 10px 12px;align-items:center}", CSS)
        self.assertIn(".mobile-scope-controls{display:flex;align-items:center;justify-content:flex-end", CSS)
        self.assertIn(".mobile-scope-controls select{height:30px;min-width:0", CSS)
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


    def test_conversation_task_status_transitions_are_announced_without_repeating_unchanged_polling(self):
        self.assertIn("taskStatusSnapshotRef", APP)
        self.assertIn("previousStatus !== undefined && previousStatus !== currentStatus", APP)
        self.assertIn('role="status" aria-live="polite" aria-atomic="true">{taskStatusAnnouncement}', APP)
        self.assertIn(".sr-only{", CSS)
        self.assertIn("clip:rect(0,0,0,0)", CSS)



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

    def test_sidebar_groups_capabilities_separately_from_system_views(self):
        self.assertIn('<div className="nav-label">CAPABILITIES</div>', APP)
        self.assertIn('<div className="nav-label">SYSTEM</div>', APP)
        self.assertLess(APP.index('<div className="nav-label">CAPABILITIES</div>'), APP.index('title="Agents"'))
        self.assertLess(APP.index('title="Memory"'), APP.index('<div className="nav-label">SYSTEM</div>'))
        self.assertLess(APP.index('<div className="nav-label">SYSTEM</div>'), APP.index('title="Hardware"'))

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

    def test_backend_installations_are_listed_as_verified_managed_inventory(self):
        self.assertIn('@router.get("/api/v1/hardware/backend-installations")', BACKEND_INSTALL_API)
        self.assertIn("WHERE status='completed' ORDER BY updated_at DESC LIMIT 100", BACKEND_INSTALL_API)
        self.assertIn('api<{items:InstalledBackend[]}>("/hardware/backend-installations")', AGENT_WORKSPACES)
        self.assertIn("Installed Evo-managed backends", AGENT_WORKSPACES)
        self.assertIn("Listing a backend does not execute or activate it.", AGENT_WORKSPACES)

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
        self.assertIn('job.status!=="installing"', AGENT_WORKSPACES)
        self.assertIn('/hardware/backend-installations/"+encodeURIComponent(job.id)', AGENT_WORKSPACES)
        self.assertIn('def backend_install_cancel(job_id: str):', BACKEND_INSTALL_API)
        self.assertIn('progress_bytes', BACKEND_INSTALL_API)
        self.assertIn('promotion_marker_sha256', BACKEND_INSTALL_API)
        self.assertIn('Request cancellation', AGENT_WORKSPACES)
        self.assertIn('job.current_stage', AGENT_WORKSPACES)
        self.assertIn('<progress', AGENT_WORKSPACES)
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

    def test_model_library_is_the_primary_model_workflow(self):
        self.assertIn('function ModelAcquisitionPanel()', AGENT_WORKSPACES)
        self.assertIn('"/hardware/model-catalog?search="', AGENT_WORKSPACES)
        self.assertIn('"/hardware/model-discovery?repository="', AGENT_WORKSPACES)
        self.assertIn('className="model-library-card', AGENT_WORKSPACES)
        self.assertIn('className="model-library-variant', AGENT_WORKSPACES)
        self.assertIn('const [search,setSearch]=useState("");', AGENT_WORKSPACES)
        self.assertIn('useEffect(()=>{void searchModels("");},[]);', AGENT_WORKSPACES)
        self.assertIn('EVO-SELECTED VERSION', AGENT_WORKSPACES)
        self.assertIn('Alternative versions', AGENT_WORKSPACES)
        self.assertIn('Evo prepares the deployment automatically when you choose a model.', AGENT_WORKSPACES)
        self.assertIn('await createDeploymentPreview(repository,preferred.quantization,result)', AGENT_WORKSPACES)
        self.assertIn('Advanced storage and source details', AGENT_WORKSPACES)
        self.assertIn('Model library', AGENT_WORKSPACES)
        self.assertIn('model-library-layout', CSS)

    def test_model_deployment_approval_covers_model_backend_and_bounded_probe(self):
        self.assertIn('"/hardware/model-acquisitions/preview"', AGENT_WORKSPACES)
        self.assertIn('"/hardware/backend-installations/recommended-preview"', AGENT_WORKSPACES)
        self.assertIn('Approve the complete model deployment?', AGENT_WORKSPACES)
        self.assertIn('run bounded --version/--help checks', AGENT_WORKSPACES)
        self.assertIn('"/hardware/backend-installations/"+encodeURIComponent(backendJob.id)+"/approve"', AGENT_WORKSPACES)
        self.assertIn('"/hardware/backend-installations/"+encodeURIComponent(backendJob.id)+"/capability-probe"', AGENT_WORKSPACES)
        self.assertIn('Approve the complete model deployment?', AGENT_WORKSPACES)
        self.assertIn('launch it in an isolated local process', AGENT_WORKSPACES)
        self.assertIn('bounded --version/--help checks', AGENT_WORKSPACES)
        self.assertIn('No launch arguments or memory settings are required from you.', AGENT_WORKSPACES)
        self.assertIn('resumeApprovedDeployment', AGENT_WORKSPACES)
        self.assertIn('Resume approved deployment', AGENT_WORKSPACES)


    def test_approved_model_deployment_can_resume_after_page_reload(self):
        self.assertIn('evo4.pending-model-deployment.v1', AGENT_WORKSPACES)
        self.assertIn('window.localStorage.setItem(pendingDeploymentStorageKey', AGENT_WORKSPACES)
        self.assertIn('window.localStorage.getItem(pendingDeploymentStorageKey)', AGENT_WORKSPACES)
        self.assertIn('api<ModelAcquisitionJob>("/hardware/model-acquisitions/"+encodeURIComponent(pending.modelJobId))', AGENT_WORKSPACES)
        self.assertIn('api<BackendInstallJob>("/hardware/backend-installations/"+encodeURIComponent(pending.backendJobId))', AGENT_WORKSPACES)
        self.assertIn('resumeApprovedDeployment(modelState,backendState)', AGENT_WORKSPACES)
        self.assertIn('activeState.proposal_id===pending.proposalId', AGENT_WORKSPACES)



    def test_reload_does_not_duplicate_an_in_progress_or_failed_model_launch(self):
        self.assertIn('"/hardware/model-deployments/proposals/"+encodeURIComponent(pending.proposalId)', AGENT_WORKSPACES)
        self.assertIn('setPendingLaunchProposal(pending.proposalId)', AGENT_WORKSPACES)
        self.assertIn('if(launchState.status==="launching")', AGENT_WORKSPACES)
        self.assertIn('if(launchState.status==="running_not_activated")', AGENT_WORKSPACES)
        self.assertIn('if(launchState.status==="recovery_required")', AGENT_WORKSPACES)
        self.assertIn('if(state.status==="running")', AGENT_WORKSPACES)


    def test_backend_and_runtime_configuration_are_secondary_advanced_workspaces(self):
        self.assertIn('<details className="model-advanced-workspaces">', AGENT_WORKSPACES)
        self.assertIn('Backend management', AGENT_WORKSPACES)
        self.assertIn('Runtime diagnostics', AGENT_WORKSPACES)
        self.assertNotIn('<nav className="model-workflow-nav"', AGENT_WORKSPACES)
        self.assertIn('.model-advanced-workspaces>summary', CSS)

if __name__ == "__main__":
    unittest.main()
