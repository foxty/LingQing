import { Button } from '@/components/ui/button'
import { Copy, Expand, Presentation, Share2, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

type ReportViewActionsProps = {
  reportId: number
  variant: 'library' | 'present'
  isOwner: boolean
  canCopyMarkdownContent: boolean
  onFullscreen: () => void
  onShare: () => void
  onCopyContent: () => void
}

export default function ReportViewActions({
  reportId,
  variant,
  isOwner,
  canCopyMarkdownContent,
  onFullscreen,
  onShare,
  onCopyContent,
}: ReportViewActionsProps) {
  const { t } = useTranslation()

  if (variant === 'present') {
    return (
      <div className="absolute right-4 top-4 z-20 flex gap-2">
        <Button size="sm" variant="secondary" onClick={onFullscreen}>
          <Expand className="mr-1.5 h-4 w-4" />
          {t('report.fullscreen')}
        </Button>
        <Button size="sm" variant="secondary" asChild>
          <Link to={`/reports/${reportId}`}>
            <X className="mr-1.5 h-4 w-4" />
            {t('report.exitPresent')}
          </Link>
        </Button>
      </div>
    )
  }

  return (
    <div className="absolute right-4 top-4 z-20 flex flex-wrap justify-end gap-2 lg:right-10">
      <Button size="sm" variant="outline" onClick={onFullscreen}>
        <Expand className="mr-1.5 h-4 w-4" />
        {t('report.fullscreen')}
      </Button>
      <Button size="sm" variant="outline" asChild>
        <Link to={`/reports/${reportId}/present`} target="_blank" rel="noopener noreferrer">
          <Presentation className="mr-1.5 h-4 w-4" />
          {t('report.present')}
        </Link>
      </Button>
      <Button size="sm" onClick={onShare}>
        <Share2 className="mr-1.5 h-4 w-4" />
        {t('report.share')}
      </Button>
      {isOwner && canCopyMarkdownContent ? (
        <Button size="sm" variant="outline" onClick={onCopyContent}>
          <Copy className="mr-1.5 h-4 w-4" />
          {t('report.copy')}
        </Button>
      ) : null}
    </div>
  )
}
