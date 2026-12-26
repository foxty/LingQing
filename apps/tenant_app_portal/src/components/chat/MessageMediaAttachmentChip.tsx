import AttachmentChip from './AttachmentChip'
import { ATTACHMENT_CHIP_THUMB_CLASS } from './attachmentChipStyles'
import MediaChipThumbnail from './MediaChipThumbnail'
import MediaDownloadIconButton from './MediaDownloadIconButton'
import MediaKindIcon from './MediaKindIcon'
import { cn } from '@/lib/utils'
import { Paperclip } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useChatMediaObjectUrl } from '@/hooks/useChatMedia'
import type { MediaContentPart } from '@/types'
import './workbenchChatI18n'

function ImageCoverThumb({
  threadId,
  mediaId,
  filename,
}: {
  threadId: string
  mediaId: string
  filename: string
}) {
  const { t } = useTranslation()
  const objectUrl = useChatMediaObjectUrl(threadId, mediaId)
  if (objectUrl) {
    return <MediaChipThumbnail src={objectUrl} alt={filename} />
  }
  if (objectUrl === null) {
    return (
      <span
        className={cn(
          ATTACHMENT_CHIP_THUMB_CLASS,
          'flex items-center justify-center text-[10px] text-muted-foreground'
        )}
        title={t('workbench.mediaPreviewFailed')}
      >
        !
      </span>
    )
  }
  return <MediaKindIcon kind="image" />
}

export default function MessageMediaAttachmentChip({
  part,
  threadId,
}: {
  part: MediaContentPart
  threadId?: string
}) {
  const { t } = useTranslation()
  if (!threadId || !part.media_id || part.status === 'failed' || part.status === 'unavailable') {
    return (
      <AttachmentChip
        variant="message"
        label={
          <>
            <span className="truncate">{part.filename}</span>
            <span className="font-normal text-muted-foreground">
              {t('workbench.mediaUnavailable')}
            </span>
          </>
        }
        title={part.filename}
        leading={<Paperclip className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden />}
      />
    )
  }

  const media = { threadId, mediaId: part.media_id, filename: part.filename }
  const kind = part.type === 'image' ? 'image' : part.type === 'audio' ? 'audio' : 'file'
  const leading =
    part.type === 'image' ? <ImageCoverThumb {...media} /> : <MediaKindIcon kind={kind} />

  return (
    <AttachmentChip
      variant="message"
      label={part.filename}
      title={part.filename}
      leading={leading}
      trailing={
        <MediaDownloadIconButton
          threadId={threadId}
          mediaId={part.media_id}
          filename={part.filename}
        />
      }
    />
  )
}

export function MessageAudioAttachmentSupplement({
  part,
  threadId,
}: {
  part: MediaContentPart
  threadId?: string
}) {
  const { t } = useTranslation()
  const readyAudio =
    part.type === 'audio' && Boolean(threadId && part.media_id) && part.status === 'ready'
  const mediaId = readyAudio ? part.media_id! : ''
  const activeThreadId = readyAudio && threadId ? threadId : ''
  const objectUrl = useChatMediaObjectUrl(activeThreadId, mediaId)
  if (!readyAudio) {
    return null
  }
  return (
    <div className="flex w-full min-w-0 flex-col gap-1">
      {objectUrl ? (
        <audio
          className="h-9 max-w-full min-w-0"
          aria-label={t('workbench.playAudio', { filename: part.filename })}
          controls
          preload="metadata"
          src={objectUrl}
        />
      ) : (
        <p className="text-xs text-muted-foreground" role="status">
          {t(objectUrl === null ? 'workbench.audioPlaybackFailed' : 'workbench.mediaLoading')}
        </p>
      )}
      {part.transcript ? (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer rounded-sm focus-visible:outline">
            {t('workbench.audioTranscript')}
          </summary>
          <p className="mt-1 whitespace-pre-wrap break-words text-foreground">{part.transcript}</p>
        </details>
      ) : null}
    </div>
  )
}
