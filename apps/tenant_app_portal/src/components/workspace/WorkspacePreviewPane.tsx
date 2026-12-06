import { isJsonWorkspacePreviewFile, isTextWorkspacePreviewFile } from '@/lib/workspaceExplorer'
import { cn } from '@/lib/utils'
import {
  fetchWorkspaceTextPreview,
  formatWorkspacePreviewBytes,
  WORKSPACE_SERVER_PREVIEW_MAX_BYTES,
  WORKSPACE_TEXT_PREVIEW_MAX_BYTES,
  WorkspacePreviewTooLargeError,
} from '@/lib/workspaceTextPreview'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

type WorkspacePreviewPaneProps = {
  previewUrl: string | null
  selectedPath: string | null
  canPreview: boolean
  suspendPointerEvents?: boolean
}

function WorkspaceTextPreview({ path }: { path: string }) {
  const { t } = useTranslation()
  const query = useQuery({
    queryKey: ['workspace-text-preview', path, WORKSPACE_TEXT_PREVIEW_MAX_BYTES],
    queryFn: () => fetchWorkspaceTextPreview(path),
  })

  if (query.isLoading) {
    return (
      <p className="p-3 text-xs text-muted-foreground">{t('common.loading')}</p>
    )
  }

  if (query.isError) {
    if (query.error instanceof WorkspacePreviewTooLargeError) {
      return (
        <p className="p-3 text-xs text-muted-foreground">
          {t('workspacePanel.previewTooLarge', {
            size: formatWorkspacePreviewBytes(
              query.error.maxBytes || WORKSPACE_SERVER_PREVIEW_MAX_BYTES
            ),
          })}
        </p>
      )
    }
    return (
      <p className="p-3 text-xs text-destructive">{t('workspacePanel.previewLoadFailed')}</p>
    )
  }

  const preview = query.data
  const preserveJsonLines = isJsonWorkspacePreviewFile(path)

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
      {preview?.truncated ? (
        <p className="shrink-0 border-b bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          {t('workspacePanel.previewTruncated', {
            size: formatWorkspacePreviewBytes(WORKSPACE_TEXT_PREVIEW_MAX_BYTES),
          })}
        </p>
      ) : null}
      <pre
        className={cn(
          'min-h-0 min-w-0 flex-1 overflow-auto border-0 bg-muted/30 p-3 font-mono text-xs',
          preserveJsonLines ? 'whitespace-pre' : 'whitespace-pre-wrap break-words'
        )}
      >
        {preview?.text ?? ''}
      </pre>
    </div>
  )
}

export function WorkspacePreviewPane({
  previewUrl,
  selectedPath,
  canPreview,
  suspendPointerEvents = false,
}: WorkspacePreviewPaneProps) {
  const { t } = useTranslation()
  const useTextPreview = Boolean(selectedPath && isTextWorkspacePreviewFile(selectedPath))

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
      {previewUrl && selectedPath && useTextPreview ? (
        <WorkspaceTextPreview path={selectedPath} />
      ) : previewUrl ? (
        <iframe
          src={previewUrl}
          title={selectedPath ?? 'workspace-preview'}
          className={`block min-h-0 flex-1 w-full border-0 ${suspendPointerEvents ? 'pointer-events-none' : ''}`}
          sandbox="allow-scripts allow-same-origin allow-forms"
        />
      ) : (
        <div className="flex h-full min-h-[8rem] items-center justify-center px-4 text-center text-xs text-muted-foreground">
          {!selectedPath
            ? t('workspacePanel.selectFile')
            : !canPreview
              ? t('workspacePanel.previewUnavailable')
              : null}
        </div>
      )}
    </div>
  )
}