import { api } from '@/lib/api'
import type { MediaContentPart } from '@/types'

export type UploadedChatMedia = MediaContentPart & { media_id: string; status: 'ready' }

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
