import ArtifactsPanel from '@/components/artifacts/ArtifactsPanel'
import WorkspacePanel from '@/components/workspace/WorkspacePanel'
import ChatArea from '@/components/chat/ChatArea'
import '@/components/chat/workbenchChatI18n'
import ThreadSelector from '@/components/workbench/ThreadSelector'
import { Button } from '@/components/ui/button'
import { useArtifacts } from '@/hooks/useArtifacts'
import { useAuth } from '@/hooks/useAuth'
import { useThread, useThreads } from '@/hooks/useThreads'
import { useWorkbenchClientSettings } from '@/hooks/useWorkbenchClientSettings'
import {
  getWorkbenchModelProfileOverride,
  setWorkbenchModelProfileOverride,
} from '@/lib/workbenchClientSettings'
import { useAgentThinkingEffortControl } from '@/hooks/useAgentThinkingEffortControl'
import { resolveThreadLoadError } from '@/hooks/useChatHistory'
import { useWorkbenchChat } from '@/hooks/useWorkbenchChat'
import { useWorkbenchDraftThread } from '@/hooks/useWorkbenchDraftThread'
import { useTranslation } from 'react-i18next'
import i18n from '@/i18n/config'
import { useNotification } from '@/hooks/useNotification'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAgents } from '@/hooks/useAgents'
import { SYSTEM_AGENT_ONE_ID } from '@/lib/agentsApi'
import { agentImageAttachmentWarning } from '@/lib/chatMediaApi'
import { FolderOpen, PanelRight } from 'lucide-react'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    workbench: {
      createThreadFailed: 'Failed to create chat thread. Please try again.',
      streamDisconnected: 'Connection lost while the agent was working. Waiting for the response…',
      streamFailed: 'The agent could not finish this turn. Please try again.',
      threadBusy:
        'The previous turn is still finishing on the server. Wait a moment, then send again.',
      authRequired: 'Your session expired. Sign in again and retry.',
      openArtifacts: 'Open artifacts',
      openWorkspace: 'Workspace files',
      artifactReady: 'New artifact ready',
      viewArtifact: 'View',
      untitledThread: 'Conversation',
      selectAgent: 'Agent',
    },
  },
  true,
  true
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    workbench: {
      createThreadFailed: '创建对话失败，请重试。',
      streamDisconnected: '连接中断，智能体仍在后台处理，正在等待回复…',
      streamFailed: '智能体未能完成本轮对话，请重试。',
      threadBusy: '上一轮仍在服务器上收尾，请稍候再发送。',
      authRequired: '登录已过期，请重新登录后再试。',
      openArtifacts: '打开产物',
      openWorkspace: '工作区文件',
      artifactReady: '新产物已就绪',
      viewArtifact: '查看',
      untitledThread: '对话',
      selectAgent: '智能体',
    },
  },
  true,
  true
)

type WorkbenchRightPanel = 'closed' | 'artifacts' | 'workspace'

