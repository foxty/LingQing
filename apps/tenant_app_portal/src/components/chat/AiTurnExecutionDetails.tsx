import { Button } from '@/components/ui/button'
import { ChevronDown } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'
import { AiTurn } from '@/lib/chatTurns'
import { formatChatTimestamp } from '@/lib/dateTime'
import type { DateTimeFormatId } from '@/lib/datetimeFormats'
import MarkdownDocument from '@/components/markdown/MarkdownDocument'
import ToolCallTimeline from './ToolCallTimeline'
import HitlApprovalCard from './HitlApprovalCard'
import { INTERIM_MARKDOWN_CLASS, type ProcessRenderGroup } from './aiTurnMessageUtils'

interface AiTurnExecutionDetailsProps {
  turn: AiTurn
  threadId?: string
  isStreaming: boolean
  processBadges: string[]
  processGroups: ProcessRenderGroup[]
  expanded: boolean
  onToggle: () => void
  timeZone: string
  dateTimeFormat: DateTimeFormatId
  onHitlApprovedContinue?: (proposalId: string) => void | Promise<void>
  onHitlRejected?: (proposalId: string) => void | Promise<void>
}

export default function AiTurnExecutionDetails({
  turn,
  threadId,
  isStreaming,
  processBadges,
  processGroups,
  expanded,
  onToggle,
  timeZone,
  dateTimeFormat,
  onHitlApprovedContinue,
  onHitlRejected,
}: AiTurnExecutionDetailsProps) {
  const { t, i18n } = useTranslation()

  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-muted-foreground">
          {t('workbench.executionDetails')}
        </span>
        {processBadges.length > 0 ? (
          <span className="text-[10px] text-muted-foreground/80">{processBadges.join(' · ')}</span>
        ) : null}
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="h-7 w-7 shrink-0 text-muted-foreground"
          onClick={onToggle}
          aria-expanded={expanded}
          aria-label={
            expanded ? t('workbench.hideExecutionDetails') : t('workbench.showExecutionDetails')
          }
        >
          <ChevronDown className={cn('h-4 w-4 transition-transform', expanded && 'rotate-180')} />
        </Button>
      </div>

      {expanded ? (
        <div className="mt-2 max-h-64 min-w-0 space-y-2 overflow-x-hidden overflow-y-auto overscroll-y-contain rounded-md bg-muted/15 px-3 py-2 pr-2 [scrollbar-gutter:stable]">
          {processGroups.map((group) => {
            if (group.type === 'tools') {
              return (
                <ToolCallTimeline
                  key={group.keys.join('-')}
                  items={group.items.map((item) => item.toolItem)}
                  itemKeys={group.keys}
                  threadId={threadId || ''}
                  sessionId={turn.sessionId}
                  isStreaming={isStreaming}
                />
              )
            }

            if (group.type === 'approval') {
              const item = group.item
              const index = group.index
              const itemTime = formatChatTimestamp(item.timestamp, {
                timeZone,
                locale: i18n.language,
                formatId: dateTimeFormat,
              })
              return (
                <div key={item.key || `${turn.id}-approval-${index}`} className="min-w-0">
                  <div className="mb-1 flex min-w-0 items-center justify-between gap-2">
                    <div className="min-w-0 truncate text-xs font-semibold text-amber-900 dark:text-amber-100">
                      ⚠ {t('workbench.approvalOps')}
                    </div>
                    {itemTime ? (
                      <div className="shrink-0 text-[10px] tabular-nums text-muted-foreground/80">
                        {itemTime}
                      </div>
                    ) : null}
                  </div>
                  <HitlApprovalCard
                    className="mt-0"
                    hitl={item.approval}
                    onApproved={onHitlApprovedContinue}
                    onRejected={onHitlRejected}
                  />
                </div>
              )
            }

            const item = group.item
            const index = group.index
            const itemTime = formatChatTimestamp(item.timestamp, {
              timeZone,
              locale: i18n.language,
              formatId: dateTimeFormat,
            })

            if (!item.message.content?.trim()) {
              return null
            }

            return (
              <div
                key={item.key || `${turn.id}-message-${index}`}
                className="min-w-0 border-l border-border/50 pl-2 text-muted-foreground"
              >
                <div className="mb-0.5 flex min-w-0 items-center justify-between gap-2">
                  <div className="min-w-0 truncate text-[10px] font-medium uppercase tracking-wide text-muted-foreground/80">
                    {t('workbench.intermediateResponses')}
                  </div>
                  {itemTime ? (
                    <div className="shrink-0 text-[10px] tabular-nums text-muted-foreground/60">
                      {itemTime}
                    </div>
                  ) : null}
                </div>
                <MarkdownDocument
                  content={item.message.content}
                  density="compact"
                  className={INTERIM_MARKDOWN_CLASS}
                />
              </div>
            )
          })}
        </div>
      ) : null}
    </div>
  )
}
