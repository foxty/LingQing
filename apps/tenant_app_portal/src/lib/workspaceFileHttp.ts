import config from '@/lib/config'

/** Same-origin user-workspace preview/download routes (cookie auth on allowlisted GET paths). */
export function userWorkspaceAssetUrl(route: 'preview' | 'download', relativePath: string): string {
  const base = config.backendUrl.replace(/\/$/, '')
  const path = relativePath.replace(/^\//, '')
  const encoded = route === 'download' ? encodeURI(path) : path
  return `${base}/user-workspace/${route}/${encoded}`
}
