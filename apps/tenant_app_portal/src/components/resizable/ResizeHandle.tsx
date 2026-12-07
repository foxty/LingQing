import { cn } from '@/lib/utils'

export interface ResizeHandleProps {
  onMouseDown: (e: React.MouseEvent) => void
  isDragging: boolean
  position?: 'left' | 'right' | 'top' | 'bottom'
  /** overlay: edge hit target on a positioned parent; bar: in-flow visible splitter */
  variant?: 'overlay' | 'bar'
  className?: string
}

export function ResizeHandle({
  onMouseDown,
  isDragging,
  position = 'left',
  variant = 'overlay',
  className,
}: ResizeHandleProps) {
  const isHorizontal = position === 'left' || position === 'right'

  if (variant === 'bar') {
    const isRow = position === 'top' || position === 'bottom'
    return (
      <div
        role="separator"
        aria-orientation={isRow ? 'horizontal' : 'vertical'}
        onMouseDown={onMouseDown}
        className={cn(
          'relative z-20 shrink-0 touch-none',
          isRow
            ? 'flex h-3 w-full cursor-row-resize items-center justify-center border-y border-border bg-muted/60 hover:bg-primary/15'
            : 'flex w-3 cursor-col-resize items-center justify-center border-x border-border bg-muted/60 hover:bg-primary/15',
          isDragging && 'bg-primary/25',
          className
        )}
        style={{ touchAction: 'none' }}
      >
        <div
          className={cn(
            'rounded-full bg-muted-foreground/40',
            isRow ? 'h-1 w-10' : 'h-10 w-1',
            isDragging && 'bg-primary'
          )}
        />
      </div>
    )
  }

  const positionClasses = {
    left: 'left-0 w-2 hover:w-3 -ml-1',
    right: 'right-0 w-2 hover:w-3 -mr-1',
    top: 'top-0 h-2 hover:h-3 -mt-1',
    bottom: 'bottom-0 h-2 hover:h-3 -mb-1',
  }

  const indicatorClasses = {
    left: 'left-1 top-0 bottom-0 w-0.5',
    right: 'right-1 top-0 bottom-0 w-0.5',
    top: 'top-1 left-0 right-0 h-0.5',
    bottom: 'bottom-1 left-0 right-0 h-0.5',
  }

  return (
    <div
      onMouseDown={onMouseDown}
      className={cn(
        'absolute z-10 group',
        isHorizontal ? 'top-0 bottom-0 cursor-col-resize' : 'left-0 right-0 cursor-row-resize',
        positionClasses[position],
        'bg-transparent hover:bg-primary/20 transition-all',
        isDragging && (isHorizontal ? 'w-3' : 'h-3'),
        isDragging && 'bg-primary/30',
        className
      )}
      style={{ touchAction: 'none' }}
    >
      <div
        className={cn(
          'absolute transition-colors',
          indicatorClasses[position],
          'bg-border',
          isDragging && 'bg-primary'
        )}
      />
    </div>
  )
}
