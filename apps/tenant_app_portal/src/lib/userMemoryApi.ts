import api from './api'

export type UserMemoryKind = 'fact' | 'preference' | 'playbook' | 'guardrail' | 'anti_pattern'

export interface UserMemoryItem {
  id: number
  kind: UserMemoryKind
  content: string
  structured: Record<string, unknown> | null
  confidence: number
  status: string
  source: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

export interface UserMemoryListResponse {
  items: UserMemoryItem[]
  total: number
}

export async function listUserMemories(): Promise<UserMemoryListResponse> {
  const { data } = await api.get<UserMemoryListResponse>('/auth/profile/memories')
  return data
}

export async function deleteUserMemory(itemId: number): Promise<void> {
  await api.delete(`/auth/profile/memories/${itemId}`)
}

export async function editUserMemory(itemId: number, content: string): Promise<UserMemoryItem> {
  const { data } = await api.patch<UserMemoryItem>(`/auth/profile/memories/${itemId}`, { content })
  return data
}
