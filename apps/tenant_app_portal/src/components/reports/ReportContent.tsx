import ReportHtmlContent from '@/components/reports/ReportHtmlContent'
import MarkdownDocument from '@/components/markdown/MarkdownDocument'
import { MarkdownImage } from '@/components/markdown/MarkdownImage'
import { sanitizeReportHtml } from '@/lib/reportHtmlSanitize'
import { isWorkspaceReport, reportWorkspaceEntryUrl } from '@/lib/reportWorkspaceUrl'
import type { ReportViewMode } from '@/lib/reportViewMode'
import { cn, preprocessMarkdown } from '@/lib/utils'
import type { ReactNode } from 'react'

const markdownComponents = {
  img: ({ src, alt }: { src?: string; alt?: string }) => <MarkdownImage src={src} alt={alt} />,
}

function ReportWorkspaceFrame({
  reportId,
  metadata,
  viewMode,
}: {
  reportId: number
  metadata: Record<string, unknown> | undefined
  viewMode: ReportViewMode
}) {
  const src = reportWorkspaceEntryUrl(reportId, metadata)
  return (
    <iframe
      src={src}
      title="workspace-report"
      className={cn(
        'block w-full min-h-0 flex-1 border-0',
        viewMode === 'embed' && 'h-full',
        viewMode === 'present' && 'min-h-[100dvh] h-[100dvh]',
        viewMode === 'library' && 'min-h-[calc(100dvh-10rem)] h-[calc(100dvh-10rem)]'
      )}
      sandbox="allow-scripts allow-same-origin allow-forms"
    />
  )
}

function prosePaddingClass(viewMode: ReportViewMode): string {
  if (viewMode === 'library') return 'px-6 py-6 lg:px-10 lg:py-8'
  return 'px-4 py-4 sm:px-6'
}

function proseWrap(viewMode: ReportViewMode, node: ReactNode) {
  return (
    <div className={cn('document-prose w-full max-w-none', prosePaddingClass(viewMode))}>
      {node}
    </div>
  )
}

export default function ReportContent({
  content,
  format,
  reportId,
  metadata,
  viewMode,
}: {
  content: string
  format: string
  reportId: number
  metadata: Record<string, unknown> | undefined
  viewMode: ReportViewMode
}) {
  if (isWorkspaceReport(metadata)) {
    return <ReportWorkspaceFrame reportId={reportId} metadata={metadata} viewMode={viewMode} />
  }

  switch (format.toLowerCase()) {
    case 'html':
      return proseWrap(viewMode, <ReportHtmlContent html={sanitizeReportHtml(content)} />)
    case 'plaintext':
      return proseWrap(
        viewMode,
        <pre className="document-plain whitespace-pre-wrap">{content}</pre>
      )
    case 'markdown':
    default:
      return proseWrap(
        viewMode,
        <MarkdownDocument
          content={preprocessMarkdown(content)}
          components={markdownComponents}
          className="prose-pre:overflow-x-auto"
        />
      )
  }
}
