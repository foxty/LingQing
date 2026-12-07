/** localStorage keys for persisted resize dimensions. */

export const RESIZABLE_STORAGE_KEYS = {
  workbenchSidePanelListHeight: 'workspace-panel-list-height',
} as const

export function readStoredDimension(key: string, fallback: number): number {
  if (typeof window === 'undefined') return fallback
  const raw = window.localStorage.getItem(key)
  if (!raw) return fallback
  const parsed = Number(raw)
  return Number.isFinite(parsed) ? parsed : fallback
}

export function writeStoredDimension(key: string, value: number): void {
  try {
    window.localStorage.setItem(key, String(value))
  } catch {
    /* ignore quota */
  }
}
