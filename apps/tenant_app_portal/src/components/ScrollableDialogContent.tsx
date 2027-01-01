import { DialogContent, DialogFooter } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import type { ComponentPropsWithoutRef, ReactNode } from 'react'

type DialogContentProps = ComponentPropsWithoutRef<typeof DialogContent>

/** Tall settings/form dialogs: top-anchored, scrollable body, pinned footer. */
export function ScrollableDialogContent({ className, children, ...props }: DialogContentProps) {
  return (
    <DialogContent
      className={cn(
        'top-[5vh] grid max-h-[calc(100dvh-2.5rem)] w-[calc(100%-2rem)] translate-y-0 gap-0 overflow-hidden p-0 sm:w-full',
        'grid-rows-[minmax(0,1fr)_auto]',
        className
      )}
      {...props}
    >
      {children}
    </DialogContent>
  )
}

export function ScrollableDialogBody({
  className,
  children,
}: {
  className?: string
  children: ReactNode
}) {
  return (
    <div
      className={cn(
        'min-h-0 overflow-y-auto overscroll-contain [scrollbar-gutter:stable]',
        className
      )}
    >
      {children}
    </div>
  )
}

export function ScrollableDialogFooter({
  className,
  children,
}: {
  className?: string
  children: ReactNode
}) {
  return (
    <DialogFooter
      className={cn(
        'gap-2 border-t border-border bg-background px-6 py-4 sm:justify-between',
        className
      )}
    >
      {children}
    </DialogFooter>
  )
}
