export function normalizeWorkspacePrefix(prefix: string): string {
  return prefix.replace(/^\/+|\/+$/g, '')
}

export function joinWorkspacePath(prefix: string, segment: string): string {
  const base = normalizeWorkspacePrefix(prefix)
  const name = segment.replace(/^\/+|\/+$/g, '')
  if (!base) return name
  if (!name) return base
  return `${base}/${name}`
}

export function workspaceBreadcrumbSegments(prefix: string): string[] {
  const normalized = normalizeWorkspacePrefix(prefix)
  if (!normalized) return []
  return normalized.split('/').filter(Boolean)
}

export function prefixUpToSegment(prefix: string, index: number): string {
  const segments = workspaceBreadcrumbSegments(prefix)
  if (index < 0) return ''
  return segments.slice(0, index + 1).join('/')
}

export function isHtmlWorkspaceFile(path: string): boolean {
  return /\.html?$/i.test(path)
}

const PREVIEWABLE_SUFFIX = /\.(html?|css|js|mjs|md|json|svg|png|jpe?g|gif|webp|ico|mp4|webm|txt)$/i

export function canPreviewWorkspaceFile(path: string): boolean {
  return PREVIEWABLE_SUFFIX.test(path)
}

const TEXT_PREVIEW_SUFFIX = /\.(css|js|mjs|md|json|txt)$/i

/** Plain-text workspace files use a scrollable in-app preview instead of an iframe. */
export function isTextWorkspacePreviewFile(path: string): boolean {
  return TEXT_PREVIEW_SUFFIX.test(path)
}

export function isJsonWorkspacePreviewFile(path: string): boolean {
  return /\.json$/i.test(path)
}

/** Filename-based default; publish-workspace upgrades generic names from HTML `<title>`. */
export function defaultWorkspaceReportTitle(entryPath: string): string {
  const base = entryPath.split('/').pop() ?? 'Report'
  return (
    base
      .replace(/\.html$/i, '')
      .replace(/[-_]/g, ' ')
      .trim() || 'Report'
  )
}
