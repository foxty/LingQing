import api from './api'
import { userWorkspaceAssetUrl, workspaceFileAuthHeaders } from '@/lib/workspaceFileHttp'

export type UserWorkspaceListMode = 'browse' | 'search' | 'flat'

export interface UserWorkspaceListResult {
  mode?: UserWorkspaceListMode
  folders?: string[]
  files: string[]
  truncated: boolean
  path_prefix?: string
  name_glob?: string | null
}

export async function listUserWorkspaceFiles(params?: {
  path_prefix?: string
  name_glob?: string
  max_files?: number
  immediate?: boolean
}): Promise<UserWorkspaceListResult> {
  const hasGlob = Boolean(params?.name_glob?.trim())
  const response = await api.get<UserWorkspaceListResult>('/user-workspace/files', {
    params: {
      immediate: hasGlob ? false : (params?.immediate ?? true),
      ...params,
    },
  })
  return response.data
}

/** Download a workspace file with the same auth as other API calls (Bearer + cookies). */
export async function downloadUserWorkspaceFile(relativePath: string): Promise<void> {
  const url = userWorkspaceAssetUrl('download', relativePath)
  const path = relativePath.replace(/^\//, '')
  const response = await fetch(url, {
    credentials: 'include',
    headers: workspaceFileAuthHeaders(),
  })
  if (!response.ok) {
    throw new Error('workspace_download_failed')
  }
  const blob = await response.blob()
  const filename = path.split('/').pop() ?? 'download'
  const objectUrl = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  link.rel = 'noopener'
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(objectUrl)
}
