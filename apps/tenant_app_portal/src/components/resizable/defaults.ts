/**
 * Shared side-panel width bounds as a fraction of the viewport.
 * Absolute px floors/ceilings avoid unusably small or full-screen panels on mobile/desktop.
 */

export const RESIZABLE_PANEL_DEFAULTS = {
  initialWidthFraction: 0.42,
  minWidthFraction: 0.2,
  maxWidthFraction: 0.75,
  absoluteMinPx: 280,
  absoluteMaxPx: 1200,
} as const

export function viewportInnerWidth(fallback = 1200): number {
  return typeof window !== 'undefined' ? window.innerWidth : fallback
}

export function panelWidthFromViewportFraction(
  fraction: number,
  {
    absoluteMinPx = RESIZABLE_PANEL_DEFAULTS.absoluteMinPx,
    absoluteMaxPx = RESIZABLE_PANEL_DEFAULTS.absoluteMaxPx,
  } = {}
): number {
  const raw = Math.round(viewportInnerWidth() * fraction)
  return Math.min(Math.max(raw, absoluteMinPx), absoluteMaxPx)
}

export function defaultPanelInitialWidth(): number {
  return panelWidthFromViewportFraction(RESIZABLE_PANEL_DEFAULTS.initialWidthFraction)
}

export function defaultPanelMinWidth(overridePx?: number): number {
  if (overridePx !== undefined) return overridePx
  return panelWidthFromViewportFraction(RESIZABLE_PANEL_DEFAULTS.minWidthFraction, {
    absoluteMinPx: RESIZABLE_PANEL_DEFAULTS.absoluteMinPx,
    absoluteMaxPx: RESIZABLE_PANEL_DEFAULTS.absoluteMaxPx,
  })
}

export function defaultPanelMaxWidth(overridePx?: number): number {
  if (overridePx !== undefined) return overridePx
  return panelWidthFromViewportFraction(RESIZABLE_PANEL_DEFAULTS.maxWidthFraction, {
    absoluteMinPx: RESIZABLE_PANEL_DEFAULTS.absoluteMinPx,
    absoluteMaxPx: RESIZABLE_PANEL_DEFAULTS.absoluteMaxPx,
  })
}

export function resolvePanelWidthBounds(options?: { minWidth?: number; maxWidth?: number }) {
  return {
    minWidth: defaultPanelMinWidth(options?.minWidth),
    maxWidth: defaultPanelMaxWidth(options?.maxWidth),
  }
}
