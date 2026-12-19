import config from '@/lib/config'

export function userWorkspaceAssetUrl(route: 'preview' | 'download', relativePath: string): string {
  const base = config.backendUrl.replace(/\/$/, '')
  const path = relativePath.replace(/^\//, '')
  const encoded = route === 'download' ? encodeURI(path) : path
  return `${base}/user-workspace/${route}/${encoded}`
}

export function workspaceFileAuthHeaders(): HeadersInit {
  const headers: HeadersInit = {}
  const token = localStorage.getItem('token')
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  return headers
}
