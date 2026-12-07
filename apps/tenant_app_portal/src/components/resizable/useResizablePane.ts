import { useEffect, useRef, useState } from 'react'

import { resolvePanelWidthBounds } from '@/components/resizable/defaults'
import { readStoredDimension, RESIZABLE_STORAGE_KEYS } from '@/components/resizable/storage'
import { useResizableHeight } from '@/components/resizable/useResizableHeight'
import { useResizableWidth } from '@/components/resizable/useResizableWidth'

export type ResizablePaneSplitOptions = {
  enabled: boolean
  initialHeight?: number
  minHeight?: number
  maxHeight?: number
  /** Defaults to workbench list height key when split is enabled. */
  persistHeightKey?: string | null
  /** Reserve space for preview pane when computing dynamic max height. */
  splitBodyBottomInset?: number
}

export type ResizablePaneOptions = {
  width: number
  onWidthChange?: (width: number) => void
  minWidth?: number
  maxWidth?: number
  widthDirection?: 'left' | 'right'
  widthSyncMode?: 'realtime' | 'throttle' | 'onEnd'
  split?: ResizablePaneSplitOptions
}

export function useResizablePane({
  width,
  onWidthChange,
  minWidth,
  maxWidth,
  widthDirection = 'left',
  widthSyncMode = 'onEnd',
  split,
}: ResizablePaneOptions) {
  const splitEnabled = split?.enabled ?? false
  const splitBodyRef = useRef<HTMLDivElement>(null)
  const [dynamicMaxHeight, setDynamicMaxHeight] = useState(split?.maxHeight ?? 600)
  const splitInset = split?.splitBodyBottomInset ?? 96
  const { minWidth: resolvedMinWidth, maxWidth: resolvedMaxWidth } = resolvePanelWidthBounds({
    minWidth,
    maxWidth,
  })

  const widthState = useResizableWidth(width, {
    minWidth: resolvedMinWidth,
    maxWidth: resolvedMaxWidth,
    onWidthChange,
    direction: widthDirection,
    syncMode: widthSyncMode,
  })

  const heightInitial =
    split?.initialHeight ??
    (split?.persistHeightKey === null
      ? 168
      : readStoredDimension(
          split?.persistHeightKey ?? RESIZABLE_STORAGE_KEYS.workbenchSidePanelListHeight,
          168
        ))

  const heightState = useResizableHeight(heightInitial, {
    minHeight: split?.minHeight ?? 72,
    maxHeight: splitEnabled ? dynamicMaxHeight : (split?.maxHeight ?? 600),
    syncMode: 'onEnd',
    persistHeightKey:
      splitEnabled && split?.persistHeightKey !== null
        ? (split?.persistHeightKey ?? RESIZABLE_STORAGE_KEYS.workbenchSidePanelListHeight)
        : undefined,
  })

  useEffect(() => {
    if (!splitEnabled) return
    const el = splitBodyRef.current
    if (!el) return
    const measure = () => {
      if (widthState.isDragging) return
      const next = Math.max(split?.minHeight ?? 72, el.clientHeight - splitInset)
      setDynamicMaxHeight((prev) => (prev === next ? prev : next))
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [splitEnabled, split?.minHeight, splitInset, widthState.isDragging])

  const isResizing = widthState.isDragging || (splitEnabled && heightState.isDragging)

  return {
    width: widthState.width,
    isWidthDragging: widthState.isDragging,
    onWidthHandleMouseDown: widthState.handleMouseDown,
    containerRef: widthState.containerRef,

    splitBodyRef,
    topPaneRef: heightState.containerRef,
    topPaneHeight: heightState.height,
    isHeightDragging: heightState.isDragging,
    onHeightHandleMouseDown: heightState.handleMouseDown,
    isResizing,
  }
}
