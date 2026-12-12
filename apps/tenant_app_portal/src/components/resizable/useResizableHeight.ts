import { useCallback, useEffect, useRef, useState } from 'react'

import { writeStoredDimension } from '@/components/resizable/storage'

export type ResizableHeightSyncMode = 'realtime' | 'throttle' | 'onEnd'

export interface UseResizableHeightOptions {
  minHeight?: number
  maxHeight?: number
  onHeightChange?: (height: number) => void
  direction?: 'bottom' | 'top'
  threshold?: number
  syncMode?: ResizableHeightSyncMode
  throttleMs?: number
  /** When set, persist final height to localStorage on drag end. */
  persistHeightKey?: string
}

export interface UseResizableHeightReturn {
  height: number
  isDragging: boolean
  handleMouseDown: (e: React.MouseEvent) => void
  containerRef: React.RefObject<HTMLDivElement>
  setHeight: (height: number) => void
}

export function useResizableHeight(
  initialHeight: number,
  options: UseResizableHeightOptions = {}
): UseResizableHeightReturn {
  const {
    minHeight = 72,
    maxHeight = 600,
    onHeightChange,
    direction = 'bottom',
    threshold = 1,
    syncMode = 'onEnd',
    throttleMs = 50,
    persistHeightKey,
  } = options

  const [height, setHeightState] = useState(initialHeight)
  const [isDragging, setIsDragging] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const rafIdRef = useRef<number | null>(null)
  const lastHeightRef = useRef(initialHeight)
  const lastSyncTimeRef = useRef(0)
  const pendingHeightRef = useRef<number | null>(null)
  const startYRef = useRef(0)
  const startHeightRef = useRef(0)

  const optionsRef = useRef({
    minHeight,
    maxHeight,
    onHeightChange,
    direction,
    threshold,
    syncMode,
    throttleMs,
    persistHeightKey,
  })
  optionsRef.current = {
    minHeight,
    maxHeight,
    onHeightChange,
    direction,
    threshold,
    syncMode,
    throttleMs,
    persistHeightKey,
  }

  const setHeight = useCallback(
    (newHeight: number, forceSync = false) => {
      const clampedHeight = Math.max(minHeight, Math.min(maxHeight, newHeight))
      setHeightState(clampedHeight)
      lastHeightRef.current = clampedHeight

      if (syncMode === 'onEnd' && !forceSync) {
        pendingHeightRef.current = clampedHeight
      } else if (syncMode === 'throttle' && !forceSync) {
        const now = Date.now()
        if (now - lastSyncTimeRef.current >= throttleMs) {
          lastSyncTimeRef.current = now
          onHeightChange?.(clampedHeight)
        } else {
          pendingHeightRef.current = clampedHeight
        }
      } else {
        onHeightChange?.(clampedHeight)
        pendingHeightRef.current = null
      }
    },
    [minHeight, maxHeight, onHeightChange, syncMode, throttleMs]
  )

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault()
    setIsDragging(true)
    document.body.style.cursor = 'row-resize'
    document.body.style.userSelect = 'none'
    startYRef.current = e.clientY
    startHeightRef.current = lastHeightRef.current
  }, [])

  useEffect(() => {
    if (!isDragging) return

    const handleGlobalMouseMove = (e: MouseEvent) => {
      e.preventDefault()
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current)
      }
      rafIdRef.current = requestAnimationFrame(() => {
        const { minHeight, maxHeight, onHeightChange, direction, threshold, syncMode, throttleMs } =
          optionsRef.current
        const deltaY = e.clientY - startYRef.current
        const newHeight = Math.round(
          direction === 'bottom' ? startHeightRef.current + deltaY : startHeightRef.current - deltaY
        )
        if (
          newHeight >= minHeight &&
          newHeight <= maxHeight &&
          Math.abs(newHeight - lastHeightRef.current) > threshold
        ) {
          const clampedHeight = Math.max(minHeight, Math.min(maxHeight, newHeight))
          setHeightState(clampedHeight)
          lastHeightRef.current = clampedHeight

          if (syncMode === 'onEnd') {
            pendingHeightRef.current = clampedHeight
          } else if (syncMode === 'throttle') {
            const now = Date.now()
            if (now - lastSyncTimeRef.current >= throttleMs) {
              lastSyncTimeRef.current = now
              onHeightChange?.(clampedHeight)
            } else {
              pendingHeightRef.current = clampedHeight
            }
          } else {
            onHeightChange?.(clampedHeight)
            pendingHeightRef.current = null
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
      if (pendingHeightRef.current !== null) {
        const finalHeight = pendingHeightRef.current
        optionsRef.current.onHeightChange?.(finalHeight)
        const key = optionsRef.current.persistHeightKey
        if (key) {
          writeStoredDimension(key, finalHeight)
        }
        pendingHeightRef.current = null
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
    height,
    isDragging,
    handleMouseDown,
    containerRef,
    setHeight,
  }
}
