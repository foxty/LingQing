/**
 * Chat API Service
 * Handles all chat and metrics-related API calls
 */

import api from './api'
import type { AgentRunStatus } from '@/lib/agentRunStatus'
import type { Message } from '@/types'

export interface ChatHistoryResponse {
  thread_id: string
  tenant_id: number
  agent_id: number
  user_id: number
  username: string
  total_rounds: number
  messages: Message[]
  message_count: number
  next_before_created_at?: string | null
  next_before_id?: number | null
  next_before_session_id?: string | null
  has_more?: boolean
}

export interface SessionThinkingMetrics {
  thinking_effort_requested?: string
  thinking_effort?: string
  supports_thinking?: boolean
  thinking_request?: Record<string, unknown> | null
  thinking_evidence?: string
  reasoning_tokens?: number
  thinking_content_blocks?: number
}

export interface SessionMetrics {
  session_id: string
  total_tokens: {
    input_tokens: number
    output_tokens: number
    total_tokens: number
  }
  duration_ms: number
  llm_call_count: number
  tool_call_count: number
  start_time: string
  end_time: string
  thinking?: SessionThinkingMetrics | null
}

export interface ToolCallMetrics {
  tool_call_id: string
  tool_name: string
  status: 'success' | 'error'
  duration_ms: number
  input_size?: number
  output_size?: number
  start_time: string
  end_time: string
}

export interface SessionToolCallsResponse {
  session_id: string
  tool_calls: ToolCallMetrics[]
}

export {
  ACTIVE_AGENT_RUN_STATUSES,
  AGENT_RUN_STATUS,
  isActiveRunStatus,
  type AgentRunStatus,
  type TriggerAgentRunSummary,
} from '@/lib/agentRunStatus'

export interface PendingHitlInfo {
  proposal_id: string
  tool_name: string
  session_id?: string | null
}

export interface ActiveRunResponse {
  run_id?: string | null
  session_id?: string | null
  run_status?: AgentRunStatus | null
  pending_hitl?: PendingHitlInfo | null
}

/** Poll in-progress agent work (idle when ``run_id`` is null). */
export async function getActiveRun(threadId: string): Promise<ActiveRunResponse> {
  const response = await api.get<ActiveRunResponse>(`/threads/${threadId}/active-run`)
  return response.data
}

export interface CancelAgentRunResponse {
  run_id: string
  status: 'cancelled'
}

export async function cancelAgentRun(
  threadId: string,
  runId: string
): Promise<CancelAgentRunResponse> {
  const response = await api.post<CancelAgentRunResponse>(
    `/threads/${threadId}/agent-runs/${encodeURIComponent(runId)}/cancel`
  )
  return response.data
}

/**
 * Get chat history (messages) for a thread
 */
export async function getThreadHistory(
  threadId: string,
  params: {
    sessionLimit?: number
    beforeSessionId?: string
    includeToolMessages?: boolean
  } = {}
): Promise<ChatHistoryResponse> {
  const response = await api.get<ChatHistoryResponse>(`/threads/${threadId}/messages`, {
    params: {
      session_limit: params.sessionLimit ?? 5,
      before_session_id: params.beforeSessionId,
      include_tool_messages: params.includeToolMessages,
    },
  })
  return response.data
}

/**
 * Get aggregated metrics for a session
 */
export async function getSessionMetrics(sessionId: string): Promise<SessionMetrics> {
  const response = await api.get<SessionMetrics>(`/chat/metrics/session/${sessionId}`)
  return response.data
}

export interface ThinkingEffortOption {
  name: string
  value: string
}

export interface WorkbenchModelOption {
  profile_id: number
  name: string
  model_id: string
}

export interface ThinkingEffortControl {
  enabled: boolean
  options: ThinkingEffortOption[]
  default_value: string
  model_id: string
  profile_name: string
  agent_model_profile_id: number | null
  effective_model_profile_id: number
  model_options: WorkbenchModelOption[]
}

export async function fetchThinkingEffortControl(
  agentId: number,
  modelProfileId?: number
): Promise<ThinkingEffortControl> {
  const response = await api.get<ThinkingEffortControl>('/chat/thinking-effort-control', {
    params: {
      agent_id: agentId,
      ...(modelProfileId !== undefined ? { model_profile_id: modelProfileId } : {}),
    },
  })
  return response.data
}

/**
 * Get all tool calls for a session
 */
export async function getSessionToolCalls(sessionId: string): Promise<SessionToolCallsResponse> {
  const response = await api.get<SessionToolCallsResponse>(
    `/chat/metrics/session/${sessionId}/tools`
  )
  return response.data
}

/**
 * Get detailed metrics for a specific tool call
 */
export async function getToolCallMetrics(
  toolCallId: string,
  sessionId: string
): Promise<ToolCallMetrics> {
  const response = await api.get<ToolCallMetrics>(
    `/chat/metrics/tool/${toolCallId}?session_id=${sessionId}`
  )
  return response.data
}

/**
 * Lazy load tool call detail from thread history by tool_call_id.
 *
 * Since history rendering can skip tool messages, this helper searches paginated
 * thread messages only when user requests details.
 */
export async function getToolCallDetail(
  threadId: string,
  toolCallId: string,
  sessionId?: string
): Promise<Message | null> {
  try {
    const response = await api.get<Message>(`/threads/${threadId}/tool-calls/${toolCallId}`, {
      params: {
        session_id: sessionId,
      },
    })
    return response.data
  } catch {
    return null
  }
}
