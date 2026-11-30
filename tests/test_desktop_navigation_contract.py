import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "desktop" / "src" / "App.tsx").read_text(encoding="utf-8")
API = (ROOT / "src" / "evo_core" / "api.py").read_text(encoding="utf-8")
PROJECTS = (ROOT / "desktop" / "src" / "ProjectsWorkspace.tsx").read_text(encoding="utf-8")
CONFIGURATIONS = (ROOT / "desktop" / "src" / "ConfigurationsWorkspace.tsx").read_text(encoding="utf-8")
WORKSPACES = (ROOT / "desktop" / "src" / "WorkspaceRegistryWorkspace.tsx").read_text(encoding="utf-8")
STORE = (ROOT / "src" / "evo_core" / "store.py").read_text(encoding="utf-8")
CSS = (ROOT / "desktop" / "src" / "style.css").read_text(encoding="utf-8")


class DesktopNavigationContractTests(unittest.TestCase):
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
        self.assertIn('params.set("offset", String(messages.length))', APP)
        self.assertIn('Load earlier messages', APP)
        self.assertIn('setMessages(current => [...rows, ...current])', APP)
        self.assertIn('preserveTranscriptPositionRef.current = true', APP)
        self.assertIn('setHasMoreMessages(rows.length === 100)', APP)
        self.assertIn('setLoadingOlderMessages(false)', APP)
        self.assertIn('if (preserveTranscriptPositionRef.current)', APP)

    def test_conversation_history_supports_incremental_pagination(self):
        self.assertIn('offset: int = 0', API)
        self.assertIn('offset=min(max(offset, 0), 1000000)', API)
        self.assertIn('max(0, int(offset))', STORE)
        self.assertIn('offset: String(conversationListOffset)', APP)
        self.assertIn('setConversationListOffset(current => current + items.length)', APP)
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
        self.assertGreaterEqual(APP.count("assertMessageList(rows);"), 3)
        self.assertIn('}), { projectId: scopeProjectId, workspaceId: scopeWorkspaceId });', APP)
        self.assertIn('}), { projectId, workspaceId: null });', APP)
        self.assertIn("function assertConversationList(value: unknown, scope: ConversationScope)", APP)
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
        self.assertIn("assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId });", APP[refresh_start:refresh_end])
        more_end = APP.index("const openConversation = useCallback", refresh_end)
        self.assertIn("assertConversationList(items, { projectId: scopeProjectId, workspaceId: scopeWorkspaceId });", APP[refresh_end:more_end])
        project_start = APP.index("async function startProjectConversation")
        project_end = APP.index("function openProjectRun", project_start)
        self.assertIn("assertConversationList(items, { projectId, workspaceId: null });", APP[project_start:project_end])
        open_start = APP.index("async function openProjectConversation")
        open_end = APP.index("const healthInFlight", open_start)
        self.assertIn("assertConversationList(items, { projectId, workspaceId });", APP[open_start:open_end])

    def test_conversation_history_and_pagination_status_are_accessible(self):
        self.assertIn('role="region" aria-label={showArchived ? "Archived conversations" : "Conversation history"}', APP)
        self.assertIn('aria-busy={loadingConversations || loadingMoreConversations}', APP)
        self.assertIn('className="history-load-more" onClick={() => void loadMoreConversations()} disabled={loadingMoreConversations} aria-live="polite"', APP)
        self.assertIn('className="history-load-more transcript-load-older" onClick={() => void loadOlderMessages()} disabled={loadingOlderMessages} aria-live="polite"', APP)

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
        self.assertIn('title="Rename" onClick={() => openConversationDialog("rename", conversation)}>✎</button>', APP)
        self.assertIn('aria-label={`Delete ${conversation.title}`} title="Delete"', APP)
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
        self.assertIn('search.trim() ? 180 : 0', APP)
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
        self.assertIn('pageParams.set("offset", String(offset))', APP)
        self.assertIn('if (page.length < 500) break', APP)
        self.assertIn('offset >= 1_000_000', APP)
        self.assertIn('new Blob([markdown], { type: "text/markdown;charset=utf-8" })', APP)
        self.assertIn('link.download = `${filename}.md`', APP)
        self.assertIn('activeRef.current === conversationId', APP)
        self.assertIn('setExportingConversation(false)', APP)
        self.assertIn('if (!text || busy || creatingConversation || exportingConversation) return;', APP)
        self.assertIn('disabled={exportingConversation || busy}', APP)
        self.assertIn('aria-busy={exportingConversation}', APP)
        self.assertIn('const conversationScope = activeConversationScopeRef.current', APP)
        self.assertIn('const params = scopeParamsFor(conversationScope)', APP)
        self.assertIn('if (offset >= 1_000_000)', APP)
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
        optimistic_index = send.index('setMessages(previous => [...previous, { role: "user", content: text }')
        self.assertLess(request_index, accepted_index)
        self.assertLess(accepted_index, clear_index)
        self.assertLess(clear_index, optimistic_index)
        self.assertIn("Keep the persisted composer draft until the API accepts the turn.", send)
        self.assertIn("persistDrafts(draftsByKeyRef.current)", send)
        self.assertIn('draftStorageKey = `conversation:${conversationId}`', send)
        self.assertIn('delete draftsByKeyRef.current[`scope:${scopeKey}`]', send)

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
        self.assertIn('Configuration status update returned an unexpected identity, version, or immutable configuration snapshot.', CONFIGURATIONS)
        self.assertIn('updated.version !== selected.version + 1', WORKSPACES)
        self.assertIn('updated.configuration_revision_id !== selected.configuration_revision_id', WORKSPACES)
        self.assertIn('updated.created_at !== selected.created_at', WORKSPACES)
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
        self.assertIn('Project creation returned mismatched project identity or fields.', PROJECTS)
        self.assertIn('Project update returned an unexpected project identity, status, or name.', PROJECTS)
        self.assertIn('updated.version !== selected.version + 1', PROJECTS)
        self.assertIn('updated.git_remote !== selected.git_remote', PROJECTS)
        self.assertIn('Project status update returned an unexpected identity, version, or immutable project snapshot.', PROJECTS)
        self.assertIn('updated.version !== selectedCheckout.version + 1', PROJECTS)
        self.assertIn('updated.branch_or_ref !== nullable(checkoutBranch)', PROJECTS)
        self.assertIn('updated.last_known_commit !== nullable(checkoutCommit)', PROJECTS)
        self.assertIn('Checkout update returned an unexpected identity, version, or metadata snapshot.', PROJECTS)
        self.assertIn('updated.version !== checkout.version + 1', PROJECTS)
        self.assertIn('updated.availability_status !== checkout.availability_status', PROJECTS)
        self.assertIn('Availability refresh returned an unexpected checkout identity, version, or state transition.', PROJECTS)
        self.assertIn('Checkout registration returned a different project or missing checkout identity.', PROJECTS)
        self.assertIn('Checkout update returned an unexpected identity, version, or metadata snapshot.', PROJECTS)
        self.assertIn('Availability refresh returned a different checkout, project, or canonical path.', PROJECTS)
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
        self.assertIn('type ProjectWorkspace = { workspace_id: string; name: string; status: "active" | "archived"; project_id: string }', PROJECTS)
        self.assertIn("function isProjectConversation(value: unknown): value is ProjectConversation", PROJECTS)
        conversation_guard_start = PROJECTS.index("function isProjectConversation")
        conversation_guard_end = PROJECTS.index("function isProjectRun", conversation_guard_start)
        self.assertIn("isTimestamp(value.created_at) && isTimestamp(value.updated_at)", PROJECTS[conversation_guard_start:conversation_guard_end])
        self.assertIn("function isProjectRun(value: unknown): value is ProjectRun", PROJECTS)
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
        self.assertIn("previous.metadata.request !== run.metadata.request", PROJECTS)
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

if __name__ == "__main__":
    unittest.main()
