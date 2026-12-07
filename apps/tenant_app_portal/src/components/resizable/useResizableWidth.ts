import { useCallback, useEffect, useRef, useState } from 'react'

export type ResizableWidthSyncMode = 'realtime' | 'throttle' | 'onEnd'

export interface UseResizableWidthOptions {
  minWidth?: number
  maxWidth?: number
  onWidthChange?: (width: number) => void
  direction?: 'left' | 'right'
  threshold?: number
  syncMode?: ResizableWidthSyncMode
  throttleMs?: number
}

export interface UseResizableWidthReturn {
  width: number
  isDragging: boolean
  handleMouseDown: (e: React.MouseEvent) => void
  containerRef: React.RefObject<HTMLDivElement>
  setWidth: (width: number) => void
}

export function useResizableWidth(
  controlledWidth: number,
  options: UseResizableWidthOptions = {}
): UseResizableWidthReturn {
  const {
    minWidth = 200,
    maxWidth = 1000,
    onWidthChange,
    direction = 'left',
    threshold = 1,
    syncMode = 'throttle',
    throttleMs = 50,
  } = options

  const [width, setWidthState] = useState(controlledWidth)
  const [isDragging, setIsDragging] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const rafIdRef = useRef<number | null>(null)
  const lastWidthRef = useRef(controlledWidth)
  const lastSyncTimeRef = useRef(0)
  const pendingWidthRef = useRef<number | null>(null)
  const startXRef = useRef(0)
  const startWidthRef = useRef(0)

  useEffect(() => {
    if (!isDragging) {
      lastWidthRef.current = controlledWidth
      setWidthState(controlledWidth)
    }
  }, [controlledWidth, isDragging])

  const optionsRef = useRef({
    minWidth,
    maxWidth,
    onWidthChange,
    direction,
    threshold,
    syncMode,
    throttleMs,
  })
  optionsRef.current = {
    minWidth,
    maxWidth,
    onWidthChange,
    direction,
    threshold,
    syncMode,
    throttleMs,
  }

  const setWidth = useCallback(
    (newWidth: number, forceSync = false) => {
      const clampedWidth = Math.max(minWidth, Math.min(maxWidth, newWidth))
      setWidthState(clampedWidth)
      lastWidthRef.current = clampedWidth

      if (syncMode === 'onEnd' && !forceSync) {
        pendingWidthRef.current = clampedWidth
      } else if (syncMode === 'throttle' && !forceSync) {
        const now = Date.now()
        if (now - lastSyncTimeRef.current >= throttleMs) {
          lastSyncTimeRef.current = now
          onWidthChange?.(clampedWidth)
        } else {
          pendingWidthRef.current = clampedWidth
        }
      } else {
        onWidthChange?.(clampedWidth)
        pendingWidthRef.current = null
      }
    },
    [minWidth, maxWidth, onWidthChange, syncMode, throttleMs]
  )

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault()
    setIsDragging(true)
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
    startXRef.current = e.clientX
    startWidthRef.current = lastWidthRef.current
  }, [])

  useEffect(() => {
    if (!isDragging) return

    const handleGlobalMouseMove = (e: MouseEvent) => {
      e.preventDefault()
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current)
      }
      rafIdRef.current = requestAnimationFrame(() => {
        const { minWidth, maxWidth, onWidthChange, direction, threshold, syncMode, throttleMs } =
          optionsRef.current
        const deltaX = e.clientX - startXRef.current
        const newWidth = Math.round(
          direction === 'left' ? startWidthRef.current - deltaX : startWidthRef.current + deltaX
        )
        if (
          newWidth >= minWidth &&
          newWidth <= maxWidth &&
          Math.abs(newWidth - lastWidthRef.current) > threshold
        ) {
          const clampedWidth = Math.max(minWidth, Math.min(maxWidth, newWidth))
          setWidthState(clampedWidth)
          lastWidthRef.current = clampedWidth

          if (syncMode === 'onEnd') {
            pendingWidthRef.current = clampedWidth
          } else if (syncMode === 'throttle') {
            const now = Date.now()
            if (now - lastSyncTimeRef.current >= throttleMs) {
              lastSyncTimeRef.current = now
              onWidthChange?.(clampedWidth)
            } else {
              pendingWidthRef.current = clampedWidth
            }
          } else {
            onWidthChange?.(clampedWidth)
            pendingWidthRef.current = null
          }
        }
      })
    }

    const handleGlobalMouseUp = () => {
      setIsDragging(false)
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current)
        rafIdRef.current = null
      }
      if (pendingWidthRef.current !== null) {
        optionsRef.current.onWidthChange?.(pendingWidthRef.current)
        pendingWidthRef.current = null
      }
    }

    document.addEventListener('mousemove', handleGlobalMouseMove, { passive: false })
    document.addEventListener('mouseup', handleGlobalMouseUp)

    return () => {
      document.removeEventListener('mousemove', handleGlobalMouseMove)
      document.removeEventListener('mouseup', handleGlobalMouseUp)
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current)
      }
    }
  }, [isDragging])

  return {
    width,
    isDragging,
    handleMouseDown,
    containerRef,
    setWidth,
  }
}
