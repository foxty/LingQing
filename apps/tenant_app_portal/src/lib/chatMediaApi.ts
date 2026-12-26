import { api } from '@/lib/api'
import type { CatalogAgent } from '@/lib/agentsApi'
import type { MediaContentPart } from '@/types'

export type UploadedChatMedia = MediaContentPart & { media_id: string; status: 'ready' }

export type AgentImageAttachmentWarning = 'imageToolOnly' | 'imageUnavailable'

/** Tools-only MVP: composer hint when the user attaches an image. */
export function agentImageAttachmentWarning(
  agent?: Pick<CatalogAgent, 'chat_media_enabled'> | null
): AgentImageAttachmentWarning | undefined {
  if (!agent) {
    return undefined
  }
  return agent.chat_media_enabled ? 'imageToolOnly' : 'imageUnavailable'
}

const threadMediaPath = (threadId: string) => `/threads/${encodeURIComponent(threadId)}/chat-media`

export async function uploadChatMedia(
  threadId: string,
  file: File,
  signal?: AbortSignal
): Promise<UploadedChatMedia> {
  const form = new FormData()
  form.append('file', file)
  const response = await api.postForm<UploadedChatMedia>(threadMediaPath(threadId), form, {
    signal,
  })
  return response.data
}

export async function getChatMedia(
  threadId: string,
  mediaId: string,
  signal?: AbortSignal
): Promise<Blob> {
  const response = await api.get<Blob>(
    `${threadMediaPath(threadId)}/${encodeURIComponent(mediaId)}`,
    { responseType: 'blob', signal }
  )
  return response.data
}
