import EmptyState from '@/components/shared/EmptyState'
import ReportContent from '@/components/reports/ReportContent'
import ReportProvenanceFooter from '@/components/reports/ReportProvenanceFooter'
import ReportViewActions from '@/components/reports/ReportViewActions'
import ResourceAclShareDialog from '@/components/shared/ResourceAclShareDialog'
import { Button } from '@/components/ui/button'
import { useAuth } from '@/hooks/useAuth'
import { useNotification } from '@/hooks/useNotification'
import { useReportDetail } from '@/hooks/useReports'
import { useReportViewMode } from '@/hooks/useReportViewMode'
import { ACL_SHARE_RESOURCE_TYPES } from '@/lib/aclSharesApi'
import { normalizeMarkdownUrls } from '@/lib/reportMarkdownUrls'
import { isChromelessReportView } from '@/lib/reportViewMode'
import { normalizeReportMetadata } from '@/lib/reportsApi'
import { isWorkspaceReport } from '@/lib/reportWorkspaceUrl'
import { cn } from '@/lib/utils'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import '@/pages/reportPageI18n'

export default function ReportPage() {
  const { t } = useTranslation()
  const { reportId } = useParams()
  const navigate = useNavigate()
  const { showSuccess, showError } = useNotification()
  const { user } = useAuth()
  const [shareDialogOpen, setShareDialogOpen] = useState(false)
  const contentRef = useRef<HTMLDivElement>(null)

  const id = useMemo(() => {
    if (!reportId) return null
    const parsed = Number(reportId)
    return Number.isFinite(parsed) ? parsed : null
  }, [reportId])

  const viewMode = useReportViewMode()
  const chromeless = isChromelessReportView(viewMode)
  const fillParentChrome = viewMode === 'embed'

  const query = useReportDetail(id)

  useEffect(() => {
    if (!query.data?.title) return
    const previousTitle = document.title
    document.title = query.data.title
    return () => {
      document.title = previousTitle
    }
  }, [query.data?.title])

  useEffect(() => {
    if (!fillParentChrome) return
    const html = document.documentElement
    const body = document.body
    const root = document.getElementById('root')
    html.classList.add('h-full')
    body.classList.add('h-full', 'min-h-0', 'overflow-hidden')
    root?.classList.add('h-full', 'min-h-0')
    return () => {
      html.classList.remove('h-full')
      body.classList.remove('h-full', 'min-h-0', 'overflow-hidden')
      root?.classList.remove('h-full', 'min-h-0')
    }
  }, [fillParentChrome])

  useEffect(() => {
    if (viewMode !== 'present' || id == null) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        navigate(`/reports/${id}`, { replace: true })
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [viewMode, id, navigate])

  const handleCopyContent = async () => {
    const content = query.data?.content
    if (!content) return
    try {
      const normalizedContent = normalizeMarkdownUrls(content, window.location.origin)
      await navigator.clipboard.writeText(normalizedContent)
      showSuccess(t('report.contentCopied'))
    } catch {
      showError(t('report.copyFailed'))
    }
  }

  const handleFullscreen = async () => {
    const el = contentRef.current
    if (!el) return
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen()
      } else {
        await el.requestFullscreen()
      }
    } catch {
      showError(t('report.fullscreenFailed'))
    }
  }

  if (query.isLoading) {
    return (
      <div
        className={cn(
          'flex items-center justify-center text-sm text-muted-foreground',
          chromeless ? 'min-h-[100dvh]' : 'py-24'
        )}
      >
        {t('common.loading')}
      </div>
    )
  }

  if (query.isError || !query.data) {
    return (
      <div className="p-4">
        <EmptyState
          title={t('report.loadFailed')}
          description={t('report.loadFailedHint')}
          action={
            <Button variant="outline" asChild>
              <Link to="/artifacts/reports">{t('report.backToReports')}</Link>
            </Button>
          }
        />
      </div>
    )
  }

  const report = query.data
  const reportMetadata = normalizeReportMetadata(report)
  const reportOwner = report.owner_username ?? report.owner_id
  const canCopyMarkdownContent = report.format.toLowerCase() === 'markdown'
  const isOwner = !!user?.username && report.owner_username === user.username
  const workspaceBacked = isWorkspaceReport(reportMetadata)

  return (
    <div
      className={cn(
        'flex w-full flex-col bg-background',
        fillParentChrome && 'h-full min-h-0 overflow-hidden',
        viewMode === 'present' && 'min-h-[100dvh]',
        viewMode === 'library' && 'min-h-[calc(100vh-4rem)]'
      )}
    >
      <div className="relative flex min-h-0 flex-1 flex-col">
        {viewMode === 'library' || viewMode === 'present' ? (
          <ReportViewActions
            variant={viewMode}
            reportId={report.id}
            isOwner={isOwner}
            canCopyMarkdownContent={canCopyMarkdownContent}
            onFullscreen={handleFullscreen}
            onShare={() => setShareDialogOpen(true)}
            onCopyContent={handleCopyContent}
          />
        ) : null}

        <div
          ref={contentRef}
          className={cn(
            'flex min-h-0 flex-1 flex-col bg-background',
            workspaceBacked ? 'overflow-hidden' : 'overflow-y-auto',
            viewMode === 'library' && !workspaceBacked && 'pt-14'
          )}
        >
          <h1 className="sr-only">{report.title}</h1>
          <ReportContent
            content={report.content}
            format={report.format}
            reportId={report.id}
            metadata={reportMetadata}
            viewMode={viewMode}
          />
        </div>
      </div>

      {viewMode === 'library' ? (
        <ReportProvenanceFooter
          createdAt={report.created_at}
          reportOwner={reportOwner}
          sourceThreadId={report.source_thread_id}
        />
      ) : null}

      <ResourceAclShareDialog
        open={shareDialogOpen}
        onOpenChange={setShareDialogOpen}
        resourceType={ACL_SHARE_RESOURCE_TYPES.REPORT}
        resourceId={report.id}
        resourceTitle={report.title}
      />
    </div>
  )
}
