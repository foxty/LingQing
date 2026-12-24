import { Download, Paperclip } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useChatMediaDownload, useChatMediaObjectUrl } from '@/hooks/useChatMedia'
import type { MediaContentPart } from '@/types'
import { cn } from '@/lib/utils'
import './workbenchChatI18n'
import { HUMAN_MESSAGE_IMAGE_PLACEHOLDER, HUMAN_MESSAGE_MEDIA_DOWNLOAD } from './humanMessageStyles'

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
        className={HUMAN_MESSAGE_MEDIA_DOWNLOAD}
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

/** Keep inline chat images from stretching the human-message bubble or column. */
const MESSAGE_IMAGE_FRAME_CLASS = 'mb-1 w-full max-w-[min(100%,20rem)] overflow-hidden rounded-md'
const MESSAGE_IMAGE_CLASS = cn(
  'block h-auto w-full max-h-[min(16rem,50vh)] max-w-full rounded-md object-contain',
  HUMAN_MESSAGE_IMAGE_PLACEHOLDER
)

function ImagePreview({ threadId, mediaId, filename }: ReadyMediaProps) {
  const { t } = useTranslation()
  const objectUrl = useChatMediaObjectUrl(threadId, mediaId)
  const [unreadableUrl, setUnreadableUrl] = useState<string>()
  const previewFailed =
    objectUrl === null || (objectUrl !== undefined && objectUrl === unreadableUrl)
  return (
    <div className={MESSAGE_IMAGE_FRAME_CLASS}>
      {objectUrl && objectUrl !== unreadableUrl ? (
        <img
          src={objectUrl}
          alt={filename}
          className={MESSAGE_IMAGE_CLASS}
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
