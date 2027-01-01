// ============================================================================
// Frontend Types (camelCase - for internal use)
// ============================================================================

import type { TriggerAgentRunSummary } from '@/lib/agentRunStatus'

export type { TriggerAgentRunSummary }

export interface User {
  id: number // User ID from database
  username: string
  role: 'admin' | 'member' | 'viewer'
  tenantId: number // Changed from string to number (database ID)
  tenantName: string // Tenant display name
}

export interface MessageFeedback {
  message_id: string
  rating: 'positive' | 'negative'
  comment?: string | null
  source?: 'portal' | 'slack'
  created_at?: string
  updated_at?: string
}

export type ChatMediaType = 'file' | 'image' | 'audio'

export interface MediaContentPart {
  type: ChatMediaType
  media_id?: string | null
  filename: string
  mime_type: string
  status?: 'ready' | 'failed' | 'unavailable' | null
  transcript?: string | null
}

export type ContentPart =
  | { type: 'text'; text: string }
  | ({ type: 'artifact'; inaccessible?: boolean | null } & Pick<AttachedArtifact, 'artifact_id'> &
      Partial<Omit<AttachedArtifact, 'artifact_id'>>)
  | MediaContentPart

export interface Message {
  message_id?: string
  /** Portal-only key to preserve the optimistic row when history arrives. */
  clientRenderKey?: string
  role: 'human' | 'ai' | 'tool' | 'system' // Aligned with LangChain's standard naming
  content: string
  content_parts?: ContentPart[] | null
  feedback?: MessageFeedback
  timestamp?: string
  tool_calls?: Array<{
    // LangChain parsed format (stored in dedicated field)
    id: string
    name: string
    args: Record<string, any>
    type?: string
  }>
  tool_call_id?: string // For tool messages (results)
  session_id?: string // For linking to observability metrics
  metrics?: SessionMetrics | ToolCallMetrics // Loaded metrics (session-level for AI, tool-level for tool messages)
  additional_kwargs?: {
    hitl?: HitlPayload
    [key: string]: any
  } // Provider-specific extras
  /** Runs for this human message (history/timeline read projection). */
  trigger_runs?: TriggerAgentRunSummary[]
  message_metadata?: {
    // System metadata (NOT sent to LLM)
    visibility?: 'internal' | 'public'
    capability_id?: string
    capability_name?: string
    sub_agent_id?: string // ID of the sub-agent that generated this message
    content_parts?: ContentPart[] | null
    attached_artifacts?: AttachedArtifact[]
    /** @deprecated Legacy key; use attached_artifacts */
    context_resources?: AttachedArtifact[]
    [key: string]: any
  }
  artifact_id?: number // Optional artifact ID (ThreadArtifact.id) for context
  artifact?: Artifact // Optional resolved artifact for display
}

export interface HitlPayload {
  type?: 'approval_request' | 'approval_result'
  proposal_id: string
  version?: number
  status?: 'pending' | 'approved' | 'rejected' | 'expired' | 'executed' | 'cancelled'
  title?: string
  summary?: string
  risk_level?: string
  tool_name?: string
  args_preview?: Record<string, any>
  actions?: string[]
  expires_at?: string
}

export interface SessionThinkingMetrics {
  thinking_effort_requested?: string
  thinking_effort?: string
  supports_thinking?: boolean
  thinking_request?: Record<string, unknown> | null
  thinking_evidence?: 'usage' | 'content_blocks' | 'none' | string
  reasoning_tokens?: number
  thinking_content_blocks?: number
  thinking_effort_none_disables?: boolean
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
  model_usage?: Record<string, { calls: number; tokens: number }>
  thinking?: SessionThinkingMetrics | null
  status?: string
  error_count?: number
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
  error_message?: string
}

export type DocumentStatus = 'processing' | 'active' | 'failed' | 'deleted'

export type VectorStatus =
  | 'pending'
  | 'indexing'
  | 'indexed'
  | 'stale'
  | 'failed'
  | 'permanent_failed'

export type DocumentIntakeSource = 'upload' | 'drive_sync'

export interface Document {
  id: number
  filename: string
  filePath: string
  uploadDate: string
  fileSize: number
  tenantId: number
  status?: DocumentStatus
  ownerUsername?: string
  fileHash?: string
  vectorStatus?: VectorStatus
  lastVectorSyncedAt?: string
  lastVectorSyncError?: string
  sourceParser?: string
  parsedAt?: string
  parseError?: string
  updatedAt?: string
  intakeSource?: DocumentIntakeSource
  externalFileId?: string
}

export interface Agent {
  agentId: number
  name: string
  description: string
  tags: string[]
  exampleQuestions: string[]
}

export interface Stats {
  totalDocuments: number
  activeAgents: number
}

export interface ChatThread {
  id: string
  tenantId: number
  userId: number
  agentId: number
  title: string | null
  messageCount: number
  createdAt: string
  updatedAt: string
}

// ============================================================================
// API Types (snake_case - matches backend API)
// ============================================================================

export interface ApiUser {
  id: number // User ID from database
  username: string
  role: 'admin' | 'member' | 'viewer'
  tenant_id: number // Changed from string to number (database ID)
  tenant_name: string // Tenant display name
  timezone_iana?: string | null
}

export interface ApiLoginRequest {
  username: string // Format: username@tenant-slug (e.g., admin@demo)
  password: string
}

