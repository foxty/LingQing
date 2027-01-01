import type { ReactNode } from 'react'
import { FormSectionHeader } from '@/components/shared/FormSectionHeader'
import { cn } from '@/lib/utils'

export type FormSectionProps = {
  title: string
  description?: string
  headerAddon?: ReactNode
  children: ReactNode
  className?: string
  bodyClassName?: string
}

/**
 * One logical block inside a multi-section dialog or drawer form.
 * Parent uses spacing to separate sections (§4 Form).
 */
export function FormSection({
  title,
  description,
  headerAddon,
  children,
  className,
  bodyClassName,
}: FormSectionProps) {
  return (
    <section className={cn('space-y-3', className)}>
      <div className="flex items-start justify-between gap-3">
        <FormSectionHeader title={title} description={description} />
        {headerAddon ? <div className="flex shrink-0 items-center gap-2">{headerAddon}</div> : null}
      </div>
      <div className={cn('space-y-4 ps-3 sm:ps-4', bodyClassName)}>{children}</div>
    </section>
  )
}
