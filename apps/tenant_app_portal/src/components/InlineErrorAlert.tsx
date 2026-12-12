/** Persistent inline errors (DESIGN §5): page/section load fail, form submit rejected — not toasts. */

import { forwardRef } from 'react'
import { CircleAlert } from 'lucide-react'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { cn } from '@/lib/utils'

type InlineErrorAlertProps = {
  message: string | null | undefined
  className?: string
}

export const InlineErrorAlert = forwardRef<HTMLDivElement, InlineErrorAlertProps>(
  function InlineErrorAlert({ message, className }, ref) {
    if (!message) {
      return null
    }
    return (
      <Alert ref={ref} variant="destructive" className={cn('text-left', className)}>
        <CircleAlert className="h-4 w-4" aria-hidden />
        <AlertDescription>{message}</AlertDescription>
      </Alert>
    )
  }
)
