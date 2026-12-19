import { useNotification } from '@/hooks/useNotification'
import { useAuth } from '@/hooks/useAuth'
import { getApiErrorMessage } from '@/lib/api'
import { actionRules } from '@/lib/permissionRules'
import {
  getWorkspacePublishStatus,
  publishWorkspaceReport,
  refreshWorkspaceReport,
} from '@/lib/reportsApi'
import { userWorkspacePreviewUrl } from '@/lib/reportWorkspaceUrl'
import { downloadUserWorkspaceFile, listUserWorkspaceFiles } from '@/lib/userWorkspaceApi'
import {
  canPreviewWorkspaceFile,
  defaultWorkspaceReportTitle,
  isHtmlWorkspaceFile,
  joinWorkspacePath,
  workspaceBreadcrumbSegments,
} from '@/lib/workspaceExplorer'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

export function useWorkspaceExplorer(threadId?: string | null, onPublished?: () => void) {
  const { t } = useTranslation()
  const { hasAny } = useAuth()
  const { showSuccess, showError } = useNotification()
  const queryClient = useQueryClient()
  const canPublish = hasAny(actionRules.canCreateReport())

  const [currentPrefix, setCurrentPrefix] = useState('')
  const [globInput, setGlobInput] = useState('')
  const [appliedGlob, setAppliedGlob] = useState('')
  const [selectedPath, setSelectedPath] = useState<string | null>(null)

  useEffect(() => {
    const handle = window.setTimeout(() => setAppliedGlob(globInput.trim()), 350)
    return () => window.clearTimeout(handle)
  }, [globInput])

  const listQuery = useQuery({
    queryKey: ['user-workspace-files', currentPrefix, appliedGlob],
    queryFn: () =>
      listUserWorkspaceFiles({
        path_prefix: currentPrefix,
        name_glob: appliedGlob || undefined,
        max_files: 500,
      }),
  })

  const isSearchMode = listQuery.data?.mode === 'search' || appliedGlob.length > 0
  const folders = isSearchMode ? [] : (listQuery.data?.folders ?? [])
  const fileNames = listQuery.data?.files ?? []

  const breadcrumb = useMemo(() => workspaceBreadcrumbSegments(currentPrefix), [currentPrefix])
  const atRoot = breadcrumb.length === 0
  const isEmptyListing = !listQuery.isLoading && folders.length === 0 && fileNames.length === 0
  const canPreview = selectedPath ? canPreviewWorkspaceFile(selectedPath) : false
  const previewUrl = selectedPath && canPreview ? userWorkspacePreviewUrl(selectedPath) : null
  const selectedIsHtml = Boolean(selectedPath && isHtmlWorkspaceFile(selectedPath))

  const publishStatusQuery = useQuery({
    queryKey: ['workspace-publish-status', selectedPath],
    queryFn: () => getWorkspacePublishStatus(selectedPath!),
    enabled: Boolean(selectedPath && selectedIsHtml && canPublish),
  })

  const publishMutation = useMutation({
    mutationFn: () => {
      if (!selectedPath) {
        throw new Error('No entry file selected')
      }
      return publishWorkspaceReport({
        title: defaultWorkspaceReportTitle(selectedPath),
        entry_path: selectedPath,
        thread_id: threadId ?? undefined,
      })
    },
    onSuccess: () => {
      showSuccess(t('workspacePanel.publishSuccess'))
      void queryClient.invalidateQueries({ queryKey: ['user-workspace-files'] })
      void queryClient.invalidateQueries({ queryKey: ['reports'] })
      void queryClient.invalidateQueries({ queryKey: ['workspace-publish-status', selectedPath] })
      onPublished?.()
    },
    onError: (err) => {
      showError(getApiErrorMessage(err, t('workspacePanel.publishFailed')))
      void queryClient.invalidateQueries({ queryKey: ['workspace-publish-status', selectedPath] })
    },
  })

  const downloadFile = async (path: string) => {
    try {
      await downloadUserWorkspaceFile(path)
    } catch {
      showError(t('workspacePanel.downloadFailed'))
    }
  }

  const refreshMutation = useMutation({
    mutationFn: () => {
      if (!selectedPath) {
        throw new Error('No entry file selected')
      }
      return refreshWorkspaceReport(selectedPath)
    },
    onSuccess: (result) => {
      showSuccess(t('workspacePanel.refreshSuccess', { count: result.published_assets_count }))
      void queryClient.invalidateQueries({ queryKey: ['reports'] })
      void queryClient.invalidateQueries({ queryKey: ['workspace-publish-status', selectedPath] })
    },
    onError: (err) => {
      showError(getApiErrorMessage(err, t('workspacePanel.refreshFailed')))
    },
  })

  const resolveFullPath = (relativeName: string) =>
    isSearchMode ? relativeName : joinWorkspacePath(currentPrefix, relativeName)

  const selectFile = (relativeName: string) => {
    setSelectedPath(resolveFullPath(relativeName))
  }

  const openFolder = (name: string) => {
    setCurrentPrefix(joinWorkspacePath(currentPrefix, name))
    setSelectedPath(null)
  }

  const goToRoot = () => {
    setCurrentPrefix('')
    setSelectedPath(null)
  }

  return {
    canPublish,
    currentPrefix,
    globInput,
    setGlobInput,
    appliedGlob,
    selectedPath,
    listQuery,
    isSearchMode,
    folders,
    fileNames,
    breadcrumb,
    atRoot,
    isEmptyListing,
    previewUrl,
    canPreview,
    publishStatusQuery,
    publishMutation,
    refreshMutation,
    downloadFile,
    selectFile,
    openFolder,
    goToRoot,
    setCurrentPrefix,
    setSelectedPath,
    resolveFullPath,
  }
}