export interface ApiLoginResponse {
  access_token: string
  token_type: string
  user: ApiUser
}

export interface ApiChatRequest {
  tenant_id: number
  agent_id: number
  message: Message
  stream?: boolean
  username?: string
  config?: Record<string, any>
}

export interface ApiChatResponse {
  response: Message
  agent_id: number
  tenant_id: number
}

export interface ApiDocument {
  id: number
  collection_id: number
  filename: string
  file_url: string
  upload_date: string
  file_size: number
  tenant_id: number
  status?: DocumentStatus
  owner_username?: string
  file_hash?: string
  vector_status?: VectorStatus | null
  last_vector_synced_at?: string | null
  last_vector_sync_error?: string | null
  source_parser?: string | null
  parsed_at?: string | null
  parse_error?: string | null
  updated_at?: string
  intake_source?: DocumentIntakeSource
  external_file_id?: string | null
}

export interface ApiAgent {
  id: number
  name: string
  description: string
  tags: string[]
  example_questions: string[]
}

// ============================================================================
// Type Converters (API snake_case ↔ Frontend camelCase)
// ============================================================================

export const convertApiUserToUser = (apiUser: ApiUser): User => ({
  id: apiUser.id,
  username: apiUser.username,
  role: apiUser.role,
  tenantId: apiUser.tenant_id,
  tenantName: apiUser.tenant_name,
})

export const convertApiDocumentToDocument = (apiDoc: ApiDocument): Document => ({
  id: apiDoc.id,
  filename: apiDoc.filename,
  filePath: apiDoc.file_url,
  uploadDate: apiDoc.upload_date,
  fileSize: apiDoc.file_size,
  tenantId: apiDoc.tenant_id,
  ownerUsername: apiDoc.owner_username,
  fileHash: apiDoc.file_hash,
  status: apiDoc.status,
  vectorStatus: apiDoc.vector_status ?? undefined,
  lastVectorSyncedAt: apiDoc.last_vector_synced_at ?? undefined,
  lastVectorSyncError: apiDoc.last_vector_sync_error ?? undefined,
  sourceParser: apiDoc.source_parser ?? undefined,
  parsedAt: apiDoc.parsed_at ?? undefined,
  parseError: apiDoc.parse_error ?? undefined,
  updatedAt: apiDoc.updated_at,
  intakeSource: apiDoc.intake_source ?? 'upload',
  externalFileId: apiDoc.external_file_id ?? undefined,
})

export const convertApiAgentToAgent = (apiAgent: ApiAgent): Agent => ({
  agentId: apiAgent.id,
  name: apiAgent.name,
  description: apiAgent.description,
  tags: apiAgent.tags,
  exampleQuestions: apiAgent.example_questions,
})

// API types for threads
export interface ApiChatThread {
  id: string
  tenant_id: number
  user_id: number
  agent_id: number
  title: string | null
  message_count: number
  created_at: string
  updated_at: string
}

export const convertApiThreadToThread = (apiThread: ApiChatThread): ChatThread => ({
  id: apiThread.id,
  tenantId: apiThread.tenant_id,
  userId: apiThread.user_id,
  agentId: apiThread.agent_id,
  title: apiThread.title,
  messageCount: apiThread.message_count,
  createdAt: apiThread.created_at,
  updatedAt: apiThread.updated_at,
})

/**
 * Artifact type for both streaming and API responses
 * Represents artifacts created within a thread (Dashboard, Chart, Report, etc.)
 */
export interface Artifact {
  type: 'artifact'
  artifact_type: 'dashboard' | 'report' | 'scheduled_task' | 'iframe' | string
  id: number // ThreadArtifact record ID
  resource_id?: number
  url?: string | null
  title: string
  metadata?: Record<string, any>
  created_at?: string // Optional, included in API responses
  owner_username?: string | null
  is_owner?: boolean
  share_permission?: 'read' | 'write' | null
}

// ============================================================================
// Skill Types
// ============================================================================

export interface ApiSkill {
  name: string
  type: SkillType
  description: string
  enabled: boolean
  env_var_keys: string[]
  created_by: string
  created_at: string
  updated_at: string
}

export const SkillType = {
  BUILTIN: 'builtin',
  TENANT: 'tenant',
  PERSONAL: 'personal',
} as const

export type SkillType = (typeof SkillType)[keyof typeof SkillType]

export interface Skill {
  name: string
  type: SkillType
  description: string
  enabled: boolean
  envVarKeys: string[]
  createdBy: string
  createdAt: string
  updatedAt: string
}

export function convertApiSkillToSkill(api: ApiSkill): Skill {
  return {
    name: api.name,
    type: api.type,
    description: api.description,
    enabled: api.enabled,
    envVarKeys: api.env_var_keys,
    createdBy: api.created_by,
    createdAt: api.created_at,
    updatedAt: api.updated_at,
  }
}

/**
 * Artifact attached via @mention in chat (artifact record id, not underlying resource id).
 */
export interface AttachedArtifact {
  artifact_id: number
  artifact_type: string
  title: string
  /** Chip compatibility / legacy persisted metadata */
  resource_type?: string
  resource_id?: number
  subtitle?: string | null
}

/** @deprecated Use AttachedArtifact */
export type ContextResource = AttachedArtifact
