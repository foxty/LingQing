import type { ReactNode } from 'react'
import { FieldLabel } from '@/components/shared/FieldLabel'
import { cn } from '@/lib/utils'

export type FormFieldProps = {
  id?: string
  label: string
  hint?: string
  description?: ReactNode
  children: ReactNode
  className?: string
}

/** Label above control, optional help below (§4 Form). */
export function FormField({ id, label, hint, description, children, className }: FormFieldProps) {
  return (
    <div className={cn('space-y-1.5', className)}>
      <FieldLabel htmlFor={id} label={label} hint={hint} />
      {children}
      {description ? (
        <p className="text-xs leading-relaxed text-muted-foreground">{description}</p>
      ) : null}
    </div>
  )
}

export function ReadOnlyFieldValue({
  children,
  mono = false,
}: {
  children: ReactNode
  mono?: boolean
}) {
  return (
    <p
      className={cn(
        'text-sm text-muted-foreground',
        mono && 'font-mono text-[13px] leading-snug',
        'break-all'
      )}
    >
      {children}
    </p>
  )
}
