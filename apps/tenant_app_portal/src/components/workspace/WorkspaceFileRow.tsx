import { Button } from '@/components/ui/button'
import { isHtmlWorkspaceFile } from '@/lib/workspaceExplorer'
import type { WorkspacePublishStatus } from '@/lib/reportsApi'
import { Download, ExternalLink, File, RefreshCw, Upload } from 'lucide-react'
import { useTranslation } from 'react-i18next'

type WorkspaceFileRowProps = {
  name: string
  fullPath: string
  selected: boolean
  isSearchMode: boolean
  canPublish: boolean
  publishPending: boolean
  refreshPending: boolean
  publishStatus: WorkspacePublishStatus | undefined
  publishStatusLoading: boolean
  onSelect: () => void
  onPublish: () => void
  onRefresh: () => void
  onDownload: (fullPath: string) => void
  onOpenReport: (reportId: number) => void
}

export function WorkspaceFileRow({
  name,
  fullPath,
  selected,
  isSearchMode,
  canPublish,
  publishPending,
  refreshPending,
  publishStatus,
  publishStatusLoading,
  onSelect,
  onPublish,
  onRefresh,
  onDownload,
  onOpenReport,
}: WorkspaceFileRowProps) {
  const { t } = useTranslation()
  const rowIsHtml = isHtmlWorkspaceFile(fullPath)
  const publishedForRow =
    selected && publishStatus?.published && publishStatus.entry_path === fullPath
  const showPublishCta =
    selected && canPublish && rowIsHtml && !publishedForRow && !publishStatusLoading
  const showOpenReportCta =
    selected && canPublish && rowIsHtml && publishedForRow && publishStatus?.report_id
  const showRefreshCta = showOpenReportCta
  const showDownloadCta = selected

  return (
    <div
      className={`flex w-full items-center gap-1 border-l-2 transition-colors ${
        selected ? 'border-primary bg-accent' : 'border-transparent hover:bg-accent/80'
      }`}
    >
      <button
        type="button"
        className="flex min-w-0 flex-1 items-center gap-2 px-3 py-2.5 text-left text-xs"
        onClick={onSelect}
      >
        <File
          className={`h-4 w-4 shrink-0 ${selected ? 'text-primary' : 'text-muted-foreground'}`}
        />
        <span
          className={`truncate ${selected ? 'font-semibold text-foreground' : ''} ${isSearchMode ? 'font-mono text-[11px]' : ''}`}
          title={fullPath}
        >
          {name}
        </span>
      </button>
      {showPublishCta ? (
        <Button
          type="button"
          variant="secondary"
          size="icon"
          className="mr-2 h-7 w-7 shrink-0"
          title={t('workspacePanel.publish')}
          disabled={publishPending}
          onClick={(e) => {
            e.stopPropagation()
            onPublish()
          }}
        >
          <Upload className="h-3.5 w-3.5" />
        </Button>
      ) : null}
      {showRefreshCta ? (
        <Button
          type="button"
          variant="secondary"
          size="icon"
          className="h-7 w-7 shrink-0"
          title={t('workspacePanel.refreshReport')}
          disabled={refreshPending}
          onClick={(e) => {
            e.stopPropagation()
            onRefresh()
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" />
        </Button>
      ) : null}
      {showOpenReportCta && publishStatus?.report_id ? (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="h-7 w-7 shrink-0"
          title={t('workspacePanel.openReport')}
          onClick={(e) => {
            e.stopPropagation()
            onOpenReport(publishStatus.report_id!)
          }}
        >
          <ExternalLink className="h-3.5 w-3.5" />
        </Button>
      ) : null}
      {showDownloadCta ? (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="mr-2 h-7 w-7 shrink-0"
          title={t('workspacePanel.download')}
          onClick={(e) => {
            e.stopPropagation()
            onDownload(fullPath)
          }}
        >
          <Download className="h-3.5 w-3.5" />
        </Button>
      ) : null}
    </div>
  )
}
