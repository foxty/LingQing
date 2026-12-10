import { useFormatUserDateTime } from '@/hooks/useUserDateTimeFormat'
import { Calendar } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

export default function ReportProvenanceFooter({
  createdAt,
  reportOwner,
  sourceThreadId,
}: {
  createdAt: string
  reportOwner: string | number | null | undefined
  sourceThreadId: string | null | undefined
}) {
  const { t } = useTranslation()
  const formatUserDateTime = useFormatUserDateTime()

  return (
    <footer className="shrink-0 border-t border-border/50 px-6 py-4 text-xs text-muted-foreground lg:px-10">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="inline-flex items-center gap-1">
          <Calendar className="h-3.5 w-3.5" />
          {formatUserDateTime(createdAt)}
        </span>
        {reportOwner != null && reportOwner !== '' ? (
          <span>{t('report.author', { name: reportOwner })}</span>
        ) : null}
        {sourceThreadId ? (
          <span className="inline-flex items-center gap-1.5">
            <span>{t('report.sourceSession')}</span>
            <Link
              to={`/workbench/${sourceThreadId}`}
              className="underline underline-offset-2 hover:text-foreground"
            >
              {t('report.openSession')}
            </Link>
          </span>
        ) : null}
      </div>
    </footer>
  )
}
