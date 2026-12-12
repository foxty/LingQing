import api from './api'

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
