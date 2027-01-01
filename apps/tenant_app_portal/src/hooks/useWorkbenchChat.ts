import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAuth } from '@/hooks/useAuth'
import { useActiveSessionPoll } from '@/hooks/useActiveSessionPoll'
import { useNotification } from '@/hooks/useNotification'
import { useChatHistory } from '@/hooks/useChatHistory'
import { useChatStream } from '@/hooks/useChatStream'
import { shouldNavigateAfterStreamStart } from '@/lib/chatStream'
import { cancelAgentRun, isActiveRunStatus } from '@/lib/chatApi'
import { getApiErrorMessage } from '@/lib/api'
import { isStreamTransportError } from '@/lib/streamErrors'
import { buildMessageContentParts, findAdmittedHumanMessage } from '@/lib/messageContentParts'
import type { UploadedChatMedia } from '@/lib/chatMediaApi'
import type { ArtifactsAutoOpenPreference, ThinkingEffort } from '@/lib/workbenchClientSettings'
import {
  getLatestMessageTimestamp,
  getLatestSessionWindow,
  shouldAutoOpenArtifactsPanel,
  toTimestampMs,
} from '@/lib/workbenchChatUtils'
import type { SSEMessage } from '@/lib/sse'
import type { Artifact, AttachedArtifact, Message } from '@/types'

interface SendWorkbenchMessageOptions {
  hidden?: boolean
  media?: UploadedChatMedia[]
  onAdmitted?: () => void
}

export type SendWorkbenchMessage = (
  text: string,
  resources: AttachedArtifact[],
  options?: SendWorkbenchMessageOptions
) => Promise<void>

interface UseWorkbenchChatOptions {
  agentId: number
  threadId: string | null
  /** When false, skips history fetch (e.g. route metadata already failed). */
  historyEnabled?: boolean
  ensureThread: () => Promise<string>
  isCurrentDraft: () => boolean
  navigate: (path: string, options?: { replace?: boolean }) => void
  updateThreadTitle: (params: { threadId: string; title: string }) => void
  reloadArtifacts: () => Promise<Artifact[]>
  selectArtifact: (artifact: Artifact) => void
  setArtifactsPanelVisible: (visible: boolean) => void
  artifactsAutoOpen: ArtifactsAutoOpenPreference
  thinkingEffort: ThinkingEffort
  modelProfileId?: number
  isArtifactsPanelDismissedForThread: () => boolean
  isArtifactsPanelVisible: () => boolean
  onNewArtifactsWhilePanelClosed: (artifacts: Artifact[]) => void
}

interface PendingHuman {
  threadId: string
  message: Message
  priorIds: Set<string>
  serverId?: string
  onAdmitted?: () => void
}

