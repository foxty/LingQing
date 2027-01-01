import type { ApiConnectorPackSummary } from '@/lib/apiConnectorApi'
import { PackIcon } from '@/components/api-connector/PackIcon'
import { cn } from '@/lib/utils'

interface ConnectorPackCardProps {
  pack: ApiConnectorPackSummary
  selected: boolean
  disabled?: boolean
  onSelect: () => void
}

export function ConnectorPackCard({ pack, selected, disabled, onSelect }: ConnectorPackCardProps) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onSelect}
      className={cn(
        'flex flex-col items-start gap-2 rounded-[var(--radius-pane)] border bg-card p-3 text-left transition-colors',
        'hover:border-primary/40 hover:bg-muted/30',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-background',
        selected && 'border-primary bg-primary/5 ring-1 ring-primary/30',
        disabled && 'pointer-events-none opacity-50'
      )}
    >
      <div className="flex w-full items-start gap-2">
        <span
          className={cn(
            'flex h-9 w-9 shrink-0 items-center justify-center rounded-md border bg-background',
            selected && 'border-primary/30 text-primary'
          )}
          aria-hidden
        >
          <PackIcon iconKey={pack.icon_key} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium leading-tight">{pack.name}</p>
          <p className="text-[11px] text-muted-foreground">v{pack.version}</p>
        </div>
      </div>
      {pack.description ? (
        <p className="line-clamp-2 text-xs leading-snug text-muted-foreground">
          {pack.description}
        </p>
      ) : null}
      <p className="text-[10px] uppercase tracking-wide text-muted-foreground">
        {pack.auth_type} · {pack.credential_mode}
      </p>
    </button>
  )
}
