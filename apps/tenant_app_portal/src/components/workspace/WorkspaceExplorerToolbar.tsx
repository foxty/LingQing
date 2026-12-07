import { Input } from '@/components/ui/input'
import { ChevronRight, Search } from 'lucide-react'
import { useTranslation } from 'react-i18next'

type WorkspaceExplorerToolbarProps = {
  globInput: string
  onGlobInputChange: (value: string) => void
  isSearchMode: boolean
  atRoot: boolean
  breadcrumb: string[]
  truncated?: boolean
  onGoRoot: () => void
  onBreadcrumbSegment: (index: number) => void
}

/** Search field + breadcrumb navigation for the workspace file explorer (not a browser). */
export function WorkspaceExplorerToolbar({
  globInput,
  onGlobInputChange,
  isSearchMode,
  atRoot,
  breadcrumb,
  truncated,
  onGoRoot,
  onBreadcrumbSegment,
}: WorkspaceExplorerToolbarProps) {
  const { t } = useTranslation()

  return (
    <div className="shrink-0 space-y-1.5 border-b px-3 py-2.5">
      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input
          className="h-8 border-muted bg-muted/30 pl-8 text-xs shadow-none"
          value={globInput}
          placeholder={t('workspacePanel.searchPlaceholder')}
          onChange={(e) => onGlobInputChange(e.target.value)}
        />
      </div>
      <nav
        className="flex min-w-0 flex-wrap items-center gap-0.5 text-[11px] leading-tight"
        aria-label={isSearchMode ? t('workspacePanel.searchResults') : t('workspacePanel.root')}
      >
        {isSearchMode ? (
          <span className="font-semibold text-foreground">{t('workspacePanel.searchResults')}</span>
        ) : (
          <button
            type="button"
            className={`rounded-sm px-1 py-0.5 transition-colors ${
              atRoot
                ? 'font-semibold text-foreground underline decoration-primary/50 underline-offset-2'
                : 'text-muted-foreground hover:text-foreground'
            }`}
            onClick={onGoRoot}
          >
            {t('workspacePanel.root')}
          </button>
        )}
        {!isSearchMode &&
          breadcrumb.map((segment, index) => {
            const isLast = index === breadcrumb.length - 1
            return (
              <span
                key={`${segment}-${index}`}
                className="inline-flex min-w-0 items-center gap-0.5"
              >
                <ChevronRight className="h-3 w-3 shrink-0 text-muted-foreground/50" />
                <button
                  type="button"
                  className={`max-w-[7.5rem] truncate rounded-sm px-1 py-0.5 transition-colors ${
                    isLast
                      ? 'font-semibold text-foreground underline decoration-primary/50 underline-offset-2'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                  title={segment}
                  onClick={() => onBreadcrumbSegment(index)}
                >
                  {segment}
                </button>
              </span>
            )
          })}
        {truncated ? (
          <span className="ml-1 text-muted-foreground">· {t('workspacePanel.truncated')}</span>
        ) : null}
      </nav>
    </div>
  )
}