export default function WorkbenchPage() {
  const { t } = useTranslation()
  const { user } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { threadId: threadIdParam } = useParams<{ threadId?: string }>()
  const { data: agents = [], isSuccess: agentsLoaded, isError: agentsFailed } = useAgents()
  const { settings, updateSettings } = useWorkbenchClientSettings()
  const [selectedAgentId, setSelectedAgentId] = useState<number>(
    Number(searchParams.get('agent')) || settings.lastAgentId || SYSTEM_AGENT_ONE_ID
  )
  const [rightPanel, setRightPanel] = useState<WorkbenchRightPanel>('closed')
  const [departedThreadId, setDepartedThreadId] = useState<string | null>(null)
  const initialMessageSentRef = useRef(false)
  const rightPanelRef = useRef<WorkbenchRightPanel>('closed')
  const artifactsPanelDismissedForThreadRef = useRef(false)
  const { showInfoWithAction } = useNotification()
  const isDeepLinkThread = Boolean(threadIdParam) && threadIdParam !== departedThreadId
  const currentThreadId = isDeepLinkThread ? (threadIdParam ?? null) : null
  const {
    data: routeThread,
    isFetched: routeThreadFetched,
    error: routeThreadQueryError,
  } = useThread(threadIdParam, isDeepLinkThread)

  const routeThreadLoadError = useMemo(() => {
    if (!isDeepLinkThread || !routeThreadFetched || routeThread) {
      return null
    }
    return resolveThreadLoadError(routeThreadQueryError)
  }, [isDeepLinkThread, routeThread, routeThreadFetched, routeThreadQueryError])

  const routeThreadResolving = isDeepLinkThread && !routeThreadFetched

  const accessibleAgentIds = useMemo(() => new Set(agents.map((agent) => agent.id)), [agents])
  const fallbackAgentId = useMemo(() => {
    if (accessibleAgentIds.has(settings.lastAgentId)) {
      return settings.lastAgentId
    }
    return agents[0]?.id ?? SYSTEM_AGENT_ONE_ID
  }, [accessibleAgentIds, agents, settings.lastAgentId])
  const {
    threads,
    isLoading: threadsLoading,
    isFetched: threadsFetched,
    createThread,
    deleteThread,
    updateThreadTitle,
  } = useThreads()

  const agentId = selectedAgentId
  const { draftKey, ensureThread, isCurrentDraft, hasClaimedDraftThread } = useWorkbenchDraftThread(
    {
      agentId,
      threadId: currentThreadId,
      locationKey: location.key,
      createThread,
    }
  )
  const agentOptions = useMemo(
    () =>
      agents.length > 0
        ? agents
        : [{ id: SYSTEM_AGENT_ONE_ID, name: 'Agent One', example_questions: [] as string[] }],
    [agents]
  )
  const {
    artifacts,
    selectedArtifact,
    artifactsPanelWidth,
    loading: artifactsLoading,
    reloadArtifacts,
    selectArtifact,
    clearSelection,
    updatePanelWidth,
    restoreSelectionFromStorage,
  } = useArtifacts(currentThreadId)

  useEffect(() => {
    rightPanelRef.current = rightPanel
  }, [rightPanel])

  useEffect(() => {
    artifactsPanelDismissedForThreadRef.current = false
    setRightPanel('closed')
  }, [currentThreadId])

  const setArtifactsPanelVisibleFromChat = useCallback((visible: boolean) => {
    if (visible) {
      artifactsPanelDismissedForThreadRef.current = false
      setRightPanel('artifacts')
    } else {
      setRightPanel('closed')
    }
  }, [])

  const handleOpenArtifactsPanel = useCallback(() => {
    artifactsPanelDismissedForThreadRef.current = false
    setRightPanel('artifacts')
    restoreSelectionFromStorage()
  }, [restoreSelectionFromStorage])

  const handleCollapseArtifactsPanel = useCallback(() => {
    artifactsPanelDismissedForThreadRef.current = true
    setRightPanel('closed')
  }, [])

  const handleOpenWorkspacePanel = useCallback(() => {
    setRightPanel('workspace')
  }, [])

  const handleCollapseWorkspacePanel = useCallback(() => {
    setRightPanel('closed')
  }, [])

  const chatHistoryEnabled =
    Boolean(currentThreadId) && (!isDeepLinkThread || (routeThreadFetched && Boolean(routeThread)))

  const modelProfileOverride = useMemo(
    () => getWorkbenchModelProfileOverride(settings, selectedAgentId),
    [settings, selectedAgentId]
  )

  const {
    thinkingEffortControlEnabled,
    thinkingEffortOptions,
    defaultThinkingEffortValue,
    agentModelId,
    agentProfileName,
    agentModelProfileId,
    effectiveModelProfileId,
    modelOptions,
  } = useAgentThinkingEffortControl(selectedAgentId, modelProfileOverride)

  const selectedModelProfileId = modelProfileOverride ?? effectiveModelProfileId ?? null

  const handleModelProfileChange = useCallback(
    (profileId: number) => {
      const clearOverride =
        (agentModelProfileId != null && profileId === agentModelProfileId) ||
        (agentModelProfileId == null &&
          effectiveModelProfileId != null &&
          profileId === effectiveModelProfileId)
      const next = setWorkbenchModelProfileOverride(
        settings,
        selectedAgentId,
        clearOverride ? undefined : profileId
      )
      updateSettings({
        modelProfileIdByAgent: next.modelProfileIdByAgent,
        thinkingEffort: '',
      })
    },
    [agentModelProfileId, effectiveModelProfileId, selectedAgentId, settings, updateSettings]
  )

  const {
    displayMessages,
    historyLoading,
    threadLoadError,
    hasMore,
    isLoadingMore,
    handleLoadMore,
    showWorkingIndicator,
    isStreaming,
    streamingContent,
    streamingToolCalls,
    handleSendMessage,
    handleHitlApprovedContinue,
    handleHitlRejected,
    handleStopGeneration,
  } = useWorkbenchChat({
    agentId,
    threadId: currentThreadId,
    historyEnabled: chatHistoryEnabled,
    ensureThread,
    isCurrentDraft,
    navigate,
    updateThreadTitle,
    reloadArtifacts,
    selectArtifact,
    setArtifactsPanelVisible: setArtifactsPanelVisibleFromChat,
    artifactsAutoOpen: settings.artifactsAutoOpen,
    thinkingEffort: settings.thinkingEffort,
    modelProfileId: modelProfileOverride,
    isArtifactsPanelDismissedForThread: () => artifactsPanelDismissedForThreadRef.current,
    isArtifactsPanelVisible: () => rightPanelRef.current === 'artifacts',
    onNewArtifactsWhilePanelClosed: (newArtifacts) => {
      const primary = newArtifacts[0]
      if (!primary) return
      showInfoWithAction(t('workbench.artifactReady'), t('workbench.viewArtifact'), () => {
        artifactsPanelDismissedForThreadRef.current = false
        setRightPanel('artifacts')
        selectArtifact(primary)
      })
    },
  })

  const queryAgentId = Number(searchParams.get('agent'))
  const hasQueryAgent = Boolean(searchParams.get('agent')) && Number.isFinite(queryAgentId)
  const accessibleThreads = useMemo(() => {
    const allowed = agentsLoaded && !agentsFailed ? accessibleAgentIds : null
    return [...threads]
      .filter((thread) => allowed == null || allowed.has(thread.agentId))
      .sort((a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime())
  }, [accessibleAgentIds, agentsFailed, agentsLoaded, threads])
  const sortedThreads = useMemo(
    () => accessibleThreads.filter((thread) => thread.agentId === selectedAgentId),
    [accessibleThreads, selectedAgentId]
  )
  const latestThread = accessibleThreads[0] || null
  const currentThread = sortedThreads.find((thread) => thread.id === currentThreadId) || null
  const selectedAgent = agents.find((agent) => agent.id === selectedAgentId)
  const imageWarning = useMemo(() => agentImageAttachmentWarning(selectedAgent), [selectedAgent])
  const chatMediaAccept = selectedAgent?.chat_media_accept ?? ''
  const chatMediaUploadEnabled = Boolean(selectedAgent?.chat_media_enabled && chatMediaAccept)

  useEffect(() => {
    if (!defaultThinkingEffortValue) {
      return
    }
    const allowed = new Set(thinkingEffortOptions.map((option) => option.value))
    const current = settings.thinkingEffort
    if (!current || !allowed.has(current)) {
      updateSettings({ thinkingEffort: defaultThinkingEffortValue })
    }
  }, [defaultThinkingEffortValue, settings.thinkingEffort, thinkingEffortOptions, updateSettings])
  const agentAccessRevoked =
    agentsLoaded &&
    !agentsFailed &&
    selectedAgentId > 0 &&
    !agents.some((agent) => agent.id === selectedAgentId)
  const sessionTitle = currentThread?.title || t('workbench.untitledThread')
  const isRightPanelOpen = rightPanel !== 'closed'
  const showArtifactsPanel = rightPanel === 'artifacts' && artifacts.length > 0
  const showWorkspacePanel = rightPanel === 'workspace'
  const displayThreadLoadError = routeThreadLoadError ?? threadLoadError
  const displayHistoryLoading = (historyLoading || routeThreadResolving) && !displayThreadLoadError

  useEffect(() => {
    if (departedThreadId && threadIdParam !== departedThreadId) {
      setDepartedThreadId(null)
    }
  }, [departedThreadId, threadIdParam])

  useEffect(() => {
    if (!agentsLoaded || agentsFailed) {
      return
    }
    if (hasQueryAgent) {
      if (!accessibleAgentIds.has(queryAgentId)) {
        setSelectedAgentId(fallbackAgentId)
        updateSettings({ lastAgentId: fallbackAgentId })
        navigate('/workbench', { replace: true })
        return
      }
      if (queryAgentId !== selectedAgentId) {
        setSelectedAgentId(queryAgentId)
        updateSettings({ lastAgentId: queryAgentId })
      }
      return
    }
    if (threadIdParam) {
      if (threadIdParam === departedThreadId) {
        return
      }
      if (!routeThreadFetched) {
        return
      }
      if (!routeThread) {
        return
      }
      if (routeThread.agent_id !== selectedAgentId) {
        setSelectedAgentId(routeThread.agent_id)
        updateSettings({ lastAgentId: routeThread.agent_id })
      }
      return
    }
    if (!accessibleAgentIds.has(selectedAgentId)) {
      setSelectedAgentId(fallbackAgentId)
      updateSettings({ lastAgentId: fallbackAgentId })
    }
  }, [
    accessibleAgentIds,
    agentsFailed,
    agentsLoaded,
    departedThreadId,
    fallbackAgentId,
    hasQueryAgent,
    navigate,
    queryAgentId,
    routeThread,
    routeThreadFetched,
    selectedAgentId,
    threadIdParam,
    updateSettings,
  ])

  useEffect(() => {
    if (threadIdParam || threadsLoading || !threadsFetched || hasClaimedDraftThread()) {
      return
    }
    if (!agentsLoaded && !agentsFailed) {
      return
    }
    if (hasQueryAgent) {
      const latestForAgent = sortedThreads[0]
      if (latestForAgent) {
        navigate(`/workbench/${latestForAgent.id}`, { replace: true })
      }
      return
    }
    if (latestThread) {
      navigate(`/workbench/${latestThread.id}`, { replace: true })
    }
  }, [
    agentsFailed,
    agentsLoaded,
    hasQueryAgent,
    hasClaimedDraftThread,
    latestThread,
    navigate,
    sortedThreads,
    threadIdParam,
    threadsFetched,
    threadsLoading,
  ])

  useEffect(() => {
    const state = location.state as { initialMessage?: string } | null
    if (
      state?.initialMessage &&
      threadIdParam &&
      !displayThreadLoadError &&
      !initialMessageSentRef.current &&
      user
    ) {
      initialMessageSentRef.current = true
      window.history.replaceState({}, document.title)
      void handleSendMessage(state.initialMessage, [])
    }
  }, [displayThreadLoadError, location.state, threadIdParam, user, handleSendMessage])

  const handleNewThread = useCallback(async () => {
    try {
      const newThread = await createThread({ agentId: selectedAgentId })
      updateSettings({ lastAgentId: selectedAgentId })
      navigate(`/workbench/${newThread.id}`)
    } catch (error) {
      console.error('Failed to create thread:', error)
    }
  }, [createThread, navigate, selectedAgentId, updateSettings])

  const handleThreadSelect = useCallback(
    (threadId: string) => {
      navigate(`/workbench/${threadId}`)
    },
    [navigate]
  )

  const handleOpenRecentConversation = useCallback(() => {
    if (latestThread) {
      navigate(`/workbench/${latestThread.id}`)
    }
  }, [latestThread, navigate])

  const handleDeleteThread = useCallback(
    async (threadId: string) => {
      const remainingThreads = sortedThreads.filter((thread) => thread.id !== threadId)
      if (threadId === currentThreadId || threadId === threadIdParam) {
        setDepartedThreadId(threadId)
        if (remainingThreads.length > 0) {
          navigate(`/workbench/${remainingThreads[0].id}`, { replace: true })
        } else {
          navigate(`/workbench?agent=${selectedAgentId}`, { replace: true })
        }
      }
      await deleteThread(threadId)
    },
    [currentThreadId, deleteThread, navigate, selectedAgentId, sortedThreads, threadIdParam]
  )

  return (
    <div id="workbench" className="flex h-full overflow-hidden">
      <div className="flex-1 flex overflow-hidden">
        <div
          className={`flex flex-col overflow-hidden flex-1 ${isRightPanelOpen ? 'min-w-[16rem]' : ''}`}
        >
          <div className="flex items-center gap-2 px-3 py-1.5 border-b min-h-11">
            <Select
              value={String(selectedAgentId)}
              onValueChange={(value) => {
                const nextId = Number(value)
                setSelectedAgentId(nextId)
                updateSettings({ lastAgentId: nextId })
                navigate(`/workbench?agent=${nextId}`)
              }}
            >
              <SelectTrigger className="h-9 w-44 shrink-0" aria-label={t('workbench.selectAgent')}>
                <SelectValue placeholder={t('workbench.selectAgent')} />
              </SelectTrigger>
              <SelectContent>
                {agentOptions.map((agent) => (
                  <SelectItem key={agent.id} value={String(agent.id)}>
                    {agent.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <ThreadSelector
              threads={sortedThreads}
              currentThreadId={currentThreadId}
              isLoading={threadsLoading}
              onSelectThread={handleThreadSelect}
              onCreateThread={handleNewThread}
              onDeleteThread={handleDeleteThread}
            />
            <div className="ml-auto flex shrink-0 items-center gap-1">
              {rightPanel !== 'workspace' ? (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-9 px-2"
                  onClick={handleOpenWorkspacePanel}
                  title={t('workbench.openWorkspace')}
                  aria-label={t('workbench.openWorkspace')}
                >
                  <FolderOpen className="h-4 w-4" />
                </Button>
              ) : null}
              {artifacts.length > 0 && rightPanel !== 'artifacts' ? (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-9 px-2"
                  onClick={handleOpenArtifactsPanel}
                  title={t('workbench.openArtifacts')}
                  aria-label={t('workbench.openArtifacts')}
                >
                  <PanelRight className="h-4 w-4" />
                  <span className="ml-1.5 tabular-nums text-xs text-muted-foreground">
                    {artifacts.length}
                  </span>
                </Button>
              ) : null}
            </div>
          </div>

          <ChatArea
            messages={displayMessages}
            wideChatMeasure={!isRightPanelOpen}
            isStreaming={isStreaming}
            isBusy={showWorkingIndicator}
            streamingContent={isStreaming ? streamingContent : ''}
            streamingToolCalls={isStreaming ? streamingToolCalls : []}
            sendKeyPreference={settings.sendKey}
            artifactsAutoOpen={settings.artifactsAutoOpen}
            thinkingEffort={settings.thinkingEffort || defaultThinkingEffortValue || ''}
            thinkingEffortOptions={thinkingEffortOptions}
            thinkingEffortControlEnabled={thinkingEffortControlEnabled}
            imageWarning={imageWarning}
            chatMediaAccept={chatMediaAccept}
            chatMediaUploadEnabled={chatMediaUploadEnabled}
            agentModelId={agentModelId}
            agentProfileName={agentProfileName}
            modelOptions={modelOptions}
            selectedModelProfileId={selectedModelProfileId}
            onModelProfileChange={handleModelProfileChange}
            threadId={currentThreadId || undefined}
            isLoadingHistory={displayHistoryLoading}
            threadLoadError={displayThreadLoadError}
            agentAccessRevoked={agentAccessRevoked}
            onStartNewConversation={displayThreadLoadError ? handleNewThread : undefined}
            onOpenRecentConversation={
              displayThreadLoadError && latestThread ? handleOpenRecentConversation : undefined
            }
            exampleQuestions={selectedAgent?.example_questions ?? []}
            hasMore={hasMore}
            isLoadingMore={isLoadingMore}
            onLoadMore={handleLoadMore}
            draftKey={draftKey}
            ensureThread={ensureThread}
            onSendMessage={handleSendMessage}
            onSendKeyPreferenceChange={(value) => {
              updateSettings({ sendKey: value })
            }}
            onArtifactsAutoOpenChange={(value) => {
              updateSettings({ artifactsAutoOpen: value })
            }}
            onThinkingEffortChange={(value) => {
              updateSettings({ thinkingEffort: value })
            }}
            onHitlApprovedContinue={handleHitlApprovedContinue}
            onHitlRejected={handleHitlRejected}
            onStopGeneration={handleStopGeneration}
          />
        </div>
      </div>

      {showWorkspacePanel ? (
        <WorkspacePanel
          width={artifactsPanelWidth}
          onWidthChange={updatePanelWidth}
          onCollapse={handleCollapseWorkspacePanel}
          threadId={currentThreadId}
          onPublished={() => {
            void reloadArtifacts()
            handleOpenArtifactsPanel()
          }}
        />
      ) : null}
      {showArtifactsPanel ? (
        <ArtifactsPanel
          artifacts={artifacts}
          selectedArtifact={selectedArtifact}
          sessionTitle={sessionTitle}
          loading={artifactsLoading}
          width={artifactsPanelWidth}
          onWidthChange={updatePanelWidth}
          onArtifactSelect={selectArtifact}
          onClearSelection={clearSelection}
          onCollapse={handleCollapseArtifactsPanel}
        />
      ) : null}
    </div>
  )
}
