import './aiTurnMessageI18n'
import CollapsibleMessageBody from './CollapsibleMessageBody'
import EntityAvatar from '@/components/shared/EntityAvatar'
import { AlertCircle, Bot, CircleStop, Loader2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AGENT_RUN_STATUS, messageAgentRunStatus } from '@/lib/agentRunStatus'
import { AiTurn } from '@/lib/chatTurns'
import { usePreferredDateTimeFormat, usePreferredTimezone } from '@/hooks/useCurrentUserProfile'
import MarkdownDocument from '@/components/markdown/MarkdownDocument'
import type { MessageFeedback } from '@/types'
import AiTurnExecutionDetails from './AiTurnExecutionDetails'
import AiTurnMessageFooter from './AiTurnMessageFooter'
import AiTurnSessionMetricsPanel from './AiTurnSessionMetricsPanel'
import { useCopyToClipboard } from '@/components/shared/CopyIconButton'
import { cn } from '@/lib/utils'
import {
  AI_TURN_CANVAS_CLASS,
  AI_TURN_STATUS_CHIP,
  getChatBubbleWidthClass,
  getProcessBadges,
  groupProcessItems,
  isSessionMetrics,
} from './aiTurnMessageUtils'
import { collectOpenUrlHostActionsFromToolResults } from '@/lib/toolHostActions'
import ToolHostActions from '@/components/chat/ToolHostActions'

interface AiTurnMessageProps {
  turn: AiTurn
  threadId?: string
  defaultProcessOpen?: boolean
  isStreaming?: boolean
  /** Wider message measure when workbench chat column is full width (right pane closed). */
  wideChatMeasure?: boolean
  /** Expand truncated final message body by default (latest assistant reply). */
  expandFinalMessageByDefault?: boolean
  onHitlApprovedContinue?: (proposalId: string) => void | Promise<void>
  onHitlRejected?: (proposalId: string) => void | Promise<void>
}

