/** Unbordered form/dialog error (DESIGN §5): icon + copy, no nested chrome. */

import { forwardRef } from 'react'
import { AlertCircle } from 'lucide-react'
import { cn } from '@/lib/utils'

type InlineErrorProps = {
  message: string | null | undefined
  className?: string
}

export const InlineError = forwardRef<HTMLDivElement, InlineErrorProps>(function InlineError(
  { message, className },
  ref
) {
  if (!message) {
    return null
  }
  return (
    <div
      ref={ref}
      role="alert"
      className={cn('flex max-w-full items-start gap-1.5 text-sm text-destructive', className)}
    >
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <span>{message}</span>
    </div>
  )
})