export function useWorkbenchChat({
  agentId,
  threadId,
  historyEnabled = true,
  ensureThread,
  isCurrentDraft,
  navigate,
  updateThreadTitle,
  reloadArtifacts,
  selectArtifact,
  setArtifactsPanelVisible,
  artifactsAutoOpen,
  thinkingEffort,
  modelProfileId,
  isArtifactsPanelDismissedForThread,
  isArtifactsPanelVisible,
  onNewArtifactsWhilePanelClosed,
}: UseWorkbenchChatOptions) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const { showError, showInfo } = useNotification()
  const latestMessageTimestampBeforeSendRef = useRef(0)
  const activeRunIdRef = useRef<string | null>(null)
  const hitlContinueProposalRef = useRef<string | null>(null)
  const pendingHuman = useRef<PendingHuman | null>(null)
  const sendingRef = useRef(false)
  const optimisticSequence = useRef(0)
  const [admittedRenderKeys, setAdmittedRenderKeys] = useState<Record<string, string>>({})
  const handleStreamEventRef = useRef<(data: SSEMessage, activeThreadId: string) => Promise<void>>(
    async () => {}
  )

  const {
    historyMessages,
    isLoading: historyLoading,
    hasMore,
    isLoadingMore,
    loadError: threadLoadError,
    loadMore,
    refreshTail,
  } = useChatHistory(agentId, threadId || undefined, !!threadId && historyEnabled)

  const reconcileHuman = useCallback((messages: Message[], activeThreadId?: string | null) => {
    const pending = pendingHuman.current
    if (!pending || pending.threadId !== activeThreadId) return
    const admitted = findAdmittedHumanMessage(
      messages,
      pending.message,
      pending.priorIds,
      pending.serverId
    )
    if (!admitted?.message_id || !pending.message.clientRenderKey) return
    const id = admitted.message_id
    const key = pending.message.clientRenderKey
    setAdmittedRenderKeys((current) => ({ ...current, [id]: key }))
    pendingHuman.current = null
    pending.onAdmitted?.()
  }, [])

  useEffect(() => {
    reconcileHuman(historyMessages, threadId)
  }, [historyMessages, reconcileHuman, threadId])

  const {
    optimisticMessage,
    isStreaming,
    streamingContent,
    streamingToolCalls,
    beginStream,
    runStream,
    runHitlResumeStream,
    resetStreamState,
    failStream,
    abortActiveStream,
  } = useChatStream({
    threadId,
    onEvent: (data, activeThreadId) => handleStreamEventRef.current(data, activeThreadId),
  })

  const {
    activeRun,
    isAgentWorking,
    notifyStreamStarted,
    notifyStreamFinished,
    refreshStatus,
    resumeSessionWatch,
  } = useActiveSessionPoll({
    threadId: threadId || undefined,
    enabled: !!threadId,
    onHistoryRefresh: async () => {
      await refreshTail()
    },
  })

  const recoverFromStreamTransportLoss = useCallback(async () => {
    resetStreamState()
    const status = await refreshStatus()
    if (isActiveRunStatus(status?.run_status ?? null)) {
      resumeSessionWatch()
      return
    }
    notifyStreamFinished()
    failStream(t('workbench.streamDisconnected'))
    void refreshTail()
  }, [
    failStream,
    notifyStreamFinished,
    refreshStatus,
    refreshTail,
    resetStreamState,
    resumeSessionWatch,
    t,
  ])

  handleStreamEventRef.current = async (data, activeThreadId) => {
    switch (data.type) {
      case 'session_started': {
        if ('run_id' in data && data.run_id) {
          activeRunIdRef.current = data.run_id
        }
        const pending = pendingHuman.current
        if (pending?.threadId === activeThreadId) {
          pending.serverId = data.message_id
          pending.onAdmitted?.()
          pending.onAdmitted = undefined
        }
        try {
          reconcileHuman(await refreshTail(), activeThreadId)
        } catch {
          // History can be temporarily unavailable; done/poll will refresh again.
        }
        return
      }
      case 'cancelled': {
        notifyStreamFinished()
        resetStreamState()
        activeRunIdRef.current = null
        showInfo(t('workbench.generationStopped'))
        await refreshTail()
        return
      }
      case 'update_thread_title': {
        if (data.title) {
          updateThreadTitle({ threadId: activeThreadId, title: data.title })
        }
        return
      }
      case 'done': {
        notifyStreamFinished()
        const pending = pendingHuman.current
        if (pending?.threadId === activeThreadId) {
          pending.onAdmitted?.()
          pending.onAdmitted = undefined
        }
        try {
          const [reloadedArtifacts, latestMessages] = await Promise.all([
            reloadArtifacts(),
            refreshTail(),
          ])
          reconcileHuman(latestMessages, activeThreadId)
          const latestSessionWindow = getLatestSessionWindow(latestMessages)
          if (
            latestSessionWindow &&
            latestSessionWindow.endMs > latestMessageTimestampBeforeSendRef.current
          ) {
            const artifactsInLatestSession = reloadedArtifacts.filter((artifact) => {
              const createdMs = toTimestampMs(artifact.created_at)
              if (!createdMs) return false
              return (
                createdMs >= latestSessionWindow.startMs && createdMs <= latestSessionWindow.endMs
              )
            })
            if (artifactsInLatestSession.length > 0) {
              const primary = artifactsInLatestSession[0]
              const shouldOpen = shouldAutoOpenArtifactsPanel(
                artifactsAutoOpen,
                isArtifactsPanelDismissedForThread()
              )
              if (shouldOpen) {
                setArtifactsPanelVisible(true)
                selectArtifact(primary)
              } else if (isArtifactsPanelVisible()) {
                selectArtifact(primary)
              } else {
                onNewArtifactsWhilePanelClosed(artifactsInLatestSession)
              }
            }
          }
        } finally {
          resetStreamState()
        }
        return
      }
      case 'error': {
        console.error('Stream error:', data.message)
        if (isStreamTransportError(data.message ?? '')) {
          await recoverFromStreamTransportLoss()
          return
        }
        if (data.error_code === 'THREAD_BUSY') {
          notifyStreamFinished()
          resetStreamState()
          showError(data.message?.trim() || t('workbench.threadBusy'))
          await refreshStatus()
          void refreshTail()
          return
        }
        notifyStreamFinished()
        failStream(data.message?.trim() || t('workbench.streamFailed'))
        void refreshTail()
        return
      }
      default:
        return
    }
  }

  const displayMessages = useMemo(() => {
    const pending = pendingHuman.current
    const admitted =
      pending?.threadId === threadId && pending?.message === optimisticMessage
        ? findAdmittedHumanMessage(
            historyMessages,
            pending.message,
            pending.priorIds,
            pending.serverId
          )
        : undefined
    const history = historyMessages.map((message) => {
      const renderKey =
        (message === admitted ? optimisticMessage?.clientRenderKey : undefined) ??
        (message.message_id ? admittedRenderKeys[message.message_id] : undefined)
      return renderKey ? { ...message, clientRenderKey: renderKey } : message
    })
    const alreadyAdmitted =
      admitted ||
      (optimisticMessage?.clientRenderKey &&
        history.some((message) => message.clientRenderKey === optimisticMessage.clientRenderKey))
    return optimisticMessage && !alreadyAdmitted ? [...history, optimisticMessage] : history
  }, [admittedRenderKeys, historyMessages, optimisticMessage, threadId])

  const showWorkingIndicator = isStreaming || isAgentWorking

  const handleSendMessage = useCallback<SendWorkbenchMessage>(
    async (messageText: string, selectedResources: AttachedArtifact[], options) => {
      const userInput = options?.hidden ? messageText : messageText.trim()
      const contentParts = buildMessageContentParts(
        userInput,
        selectedResources,
        options?.media ?? []
      )
      if (
        (!options?.hidden && !userInput && !contentParts) ||
        showWorkingIndicator ||
        !user ||
        sendingRef.current
      )
        return
      const token = localStorage.getItem('token')
      if (!token) {
        failStream(t('workbench.authRequired'))
        return
      }
      sendingRef.current = true
      let activeThreadId = threadId
      let createdThreadId: string | null = null
      if (!activeThreadId) {
        try {
          activeThreadId = await ensureThread()
          createdThreadId = activeThreadId
        } catch (error) {
          console.error('Failed to create thread:', error)
          if (isCurrentDraft()) failStream(t('workbench.createThreadFailed'))
          sendingRef.current = false
          return
        }
        if (!isCurrentDraft()) {
          sendingRef.current = false
          return
        }
      }

      latestMessageTimestampBeforeSendRef.current = getLatestMessageTimestamp(historyMessages)
      notifyStreamStarted()
      const optimistic: Message | undefined = options?.hidden
        ? undefined
        : {
            role: 'human',
            content: userInput,
            content_parts: contentParts,
            timestamp: new Date().toISOString(),
            clientRenderKey: `draft-${++optimisticSequence.current}`,
          }
      pendingHuman.current = optimistic
        ? {
            threadId: activeThreadId,
            message: optimistic,
            priorIds: new Set(
              historyMessages.flatMap((message) => (message.message_id ? [message.message_id] : []))
            ),
            onAdmitted: options?.onAdmitted,
          }
        : null
      const abortController = beginStream(optimistic, activeThreadId)

      if (shouldNavigateAfterStreamStart(createdThreadId)) {
        navigate(`/workbench/${createdThreadId}`, { replace: true })
      }

      try {
        await runStream(
          {
            token,
            body: {
              tenant_id: user.tenantId,
              agent_id: agentId,
              message: {
                role: 'human',
                content: userInput,
                ...(contentParts
                  ? {
                      content_parts: contentParts.map((part) => {
                        if (part.type === 'text') return { type: part.type, text: part.text }
                        if (part.type === 'artifact') {
                          return { type: part.type, artifact_id: part.artifact_id }
                        }
                        return { type: part.type, media_id: part.media_id }
                      }),
                    }
                  : {}),
              },
              thread_id: activeThreadId,
              selected_artifact_ids: selectedResources.map((r) => r.artifact_id),
              thinking_effort: thinkingEffort || null,
              ...(modelProfileId !== undefined ? { model_profile_id: modelProfileId } : {}),
            },
          },
          activeThreadId,
          abortController
        )
      } catch (error) {
        console.error('Error sending message:', error)
        const message = error instanceof Error ? error.message : String(error)
        if (isStreamTransportError(message)) {
          await recoverFromStreamTransportLoss()
          return
        }
        notifyStreamFinished()
        failStream(message.trim() || t('workbench.streamFailed'))
      } finally {
        sendingRef.current = false
      }
    },
    [
      agentId,
      beginStream,
      ensureThread,
      failStream,
      historyMessages,
      navigate,
      notifyStreamFinished,
      notifyStreamStarted,
      recoverFromStreamTransportLoss,
      runStream,
      showWorkingIndicator,
      thinkingEffort,
      modelProfileId,
      isCurrentDraft,
      t,
      threadId,
      user,
    ]
  )

  const handleHitlApprovedContinue = useCallback(
    async (proposalId: string) => {
      if (hitlContinueProposalRef.current === proposalId || !threadId || !user) {
        return
      }
      hitlContinueProposalRef.current = proposalId
      const token = localStorage.getItem('token')
      if (!token) {
        failStream(t('workbench.authRequired'))
        hitlContinueProposalRef.current = null
        return
      }
      notifyStreamStarted()
      const abortController = beginStream(undefined, threadId)
      try {
        await runHitlResumeStream(proposalId, threadId, token, abortController)
      } catch (error) {
        console.error('HITL resume stream failed:', error)
        const message = error instanceof Error ? error.message : String(error)
        if (isStreamTransportError(message)) {
          await recoverFromStreamTransportLoss()
          return
        }
        notifyStreamFinished()
        resetStreamState()
      } finally {
        notifyStreamFinished()
        await refreshTail()
        if (hitlContinueProposalRef.current === proposalId) {
          hitlContinueProposalRef.current = null
        }
      }
    },
    [
      beginStream,
      failStream,
      notifyStreamFinished,
      recoverFromStreamTransportLoss,
      refreshTail,
      resetStreamState,
      runHitlResumeStream,
      t,
      threadId,
      user,
    ]
  )

  const handleHitlRejected = useCallback(async () => {
    notifyStreamFinished()
    await refreshTail()
  }, [notifyStreamFinished, refreshTail])

  const handleStopGeneration = useCallback(async () => {
    if (!threadId || !showWorkingIndicator) return
    const runId = activeRunIdRef.current ?? activeRun?.run_id ?? null
    if (!runId) return
    try {
      await cancelAgentRun(threadId, runId)
      abortActiveStream()
      notifyStreamFinished()
      resetStreamState()
      activeRunIdRef.current = null
      showInfo(t('workbench.generationStopped'))
      await refreshTail()
      void refreshStatus()
    } catch (error) {
      showError(getApiErrorMessage(error, t('workbench.stopFailed')))
    }
  }, [
    abortActiveStream,
    activeRun?.run_id,
    notifyStreamFinished,
    refreshStatus,
    refreshTail,
    resetStreamState,
    showError,
    showInfo,
    showWorkingIndicator,
    t,
    threadId,
  ])

  return {
    displayMessages,
    historyLoading,
    threadLoadError,
    hasMore,
    isLoadingMore,
    handleLoadMore: async () => {
      await loadMore()
    },
    showWorkingIndicator,
    isStreaming,
    streamingContent,
    streamingToolCalls,
    handleSendMessage,
    handleHitlApprovedContinue,
    handleHitlRejected,
    handleStopGeneration,
  }
}
