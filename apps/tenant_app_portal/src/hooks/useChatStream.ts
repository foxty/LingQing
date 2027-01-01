import { useCallback, useEffect, useRef, useState } from 'react'
import { handleSSEStream, HttpStreamError, type SSEMessage } from '@/lib/sse'
import { applyToolEnd, applyToolStart, shouldResetStreamOnThreadChange } from '@/lib/chatStream'
import type { StreamingToolCallState } from '@/lib/chatTurns'
import type { Message } from '@/types'

interface StreamRequest {
  token: string
  body: Record<string, unknown>
}

interface UseChatStreamOptions {
  threadId: string | null
  onEvent?: (data: SSEMessage, threadId: string) => void | Promise<void>
}

export function useChatStream({ threadId, onEvent }: UseChatStreamOptions) {
  const [optimisticMessage, setOptimisticMessage] = useState<Message | null>(null)
  const [isStreaming, setIsStreaming] = useState(false)
  const [streamingContent, setStreamingContent] = useState('')
  const [streamingToolCalls, setStreamingToolCalls] = useState<StreamingToolCallState[]>([])
  const streamingToolCallsRef = useRef<StreamingToolCallState[]>([])
  const streamingToolCallSeqRef = useRef(0)
  const streamAbortRef = useRef<AbortController | null>(null)
  const streamThreadIdRef = useRef<string | null>(null)
  const isStreamingRef = useRef(false)
  const onEventRef = useRef(onEvent)

  onEventRef.current = onEvent

  const resetStreamState = useCallback(() => {
    streamThreadIdRef.current = null
    isStreamingRef.current = false
    setIsStreaming(false)
    setStreamingContent('')
    setStreamingToolCalls([])
    streamingToolCallsRef.current = []
    setOptimisticMessage(null)
  }, [])

  const failStream = useCallback((content: string) => {
    streamThreadIdRef.current = null
    isStreamingRef.current = false
    setOptimisticMessage({
      role: 'ai',
      content,
      timestamp: new Date().toISOString(),
    })
    setIsStreaming(false)
    setStreamingContent('')
    setStreamingToolCalls([])
    streamingToolCallsRef.current = []
  }, [])

  const beginStream = useCallback(
    (optimisticHuman?: Message, activeThreadId?: string | null) => {
      streamThreadIdRef.current = activeThreadId ?? threadId
      isStreamingRef.current = true
      setIsStreaming(true)
      setOptimisticMessage(optimisticHuman ?? null)
      setStreamingContent('')
      setStreamingToolCalls([])
      streamingToolCallsRef.current = []
      streamingToolCallSeqRef.current = 0
      streamAbortRef.current?.abort()
      const abortController = new AbortController()
      streamAbortRef.current = abortController
      return abortController
    },
    [threadId]
  )

  const runStream = useCallback(
    async (request: StreamRequest, activeThreadId: string, abortController: AbortController) => {
      let accumulatedContent = ''
      let completed = false
      let eventWork = Promise.resolve()
      const emit = (event: SSEMessage) => {
        if (abortController.signal.aborted) return
        eventWork = eventWork
          .then(() => {
            if (!abortController.signal.aborted) return onEventRef.current?.(event, activeThreadId)
          })
          .catch((error) => {
            console.error('Could not update chat after stream event:', error)
          })
      }

      await handleSSEStream({
        url: '/chat/stream',
        signal: abortController.signal,
        body: request.body,
        token: request.token,
        onMessage: (data: SSEMessage) => {
          if (abortController.signal.aborted) return
          switch (data.type) {
            case 'token': {
              if (data.content) {
                accumulatedContent += data.content
                setStreamingContent(accumulatedContent)
              }
              break
            }
            case 'tool_start': {
              setStreamingToolCalls((prev) => {
                const next = applyToolStart(
                  prev,
                  `stream-tool-${streamingToolCallSeqRef.current++}`,
                  data.tool_name || 'tool'
                )
                streamingToolCallsRef.current = next
                return next
              })
              break
            }
            case 'tool_end': {
              setStreamingToolCalls((prev) => {
                const next = applyToolEnd(
                  prev,
                  data.tool_name || 'tool',
                  `stream-tool-${streamingToolCallSeqRef.current++}`
                )
                streamingToolCallsRef.current = next
                return next
              })
              break
            }
            case 'done':
            case 'error':
            case 'cancelled':
              completed = true
              emit(data)
              return
            default:
              emit(data)
              return
          }
        },
        onError: (error: Error) => {
          console.error('Streaming error:', error)
          const code = error instanceof HttpStreamError ? error.code : undefined
          emit({ type: 'error', message: error.message, error_code: code })
        },
        onComplete: () => {
          if (!completed) emit({ type: 'error', message: '' })
        },
      })
      await eventWork
    },
    []
  )

  const runHitlResumeStream = useCallback(
    async (
      proposalId: string,
      activeThreadId: string,
      token: string,
      abortController: AbortController
    ) => {
      let accumulatedContent = ''

      await handleSSEStream({
        url: `/hitl/approvals/${encodeURIComponent(proposalId)}/resume-stream`,
        body: {},
        signal: abortController.signal,
        token,
        onMessage: (data: SSEMessage) => {
          switch (data.type) {
            case 'token': {
              if (data.content) {
                accumulatedContent += data.content
                setStreamingContent(accumulatedContent)
              }
              break
            }
            case 'tool_start': {
              setStreamingToolCalls((prev) => {
                const next = applyToolStart(
                  prev,
                  `stream-tool-${streamingToolCallSeqRef.current++}`,
                  data.tool_name || 'tool'
                )
                streamingToolCallsRef.current = next
                return next
              })
              break
            }
            case 'tool_end': {
              setStreamingToolCalls((prev) => {
                const next = applyToolEnd(
                  prev,
                  data.tool_name || 'tool',
                  `stream-tool-${streamingToolCallSeqRef.current++}`
                )
                streamingToolCallsRef.current = next
                return next
              })
              break
            }
            case 'done':
              break
            default:
              break
          }
          void onEventRef.current?.(data, activeThreadId)
        },
      })
    },
    []
  )

  useEffect(() => {
    if (
      !shouldResetStreamOnThreadChange(threadId, streamThreadIdRef.current, isStreamingRef.current)
    ) {
      return
    }
    streamAbortRef.current?.abort()
    streamAbortRef.current = null
    resetStreamState()
  }, [threadId, resetStreamState])

  useEffect(() => () => streamAbortRef.current?.abort(), [])

  const abortActiveStream = useCallback(() => {
    streamAbortRef.current?.abort()
    streamAbortRef.current = null
  }, [])

  return {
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
  }
}
