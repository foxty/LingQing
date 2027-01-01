/**
 * Chat Area Component
 * Handles chat UI, message display, and user input
 * Pure presentation component with local UI state management
 */

import './workbenchChatI18n'
import ChatComposer from './ChatComposer'
import ChatThreadEmptyState from './ChatThreadEmptyState'
import MessageList from './MessageList'
import { useTranslation } from 'react-i18next'
import type { ThinkingEffortOption, WorkbenchModelOption } from '@/lib/chatApi'
import { shouldShowStreamingTurn } from '@/lib/chatStream'
import { buildStreamingTurn, StreamingToolCallState } from '@/lib/chatTurns'
import type { ThreadLoadError } from '@/hooks/useChatHistory'
import type { SendWorkbenchMessage } from '@/hooks/useWorkbenchChat'
import { useChatScroll } from '@/hooks/useChatScroll'
import type { ArtifactsAutoOpenPreference, ThinkingEffort } from '@/lib/workbenchClientSettings'
import type { Message } from '@/types'
import { useMemo } from 'react'

interface ChatAreaProps {
  messages: Message[]
  isStreaming: boolean
  isBusy?: boolean
  streamingContent: string
  streamingToolCalls?: StreamingToolCallState[]
  sendKeyPreference: 'enter' | 'ctrl-enter'
  artifactsAutoOpen: ArtifactsAutoOpenPreference
  thinkingEffort: ThinkingEffort
  thinkingEffortOptions?: ThinkingEffortOption[]
  thinkingEffortControlEnabled?: boolean
  chatMediaAccept?: string
  chatMediaUploadEnabled?: boolean
  agentModelId?: string
  agentProfileName?: string
  modelOptions?: WorkbenchModelOption[]
  selectedModelProfileId?: number | null
  onModelProfileChange?: (profileId: number) => void
  threadId?: string
  isLoadingHistory?: boolean
  threadLoadError?: ThreadLoadError | null
  agentAccessRevoked?: boolean
  exampleQuestions?: string[]

  hasMore?: boolean
  isLoadingMore?: boolean
  onLoadMore?: () => Promise<void>

  draftKey: string
  ensureThread: () => Promise<string>
  onSendMessage: SendWorkbenchMessage
  onSendKeyPreferenceChange: (value: 'enter' | 'ctrl-enter') => void
  onArtifactsAutoOpenChange: (value: ArtifactsAutoOpenPreference) => void
  onThinkingEffortChange: (value: ThinkingEffort) => void
  onHitlApprovedContinue?: (proposalId: string) => void | Promise<void>
  onHitlRejected?: (proposalId: string) => void | Promise<void>
  onStopGeneration?: () => void
  onStartNewConversation?: () => void
  onOpenRecentConversation?: () => void
  /** Wider transcript when workbench right pane is closed (panel-aware measure). */
  wideChatMeasure?: boolean
}

export default function ChatArea({
  messages,
  isStreaming,
  isBusy = false,
  streamingContent,
  streamingToolCalls = [],
  sendKeyPreference,
  artifactsAutoOpen,
  thinkingEffort,
  thinkingEffortOptions = [],
  thinkingEffortControlEnabled = true,
  chatMediaAccept = '',
  chatMediaUploadEnabled = false,
  agentModelId = '',
  agentProfileName = '',
  modelOptions = [],
  selectedModelProfileId = null,
  onModelProfileChange = () => {},
  threadId,
  isLoadingHistory = false,
  threadLoadError = null,
  agentAccessRevoked = false,
  exampleQuestions = [],
  hasMore = false,
  isLoadingMore = false,
  onLoadMore,
  draftKey,
  ensureThread,
  onSendMessage,
  onSendKeyPreferenceChange,
  onArtifactsAutoOpenChange,
  onThinkingEffortChange,
  onHitlApprovedContinue,
  onHitlRejected,
  onStopGeneration,
  onStartNewConversation,
  onOpenRecentConversation,
  wideChatMeasure = false,
}: ChatAreaProps) {
  const { t } = useTranslation()

  const { containerRef, onScroll, pinToBottom } = useChatScroll({
    threadId,
    messages,
    followContent: streamingContent,
    hasMore,
    isLoadingMore,
    onLoadMore,
  })

  const streamingTurn = shouldShowStreamingTurn(isStreaming, isBusy)
    ? buildStreamingTurn({
        content: streamingContent,
        toolCalls: streamingToolCalls,
      })
    : null

  const inputDisabled = useMemo(
    () =>
      isBusy ||
      Boolean(threadLoadError) ||
      agentAccessRevoked ||
      (isLoadingHistory && Boolean(threadId)),
    [agentAccessRevoked, isBusy, isLoadingHistory, threadId, threadLoadError]
  )

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col [--chat-column:60rem]">
      <div
        ref={containerRef}
        className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-6"
        onScroll={onScroll}
      >
        {hasMore ? (
          <div className="flex justify-center py-1 text-xs text-muted-foreground">
            {isLoadingMore ? t('common.loading') : null}
          </div>
        ) : null}

        {messages.length === 0 && !isStreaming ? (
          <ChatThreadEmptyState
            threadId={threadId}
            isLoadingHistory={isLoadingHistory}
            threadLoadError={threadLoadError}
            agentAccessRevoked={agentAccessRevoked}
            exampleQuestions={exampleQuestions}
            inputDisabled={inputDisabled}
            onSendExample={(question) => onSendMessage(question, [])}
            onStartNewConversation={onStartNewConversation}
            onOpenRecentConversation={onOpenRecentConversation}
          />
        ) : (
          <div className="mx-auto max-w-[var(--chat-column)] space-y-4">
            <MessageList
              messages={messages}
              threadId={threadId}
              streamingTurn={streamingTurn}
              wideChatMeasure={wideChatMeasure}
              onHitlApprovedContinue={onHitlApprovedContinue}
              onHitlRejected={onHitlRejected}
            />
          </div>
        )}
      </div>

      <ChatComposer
        isBusy={isBusy}
        draftKey={draftKey}
        ensureThread={ensureThread}
        threadId={threadId}
        isLoadingHistory={isLoadingHistory}
        threadLoadError={threadLoadError}
        agentAccessRevoked={agentAccessRevoked}
        showAgentAccessRevokedNotice={agentAccessRevoked && messages.length > 0}
        sendKeyPreference={sendKeyPreference}
        artifactsAutoOpen={artifactsAutoOpen}
        thinkingEffort={thinkingEffort}
        thinkingEffortOptions={thinkingEffortOptions}
        thinkingEffortControlEnabled={thinkingEffortControlEnabled}
        chatMediaAccept={chatMediaAccept}
        chatMediaUploadEnabled={chatMediaUploadEnabled}
        agentModelId={agentModelId}
        agentProfileName={agentProfileName}
        modelOptions={modelOptions}
        selectedModelProfileId={selectedModelProfileId}
        onModelProfileChange={onModelProfileChange}
        onSendMessage={onSendMessage}
        onSendKeyPreferenceChange={onSendKeyPreferenceChange}
        onArtifactsAutoOpenChange={onArtifactsAutoOpenChange}
        onThinkingEffortChange={onThinkingEffortChange}
        onBeforeSend={pinToBottom}
        onStopGeneration={onStopGeneration}
        showStop={isBusy && Boolean(onStopGeneration)}
      />
    </div>
  )
}
