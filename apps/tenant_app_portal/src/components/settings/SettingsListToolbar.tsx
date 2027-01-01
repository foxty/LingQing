import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Plus, RefreshCw, Search, X, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

export interface SettingsListPrimaryAction {
  label: string
  onClick: () => void
  icon?: LucideIcon
  hidden?: boolean
  disabled?: boolean
}

interface SettingsListToolbarSearch {
  query: string
  placeholder: string
  onQueryChange: (value: string) => void
  onClear: () => void
  disabled?: boolean
}

interface SettingsListToolbarProps {
  search?: SettingsListToolbarSearch
  /** Renders beside search (e.g. type filter); keep controls `h-9`. */
  filters?: ReactNode
  onRefresh?: () => void
  refreshing?: boolean
  refreshLabel?: string
  primaryAction?: SettingsListPrimaryAction
  className?: string
}

/** In-card toolbar for searchable Settings record lists. Lives inside SettingsSection body. */
export default function SettingsListToolbar({
  search,
  filters,
  onRefresh,
  refreshing = false,
  refreshLabel,
  primaryAction,
  className,
}: SettingsListToolbarProps) {
  const PrimaryIcon = primaryAction?.icon ?? Plus

  return (
    <div
      className={`flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-3 ${className ?? ''}`}
    >
      <div className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
        {search ? (
          <div className="relative min-w-0 w-full sm:max-w-xs sm:flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
            <Input
              placeholder={search.placeholder}
              value={search.query}
              onChange={(e) => search.onQueryChange(e.target.value)}
              disabled={search.disabled}
              aria-label={search.placeholder}
              className="h-9 pl-8"
            />
            {search.query ? (
              <Button
                variant="ghost"
                size="sm"
                className="absolute right-1 top-1 h-7 w-7 p-0"
                onClick={search.onClear}
              >
                <X className="h-3 w-3" />
              </Button>
            ) : null}
          </div>
        ) : null}
        {filters}
      </div>

      <div className="flex w-full shrink-0 flex-wrap items-center justify-end gap-2 sm:w-auto">
        {onRefresh && refreshLabel ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onRefresh}
            disabled={refreshing}
          >
            <RefreshCw className={`mr-2 h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
            {refreshLabel}
          </Button>
        ) : null}
        {primaryAction && !primaryAction.hidden ? (
          <Button
            type="button"
            size="sm"
            onClick={primaryAction.onClick}
            disabled={primaryAction.disabled}
          >
            <PrimaryIcon className="mr-2 h-4 w-4" />
            {primaryAction.label}
          </Button>
        ) : null}
      </div>
    </div>
  )
}
