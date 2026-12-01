import { useTranslation } from 'react-i18next'

type WorkspacePreviewPaneProps = {
  previewUrl: string | null
  selectedPath: string | null
  canPreview: boolean
  suspendPointerEvents?: boolean
}

export function WorkspacePreviewPane({
  previewUrl,
  selectedPath,
  canPreview,
  suspendPointerEvents = false,
}: WorkspacePreviewPaneProps) {
  const { t } = useTranslation()

  return (
    <div className="min-h-0 flex-1 overflow-hidden">
      {previewUrl ? (
        <iframe
          src={previewUrl}
          title={selectedPath ?? 'workspace-preview'}
          className={`block h-full min-h-[12rem] w-full border-0 ${suspendPointerEvents ? 'pointer-events-none' : ''}`}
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