export default function AiTurnMessage({
  turn,
  threadId,
  defaultProcessOpen = false,
  isStreaming = false,
  wideChatMeasure = false,
  expandFinalMessageByDefault = false,
  onHitlApprovedContinue,
  onHitlRejected,
}: AiTurnMessageProps) {
  const { t } = useTranslation()
  const timeZone = usePreferredTimezone()
  const dateTimeFormat = usePreferredDateTimeFormat()
  const [showProcessDetails, setShowProcessDetails] = useState(defaultProcessOpen)
  const [showSessionMetrics, setShowSessionMetrics] = useState(false)
  const { status: copyStatus, copy: handleCopyFinalMessage } = useCopyToClipboard(
    turn.finalMessage.content ?? '',
    turn.id
  )
  const [localFeedback, setLocalFeedback] = useState<MessageFeedback | undefined>(
    turn.finalMessage.feedback
  )

  useEffect(() => {
    setLocalFeedback(turn.finalMessage.feedback)
  }, [turn.finalMessage.feedback, turn.finalMessage.message_id])

  useEffect(() => {
    setShowProcessDetails(defaultProcessOpen)
  }, [defaultProcessOpen, turn.id])

  const isError = turn.finalMessage.content.startsWith('❌')
  const cancelledNotice = t('workbench.runCancelledInline')
  const sessionMetrics = isSessionMetrics(turn.metrics)
    ? turn.metrics
    : isSessionMetrics(turn.finalMessage.metrics)
      ? turn.finalMessage.metrics
      : null
  const thinkingContent =
    typeof turn.finalMessage.message_metadata?.thinking_content === 'string'
      ? turn.finalMessage.message_metadata.thinking_content.trim()
      : ''

  const processBadges = useMemo(() => getProcessBadges(turn, t), [turn, t])
  const processGroups = useMemo(() => groupProcessItems(turn.processItems), [turn.processItems])
  const turnHostActions = useMemo(
    () =>
      collectOpenUrlHostActionsFromToolResults(turn.toolItems.map((item) => item.resultMessage)),
    [turn.toolItems]
  )

  const hasProcessArea =
    turn.toolItems.length > 0 || turn.approvals.length > 0 || turn.processMessages.length > 0

  const thinkingPlaceholder = t('workbench.thinking')
  const hasRunningTool = turn.toolItems.some((item) => item.status === 'running')
  const finalContent = turn.finalMessage.content?.trim() || ''
  const hasRealFinalContent = finalContent.length > 0 && finalContent !== thinkingPlaceholder
  const agentRunStatus = messageAgentRunStatus(turn.finalMessage)
  const isCancelled = agentRunStatus === AGENT_RUN_STATUS.CANCELLED
  const showCancelledNoticeOnly = isCancelled && !hasRealFinalContent
  const showCancelledPartial = isCancelled && hasRealFinalContent
  const showInitialWorkingState = isStreaming && !hasProcessArea && !hasRealFinalContent
  const showFinalMessageActions =
    !showCancelledNoticeOnly && !isStreaming && !isCancelled && hasRealFinalContent

  const bubbleWidthClass = getChatBubbleWidthClass(wideChatMeasure)
  const showAnswerSection = !showCancelledNoticeOnly

  const turnShellClassName = cn(
    AI_TURN_CANVAS_CLASS,
    isError && 'rounded-md bg-destructive/[0.05] px-2 py-2'
  )

  return (
    <div className="flex items-start gap-3">
      <EntityAvatar
        variant={isError ? 'danger' : 'neutral'}
        className={cn(isStreaming && 'ring-2 ring-primary/25')}
      >
        {isError ? (
          <AlertCircle />
        ) : isCancelled ? (
          <CircleStop />
        ) : isStreaming ? (
          <Loader2 className="animate-spin text-primary" />
        ) : (
          <Bot />
        )}
      </EntityAvatar>

      <div className="flex min-w-0 flex-1 flex-col items-start space-y-1">
        {showInitialWorkingState ? (
          <div className={cn(bubbleWidthClass, AI_TURN_STATUS_CHIP, 'text-muted-foreground')}>
            <div className="flex items-center gap-2 text-sm">
              <span>{t('workbench.working')}</span>
              <span className="inline-flex gap-0.5">
                <span className="animate-bounce [animation-delay:0ms]">.</span>
                <span className="animate-bounce [animation-delay:150ms]">.</span>
                <span className="animate-bounce [animation-delay:300ms]">.</span>
              </span>
            </div>
          </div>
        ) : showCancelledNoticeOnly ? (
          <p className={cn(bubbleWidthClass, 'text-sm italic text-muted-foreground')}>
            {cancelledNotice}
          </p>
        ) : (
          <div
            className={cn(bubbleWidthClass, turnShellClassName)}
            aria-label={
              hasProcessArea ? t('workbench.executionDetails') : t('workbench.finalResponse')
            }
          >
            {!showCancelledNoticeOnly && hasProcessArea ? (
              <AiTurnExecutionDetails
                turn={turn}
                threadId={threadId}
                isStreaming={isStreaming}
                processBadges={processBadges}
                processGroups={processGroups}
                expanded={showProcessDetails}
                onToggle={() => setShowProcessDetails((prev) => !prev)}
                timeZone={timeZone}
                dateTimeFormat={dateTimeFormat}
                onHitlApprovedContinue={onHitlApprovedContinue}
                onHitlRejected={onHitlRejected}
              />
            ) : null}

            {showAnswerSection ? (
              <div
                className={cn(
                  hasProcessArea &&
                    (hasRealFinalContent || isStreaming) &&
                    'mt-4 border-t border-border/70 pt-4'
                )}
              >
                {hasRealFinalContent ? (
                  <div className="min-w-0 text-foreground">
                    <CollapsibleMessageBody
                      contentLength={turn.finalMessage.content.length}
                      isStreaming={isStreaming}
                      defaultExpanded={expandFinalMessageByDefault}
                    >
                      <MarkdownDocument
                        content={turn.finalMessage.content}
                        density="default"
                        variant="chat"
                      />
                    </CollapsibleMessageBody>
                    {showCancelledPartial ? (
                      <p className="mt-2 text-xs italic text-muted-foreground">{cancelledNotice}</p>
                    ) : null}
                    {isStreaming ? (
                      <span className="ml-1 inline-block h-4 w-1 animate-pulse bg-primary" />
                    ) : null}
                  </div>
                ) : isStreaming ? (
                  <div className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    <span>
                      {hasRunningTool ? t('workbench.working') : t('workbench.generatingResponse')}
                    </span>
                  </div>
                ) : (
                  <div className="text-sm text-muted-foreground">
                    {t('workbench.noResponseGenerated')}
                  </div>
                )}

                {turnHostActions.length > 0 ? (
                  <ToolHostActions actions={turnHostActions} prominent />
                ) : null}

                {!isStreaming && copyStatus === 'error' ? (
                  <div className="mt-1 text-[11px] text-destructive">
                    {t('workbench.copyFailed')}
                  </div>
                ) : null}

                {!isStreaming ? (
                  <AiTurnMessageFooter
                    timestamp={turn.timestamp}
                    timeZone={timeZone}
                    dateTimeFormat={dateTimeFormat}
                    sessionMetrics={sessionMetrics}
                    showSessionMetrics={showSessionMetrics}
                    onToggleSessionMetrics={() => setShowSessionMetrics((prev) => !prev)}
                    showActions={showFinalMessageActions}
                    threadId={threadId}
                    messageId={turn.finalMessage.message_id}
                    feedback={localFeedback}
                    onFeedbackChange={setLocalFeedback}
                    copyStatus={copyStatus}
                    onCopy={() => void handleCopyFinalMessage()}
                  />
                ) : null}

                {!isStreaming && sessionMetrics && showSessionMetrics ? (
                  <AiTurnSessionMetricsPanel
                    sessionMetrics={sessionMetrics}
                    thinkingContent={thinkingContent}
                  />
                ) : null}
              </div>
            ) : null}
          </div>
        )}
      </div>
    </div>
  )
}
