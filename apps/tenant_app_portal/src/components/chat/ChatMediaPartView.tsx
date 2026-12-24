import { Download, Paperclip } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useChatMediaDownload, useChatMediaObjectUrl } from '@/hooks/useChatMedia'
import type { MediaContentPart } from '@/types'
import './workbenchChatI18n'

interface ReadyMediaProps {
  threadId: string
  mediaId: string
  filename: string
}

function MediaDownload({ threadId, mediaId, filename }: ReadyMediaProps) {
  const { t } = useTranslation()
  const { download, state } = useChatMediaDownload(threadId, mediaId, filename)
  return (
    <div>
      <button
        type="button"
        className="inline-flex max-w-full items-center gap-1.5 rounded-md border border-primary-foreground/25 px-2 py-1 text-xs hover:bg-primary-foreground/15 focus-visible:outline focus-visible:outline-primary-foreground"
        aria-label={t('workbench.downloadMedia', { filename })}
        disabled={state === 'loading'}
        onClick={() => void download()}
      >
        <Download className="h-3.5 w-3.5 shrink-0" />
        <span className="truncate">{filename}</span>
      </button>
      {state === 'loading' ? (
        <p className="mt-1 text-xs" role="status">
          {t('workbench.mediaDownloading')}
        </p>
      ) : null}
      {state === 'failed' ? (
        <p className="mt-1 text-xs" role="alert">
          {t('workbench.mediaDownloadFailed')}
        </p>
      ) : null}
    </div>
  )
}

function ImagePreview({ threadId, mediaId, filename }: ReadyMediaProps) {
  const { t } = useTranslation()
  const objectUrl = useChatMediaObjectUrl(threadId, mediaId)
  const [unreadableUrl, setUnreadableUrl] = useState<string>()
  const previewFailed =
    objectUrl === null || (objectUrl !== undefined && objectUrl === unreadableUrl)
  return (
    <div className="mb-1">
      {objectUrl && objectUrl !== unreadableUrl ? (
        <img
          src={objectUrl}
          alt={filename}
          className="max-h-64 max-w-full rounded-md object-contain"
          onError={() => setUnreadableUrl(objectUrl)}
        />
      ) : (
        <p className="text-xs" role="status">
          {t(previewFailed ? 'workbench.mediaPreviewFailed' : 'workbench.mediaLoading')}
        </p>
      )}
    </div>
  )
}

function AudioPlayer({ threadId, mediaId, filename }: ReadyMediaProps) {
  const { t } = useTranslation()
  const objectUrl = useChatMediaObjectUrl(threadId, mediaId)
  const [unplayableUrl, setUnplayableUrl] = useState<string>()
  if (!objectUrl || objectUrl === unplayableUrl) {
    return (
      <p className="mb-1 text-xs" role="status">
        {t(objectUrl === undefined ? 'workbench.mediaLoading' : 'workbench.audioPlaybackFailed')}
      </p>
    )
  }
  return (
    <audio
      className="mb-1 max-w-full"
      aria-label={t('workbench.playAudio', { filename })}
      controls
      preload="metadata"
      src={objectUrl}
      onError={() => setUnplayableUrl(objectUrl)}
    />
  )
}

export default function ChatMediaPartView({
  part,
  threadId,
}: {
  part: MediaContentPart
  threadId?: string
}) {
  const { t } = useTranslation()
  if (!threadId || !part.media_id || part.status === 'failed' || part.status === 'unavailable') {
    return (
      <div className="flex items-center gap-1.5 break-all text-xs">
        <Paperclip className="h-3.5 w-3.5 shrink-0" />
        <span>{part.filename}</span>
        <span className="opacity-90">{t('workbench.mediaUnavailable')}</span>
      </div>
    )
  }
  const media = { threadId, mediaId: part.media_id, filename: part.filename }
  return (
    <div className="min-w-0">
      {part.type === 'image' ? <ImagePreview {...media} /> : null}
      {part.type === 'audio' ? <AudioPlayer {...media} /> : null}
      <MediaDownload {...media} />
      {part.type === 'audio' && part.transcript ? (
        <details className="mt-1 text-xs">
          <summary className="cursor-pointer rounded-sm focus-visible:outline">
            {t('workbench.audioTranscript')}
          </summary>
          <p className="mt-1 whitespace-pre-wrap break-words">{part.transcript}</p>
        </details>
      ) : null}
    </div>
  )
}
