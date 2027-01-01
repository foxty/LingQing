import { Button } from '@/components/ui/button'
import { ATTACHMENT_CHIP_ICON_BUTTON_CLASS } from './attachmentChipStyles'
import { useChatMediaDownload } from '@/hooks/useChatMedia'
import { Download, Loader2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'

export default function MediaDownloadIconButton({
  threadId,
  mediaId,
  filename,
}: {
  threadId: string
  mediaId: string
  filename: string
}) {
  const { t } = useTranslation()
  const { download, state } = useChatMediaDownload(threadId, mediaId, filename)
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      className={ATTACHMENT_CHIP_ICON_BUTTON_CLASS}
      disabled={state === 'loading'}
      aria-label={t('workbench.downloadMedia', { filename })}
      title={state === 'failed' ? t('workbench.mediaDownloadFailed') : undefined}
      onClick={() => void download()}
    >
      {state === 'loading' ? (
        <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
      ) : (
        <Download className="h-3 w-3" aria-hidden />
      )}
    </Button>
  )
}
