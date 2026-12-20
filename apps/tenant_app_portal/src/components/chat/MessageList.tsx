import { useMemo, type ReactNode } from 'react'
import { Message } from '@/types'
import HumanMessage from './HumanMessage'
import AiTurnMessage from './AiTurnMessage'
import { AiTurn, buildMessageRenderItems, type MessageRenderItem } from '@/lib/chatTurns'
import { useHitlStatusMap } from '@/hooks/useHitlStatusMap'

interface MessageListProps {
  messages: Message[]
  threadId?: string
  streamingTurn?: AiTurn | null
  wideChatMeasure?: boolean
  onHitlApprovedContinue?: (proposalId: string) => void | Promise<void>
  onHitlRejected?: (proposalId: string) => void | Promise<void>
}

export default function MessageList({
  messages,
  threadId,
  streamingTurn,
  wideChatMeasure = false,
  onHitlApprovedContinue,
  onHitlRejected,
}: MessageListProps) {
  const { data: hitlStatusMap } = useHitlStatusMap(messages)
  const renderItems = buildMessageRenderItems(messages, hitlStatusMap)
  const activeTurnKey =
    [...renderItems]
      .reverse()
      .find((item) => item.type === 'ai-turn' && item.turn.hasPendingApproval)?.key || null

  const lastAiTurnKey = useMemo(() => {
    if (streamingTurn) {
      return null
    }
    for (let i = renderItems.length - 1; i >= 0; i -= 1) {
      const item = renderItems[i]
      if (item.type === 'ai-turn') {
        return item.key
      }
    }
    return null
  }, [renderItems, streamingTurn])

  const renderItem = (item: MessageRenderItem) => {
    if (item.type === 'human') {
      return (
        <div key={item.key} data-message-key={item.key}>
          <HumanMessage message={item.message} wideChatMeasure={wideChatMeasure} />
        </div>
      )
    }
    if (item.type === 'ai-turn') {
      return (
        <div key={item.key} data-message-key={item.key}>
          <AiTurnMessage
            turn={item.turn}
            threadId={threadId}
            defaultProcessOpen={item.key === activeTurnKey}
            expandFinalMessageByDefault={item.key === lastAiTurnKey}
            wideChatMeasure={wideChatMeasure}
            onHitlApprovedContinue={onHitlApprovedContinue}
            onHitlRejected={onHitlRejected}
          />
        </div>
      )
    }
    return null
  }

  const groupedNodes: ReactNode[] = []
  let index = 0
  let turnGroupIndex = 0
  while (index < renderItems.length) {
    const item = renderItems[index]
    if (item.type === 'human') {
      const groupItems: MessageRenderItem[] = [item]
      index += 1
      while (index < renderItems.length && renderItems[index].type === 'ai-turn') {
        groupItems.push(renderItems[index])
        index += 1
      }
      const groupKey = `turn-group-${turnGroupIndex}-${item.key}`
      turnGroupIndex += 1
      groupedNodes.push(
        <section key={groupKey} className="space-y-4" aria-label="conversation turn">
          {groupItems.map((groupItem) => renderItem(groupItem))}
        </section>
      )
      continue
    }
    groupedNodes.push(renderItem(item))
    index += 1
  }

  return (
    <>
      {groupedNodes}

      {streamingTurn && (
        <AiTurnMessage
          key="streaming-turn"
          turn={streamingTurn}
          threadId={threadId}
          defaultProcessOpen
          expandFinalMessageByDefault
          isStreaming
          wideChatMeasure={wideChatMeasure}
          onHitlApprovedContinue={onHitlApprovedContinue}
          onHitlRejected={onHitlRejected}
        />
      )}
    </>
  )
}
