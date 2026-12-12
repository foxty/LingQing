import type { LucideIcon } from 'lucide-react'

export type FormSectionHeaderProps = {
  icon?: LucideIcon
  title: string
  description?: string
}

/** Dialog / drawer form section title (§4 Form). Settings pages use `SettingsSection` cards instead. */
export function FormSectionHeader({ icon: Icon, title, description }: FormSectionHeaderProps) {
  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        {Icon ? <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden /> : null}
        <h3 className="text-base font-semibold leading-tight tracking-tight text-foreground">
          {title}
        </h3>
      </div>
      {description ? (
        <p className="text-xs leading-relaxed text-muted-foreground">{description}</p>
      ) : null}
    </div>
  )
}
