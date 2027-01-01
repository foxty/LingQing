import { useCallback, useEffect, useRef, useState } from 'react'
import { uploadChatMedia, type UploadedChatMedia } from '@/lib/chatMediaApi'
import { chatMediaAcceptExtensionsLabel, fileMatchesChatMediaAccept } from '@/lib/chatMediaAllowed'
import { getChatMediaUploadErrorMessage } from '@/lib/chatMediaUploadError'
import type { AttachedArtifact } from '@/types'

export type DraftAttachment = { id: number; filename: string } & (
  | { state: 'uploading'; file: File }
  | { state: 'failed'; error: string; file: File }
  | { state: 'ready'; media: UploadedChatMedia }
)

interface WorkbenchDraft {
  input: string
  resources: AttachedArtifact[]
  attachments: DraftAttachment[]
  submitting: boolean
}

const EMPTY_DRAFT: WorkbenchDraft = {
  input: '',
  resources: [],
  attachments: [],
  submitting: false,
}

type Translate = (key: string, options?: Record<string, unknown>) => string

export function useWorkbenchDraft(
  draftKey: string,
  ensureThread: () => Promise<string>,
  t: Translate,
  options?: { accept?: string }
) {
  const accept = options?.accept?.trim() ?? ''
  const uploadErrorMessage = t('workbench.mediaUploadFailed')
  const [drafts, setDrafts] = useState<Record<string, WorkbenchDraft>>({})
  const nextId = useRef(0)
  const uploads = useRef(new Map<number, AbortController>())
  const draft = drafts[draftKey] ?? EMPTY_DRAFT

  const update = useCallback(
    (apply: (current: WorkbenchDraft) => WorkbenchDraft) => {
      setDrafts((current) => ({
        ...current,
        [draftKey]: apply(current[draftKey] ?? EMPTY_DRAFT),
      }))
    },
    [draftKey]
  )

  useEffect(() => {
    const activeUploads = uploads.current
    return () => {
      activeUploads.forEach((controller) => controller.abort())
      activeUploads.clear()
    }
  }, [])

  const upload = (file: File, id = ++nextId.current) => {
    if (uploads.current.has(id)) return
    if (accept && !fileMatchesChatMediaAccept(file, accept)) {
      const attachment = { id, filename: file.name }
      update((current) => ({
        ...current,
        attachments: [
          ...current.attachments,
          {
            ...attachment,
            state: 'failed',
            error: t('workbench.mediaUploadUnsupportedType', {
              extensions: chatMediaAcceptExtensionsLabel(accept),
            }),
            file,
          },
        ],
      }))
      return
    }
    const controller = new AbortController()
    uploads.current.set(id, controller)
    const attachment = { id, filename: file.name }
    update((current) => {
      const uploading: DraftAttachment = { ...attachment, state: 'uploading', file }
      return {
        ...current,
        attachments: current.attachments.some((item) => item.id === id)
          ? current.attachments.map((item) => (item.id === id ? uploading : item))
          : [...current.attachments, uploading],
      }
    })
    const finish = (result: DraftAttachment) => {
      if (controller.signal.aborted) return
      update((current) => ({
        ...current,
        attachments: current.attachments.map((item) => (item.id === id ? result : item)),
      }))
    }
    void (async () => {
      try {
        const threadId = await ensureThread()
        if (controller.signal.aborted) return
        const media = await uploadChatMedia(threadId, file, controller.signal)
        finish({ id, filename: media.filename, state: 'ready', media })
      } catch (error) {
        finish({
          ...attachment,
          state: 'failed',
          error: getChatMediaUploadErrorMessage(error, t, uploadErrorMessage),
          file,
        })
      } finally {
        if (uploads.current.get(id) === controller) uploads.current.delete(id)
      }
    })()
  }

  const removeAttachment = (id: number) => {
    uploads.current.get(id)?.abort()
    uploads.current.delete(id)
    update((current) => ({
      ...current,
      attachments: current.attachments.filter((item) => item.id !== id),
    }))
  }

  return {
    draft,
    update,
    upload,
    removeAttachment,
  }
}
