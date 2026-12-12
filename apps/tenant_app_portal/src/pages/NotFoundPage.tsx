import { Button } from '@/components/ui/button'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'
import i18n from '@/i18n/config'

i18n.addResourceBundle(
  'en',
  'translation',
  {
    notFound: {
      title: 'Page not found',
      description: 'The page you requested does not exist or the URL may be incorrect.',
      path: 'Path',
      goWorkbench: 'Go to workbench',
      goReports: 'Browse reports',
    },
  },
  true,
  true
)

i18n.addResourceBundle(
  'zh',
  'translation',
  {
    notFound: {
      title: '页面不存在',
      description: '请求的页面不存在，或 URL 可能有误。',
      path: '路径',
      goWorkbench: '前往工作台',
      goReports: '浏览报告',
    },
  },
  true,
  true
)

export default function NotFoundPage() {
  const { t } = useTranslation()
  const location = useLocation()

  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-4 px-6 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">{t('notFound.title')}</h1>
      <p className="max-w-md text-sm text-muted-foreground">{t('notFound.description')}</p>
      <p className="max-w-lg truncate font-mono text-xs text-muted-foreground">
        {t('notFound.path')}: {location.pathname}
      </p>
      <div className="flex flex-wrap items-center justify-center gap-2">
        <Button asChild variant="default" size="sm">
          <Link to="/workbench">{t('notFound.goWorkbench')}</Link>
        </Button>
        <Button asChild variant="outline" size="sm">
          <Link to="/artifacts/reports">{t('notFound.goReports')}</Link>
        </Button>
      </div>
    </div>
  )
}
