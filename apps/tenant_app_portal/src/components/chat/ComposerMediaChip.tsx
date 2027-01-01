import AttachmentChip from './AttachmentChip'
import { ATTACHMENT_CHIP_ICON_BUTTON_CLASS } from './attachmentChipStyles'
import MediaChipThumbnail from './MediaChipThumbnail'
import MediaKindIcon from './MediaKindIcon'
import { Button } from '@/components/ui/button'
import type { DraftAttachment } from '@/hooks/useWorkbenchDraft'
import { isAudioAttachment } from '@/lib/chatAudioRecorder'
import { useChatMediaObjectUrl } from '@/hooks/useChatMedia'
import { useLocalFileObjectUrl } from '@/hooks/useLocalFileObjectUrl'
import { AlertCircle, Loader2, RotateCw, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'

function ReadyImageThumb({
  threadId,
  mediaId,
  filename,
}: {
  threadId: string
  mediaId: string
  filename: string
}) {
  const url = useChatMediaObjectUrl(threadId, mediaId)
  if (url) return <MediaChipThumbnail src={url} alt={filename} />
  return <MediaKindIcon kind="image" />
}

function inferKind(item: DraftAttachment): 'image' | 'file' | 'audio' {
  if (item.state === 'ready') return item.media.type
  if (item.file.type.startsWith('image/')) return 'image'
  if (isAudioAttachment(item.file)) return 'audio'
  return 'file'
}

interface ComposerMediaChipProps {
  item: DraftAttachment
  threadId?: string
  disabled: boolean
  onRemove: () => void
  onRetry?: () => void
}

export default function ComposerMediaChip({
  item,
  threadId,
  disabled,
  onRemove,
  onRetry,
}: ComposerMediaChipProps) {
  const { t } = useTranslation()
  const kind = inferKind(item)
  const localFile = item.state === 'uploading' || item.state === 'failed' ? item.file : undefined
  const localPreview = useLocalFileObjectUrl(localFile, kind === 'image')

  const removeButton = (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      className={ATTACHMENT_CHIP_ICON_BUTTON_CLASS}
      disabled={disabled}
      aria-label={t('workbench.removeMedia', { filename: item.filename })}
      onClick={onRemove}
    >
      <X className="h-3 w-3" />
    </Button>
  )

  if (item.state === 'failed') {
    return (
      <div
        className="min-w-0 max-w-sm rounded-md border border-destructive/60 bg-destructive/5 p-1.5"
        role="alert"
      >
        <AttachmentChip
          className="border-0 bg-transparent px-0.5 py-0"
          label={item.filename}
          title={item.filename}
          leading={<AlertCircle className="h-3.5 w-3.5 shrink-0 text-destructive" aria-hidden />}
          trailing={
            <>
              {onRetry ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-6 w-6 shrink-0 text-destructive hover:text-destructive"
                  disabled={disabled}
                  aria-label={t('workbench.retryMedia', { filename: item.filename })}
                  onClick={onRetry}
                >
                  <RotateCw className="h-3 w-3" />
                </Button>
              ) : null}
              {removeButton}
            </>
          }
        />
        <p className="mt-1 pl-0.5 text-xs leading-snug text-destructive">{item.error}</p>
      </div>
    )
  }

  const imageThumb =
    kind === 'image' && localPreview ? (
      <MediaChipThumbnail src={localPreview} alt={item.filename} />
    ) : kind === 'image' && item.state === 'ready' && threadId ? (
      <ReadyImageThumb threadId={threadId} mediaId={item.media.media_id} filename={item.filename} />
    ) : null

  const leading =
    item.state === 'uploading' && imageThumb ? (
      <span className="relative h-10 w-10 shrink-0">
        {imageThumb}
        <span className="absolute inset-0 flex items-center justify-center rounded bg-background/70">
          <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" aria-hidden />
        </span>
      </span>
    ) : item.state === 'uploading' ? (
      <Loader2 className="h-3 w-3 shrink-0 animate-spin text-muted-foreground" aria-hidden />
    ) : imageThumb ? (
      imageThumb
    ) : (
      <MediaKindIcon kind={kind} />
    )

  return (
    <AttachmentChip
      label={<span className="truncate">{item.filename}</span>}
      title={item.filename}
      leading={leading}
      suffix={
        item.state === 'uploading' ? (
          <span className="font-normal text-muted-foreground" role="status">
            {t('workbench.mediaUploading')}
          </span>
        ) : undefined
      }
      trailing={removeButton}
    />
  )
}
