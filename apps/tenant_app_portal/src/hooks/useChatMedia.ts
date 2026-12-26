import { useEffect, useRef, useState } from 'react'
import { getChatMedia } from '@/lib/chatMediaApi'

export function loadChatMediaObjectUrl(
  threadId: string,
  mediaId: string,
  onResult: (url: string | null) => void
) {
  const controller = new AbortController()
  let url: string | undefined
  void getChatMedia(threadId, mediaId, controller.signal)
    .then((blob) => {
      if (controller.signal.aborted) return
      url = URL.createObjectURL(blob)
      onResult(url)
    })
    .catch(() => {
      if (!controller.signal.aborted) onResult(null)
    })
  return () => {
    controller.abort()
    if (url) {
      URL.revokeObjectURL(url)
      url = undefined
    }
  }
}

export function useChatMediaObjectUrl(threadId: string, mediaId: string) {
  const [result, setResult] = useState<{ key: string; url: string | null }>()
  const key = JSON.stringify([threadId, mediaId])
  useEffect(
    () => loadChatMediaObjectUrl(threadId, mediaId, (url) => setResult({ key, url })),
    [key, mediaId, threadId]
  )

  return result?.key === key ? result.url : undefined
}

export function useChatMediaDownload(threadId: string, mediaId: string, filename: string) {
  const [state, setState] = useState<'idle' | 'loading' | 'failed'>('idle')
  const request = useRef<AbortController | null>(null)

  useEffect(
    () => () => {
      request.current?.abort()
      request.current = null
    },
    [mediaId, threadId]
  )

  const download = async () => {
    if (request.current) return
    const controller = new AbortController()
    request.current = controller
    setState('loading')
    try {
      const blob = await getChatMedia(threadId, mediaId, controller.signal)
      if (controller.signal.aborted) return
      const url = URL.createObjectURL(blob)
      try {
        const anchor = document.createElement('a')
        anchor.href = url
        anchor.download = filename
        anchor.click()
      } finally {
        // Leave the URL available long enough for the native download to begin.
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
      setState('idle')
    } catch {
      if (!controller.signal.aborted) setState('failed')
    } finally {
      if (request.current === controller) request.current = null
    }
  }
  return { download, state }
}
