import config from '@/lib/config'

export const REPORT_STORAGE_WORKSPACE = 'workspace'

export function isWorkspaceReport(metadata?: Record<string, unknown> | null): boolean {
  return metadata?.storage === REPORT_STORAGE_WORKSPACE
}

/** Workspace asset path relative to published base_path (for /reports/{id}/workspace/...). */
export function workspaceEntryAssetPath(metadata?: Record<string, unknown> | null): string {
  const explicit = metadata?.entry_asset_path
  if (typeof explicit === 'string' && explicit.trim()) {
    return explicit.replace(/^\//, '')
  }
  const entry = typeof metadata?.entry_path === 'string' ? metadata.entry_path : ''
  const base = typeof metadata?.base_path === 'string' ? metadata.base_path : ''
  if (entry && base && entry.startsWith(`${base}/`)) {
    return entry.slice(base.length + 1)
  }
  if (entry) {
    const parts = entry.split('/')
    return parts[parts.length - 1] || 'index.html'
  }
  return 'index.html'
}

export function reportWorkspaceAssetUrl(reportId: number, assetPath: string): string {
  const base = config.backendUrl.replace(/\/$/, '')
  const path = assetPath.replace(/^\//, '')
  return `${base}/reports/${reportId}/workspace/${path}`
}

export function reportWorkspaceEntryUrl(
  reportId: number,
  metadata?: Record<string, unknown> | null
): string {
  return reportWorkspaceAssetUrl(reportId, workspaceEntryAssetPath(metadata))
}

export function userWorkspacePreviewUrl(relativePath: string): string {
  const base = config.backendUrl.replace(/\/$/, '')
  const path = relativePath.replace(/^\//, '')
  return `${base}/user-workspace/preview/${path}`
}
