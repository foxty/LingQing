import { AiTurn, TurnProcessItem } from '@/lib/chatTurns'
import { SessionMetrics } from '@/types'

/** Shared min measure for human + assistant content in the chat column. */
export const CHAT_BUBBLE_MIN_WIDTH = 'min-w-[min(92%,18rem)]'

/** Narrow measure when artifact/workspace pane is open (~40% chat column). */
export const CHAT_BUBBLE_WIDTH_NARROW = `w-full ${CHAT_BUBBLE_MIN_WIDTH} max-w-[min(92%,42rem)]`

/** Wider measure when chat uses full workbench width (right pane closed). */
export const CHAT_BUBBLE_WIDTH_WIDE = `w-full ${CHAT_BUBBLE_MIN_WIDTH} max-w-[min(88%,56rem)]`

/** @deprecated Use {@link getChatBubbleWidthClass} */
export const AI_TURN_BUBBLE_WIDTH = CHAT_BUBBLE_WIDTH_NARROW

export function getChatBubbleMaxWidthClass(wideMeasure: boolean): string {
  return wideMeasure ? 'max-w-[min(88%,56rem)]' : 'max-w-[min(92%,42rem)]'
}

export function getChatBubbleWidthClass(wideMeasure: boolean): string {
  return `w-full ${CHAT_BUBBLE_MIN_WIDTH} ${getChatBubbleMaxWidthClass(wideMeasure)}`
}

/** Human bubble: same min/max band as AI, but shrink-wrap width (no full-column empty card). */
export function getHumanMessageBubbleWidthClass(wideMeasure: boolean): string {
  return `ml-auto w-fit max-w-full ${CHAT_BUBBLE_MIN_WIDTH} ${getChatBubbleMaxWidthClass(wideMeasure)}`
}

/** Full-canvas AI turn — no bubble fill; prose sits on workbench background. */
export const AI_TURN_CANVAS_CLASS = 'relative min-w-0'

/** Compact status chip (working / cancelled-only). */
export const AI_TURN_STATUS_CHIP = 'inline-flex max-w-full rounded-md bg-muted/20 px-3 py-2'

/** @deprecated Use {@link AI_TURN_CANVAS_CLASS} */
export const AI_TURN_SHELL_BASE = AI_TURN_STATUS_CHIP

/** Tighter typography for interim assistant text inside execution details. */
export const INTERIM_MARKDOWN_CLASS =
  'max-w-none text-xs leading-snug text-muted-foreground prose-sm prose-p:my-0.5 prose-p:text-xs prose-li:text-xs prose-headings:my-1 prose-headings:text-xs prose-headings:font-medium'

type ToolProcessItem = Extract<TurnProcessItem, { type: 'tool' }>
type ApprovalProcessItem = Extract<TurnProcessItem, { type: 'approval' }>
type MessageProcessItem = Extract<TurnProcessItem, { type: 'message' }>

export type ProcessRenderGroup =
  | { type: 'tools'; items: ToolProcessItem[]; keys: string[] }
  | { type: 'approval'; item: ApprovalProcessItem; index: number }
  | { type: 'message'; item: MessageProcessItem; index: number }

export function groupProcessItems(processItems: TurnProcessItem[]): ProcessRenderGroup[] {
  const groups: ProcessRenderGroup[] = []
  let toolBuffer: { items: ToolProcessItem[]; keys: string[] } | null = null

  const flushTools = () => {
    if (toolBuffer && toolBuffer.items.length > 0) {
      groups.push({ type: 'tools', items: toolBuffer.items, keys: toolBuffer.keys })
      toolBuffer = null
    }
  }

  processItems.forEach((item, index) => {
    if (item.type === 'tool') {
      if (item.toolItem.hitl?.proposal_id) {
        return
      }
      if (!toolBuffer) {
        toolBuffer = { items: [], keys: [] }
      }
      toolBuffer.items.push(item)
      toolBuffer.keys.push(item.key || `tool-${index}`)
      return
    }

    flushTools()
    if (item.type === 'approval') {
      groups.push({ type: 'approval', item, index })
    } else if (item.type === 'message') {
      groups.push({ type: 'message', item, index })
    }
  })

  flushTools()
  return groups
}

export function isSessionMetrics(metrics: unknown): metrics is SessionMetrics {
  return (
    typeof metrics === 'object' &&
    metrics !== null &&
    'session_id' in metrics &&
    'total_tokens' in metrics
  )
}

function countTimelineToolItems(turn: AiTurn): number {
  return turn.toolItems.filter((item) => !item.hitl?.proposal_id).length
}

export function getProcessBadges(turn: AiTurn, t: (key: string) => string): string[] {
  const badges: string[] = []
  const toolCount = countTimelineToolItems(turn)

  if (toolCount > 0) {
    badges.push(`${t('workbench.toolCalls')} ${toolCount}`)
  }
  if (turn.approvals.length > 0) {
    badges.push(`${t('workbench.toolApprovals')} ${turn.approvals.length}`)
  }
  if (turn.processMessages.length > 0) {
    badges.push(`${t('workbench.toolInterimResponses')} ${turn.processMessages.length}`)
  }

  return badges
}
