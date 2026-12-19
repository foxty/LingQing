import '@/components/workspace/workspacePanel.i18n'
import { Button } from '@/components/ui/button'
import { ResizeHandle, useResizablePane } from '@/components/resizable'
import { WorkspaceExplorerToolbar } from '@/components/workspace/WorkspaceExplorerToolbar'
import { WorkspaceFileRow } from '@/components/workspace/WorkspaceFileRow'
import { WorkspacePreviewPane } from '@/components/workspace/WorkspacePreviewPane'
import { useWorkspaceExplorer } from '@/hooks/useWorkspaceExplorer'
import { prefixUpToSegment } from '@/lib/workspaceExplorer'
import { Folder, FolderOpen, RefreshCw, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'

type WorkspacePanelProps = {
  width: number
  onWidthChange: (width: number) => void
  onCollapse: () => void
  threadId?: string | null
  onPublished?: () => void
}

export default function WorkspacePanel({
  width,
  onWidthChange,
  onCollapse,
  threadId,
  onPublished,
}: WorkspacePanelProps) {
  const { t } = useTranslation()

  const explorer = useWorkspaceExplorer(threadId, onPublished)

  const resize = useResizablePane({
    width,
    onWidthChange,
    split: { enabled: true },
  })

  return (
    <div
      ref={resize.containerRef}
      className="relative flex h-full select-none flex-col border-l bg-background"
      style={{
        width: `${resize.width}px`,
        willChange: resize.isWidthDragging ? 'width' : 'auto',
        contain: 'layout style paint',
      }}
    >
      <ResizeHandle
        onMouseDown={resize.onWidthHandleMouseDown}
        isDragging={resize.isWidthDragging}
        position="left"
        className="z-30 hover:bg-primary/15"
      />

      <div className="flex shrink-0 items-center justify-between gap-2 border-b p-3">
        <div className="flex min-w-0 items-center gap-2">
          <FolderOpen className="h-4 w-4 shrink-0 text-muted-foreground" />
          <h3 className="truncate text-sm font-semibold">{t('workspacePanel.title')}</h3>
        </div>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            className="h-6 w-6 p-0"
            title={t('workspacePanel.refresh')}
            disabled={explorer.listQuery.isFetching}
            onClick={() => void explorer.listQuery.refetch()}
          >
            <RefreshCw
              className={`h-4 w-4 ${explorer.listQuery.isFetching ? 'animate-spin' : ''}`}
            />
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="h-6 w-6 p-0"
            title={t('workspacePanel.collapse')}
            onClick={onCollapse}
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>

      <WorkspaceExplorerToolbar
        globInput={explorer.globInput}
        onGlobInputChange={explorer.setGlobInput}
        isSearchMode={explorer.isSearchMode}
        atRoot={explorer.atRoot}
        breadcrumb={explorer.breadcrumb}
        truncated={explorer.listQuery.data?.truncated}
        onGoRoot={explorer.goToRoot}
        onBreadcrumbSegment={(index) => {
          explorer.setCurrentPrefix(prefixUpToSegment(explorer.currentPrefix, index))
          explorer.setSelectedPath(null)
        }}
      />

      <div ref={resize.splitBodyRef} className="flex min-h-0 flex-1 flex-col">
        <div
          ref={resize.topPaneRef}
          className="min-h-0 shrink-0 overflow-x-hidden overflow-y-auto"
          style={{
            height: resize.topPaneHeight,
            willChange: resize.isHeightDragging ? 'height' : 'auto',
          }}
        >
          {explorer.listQuery.isLoading ? (
            <p className="p-3 text-xs text-muted-foreground">{t('common.loading')}</p>
          ) : explorer.isEmptyListing ? (
            <p className="p-3 text-xs text-muted-foreground">
              {explorer.appliedGlob
                ? t('workspacePanel.emptySearch')
                : t('workspacePanel.emptyDir')}
            </p>
          ) : (
            <div className="divide-y">
              {explorer.folders.map((name) => (
                <button
                  key={`dir-${name}`}
                  type="button"
                  className="flex w-full items-center gap-2 border-l-2 border-transparent px-3 py-2.5 text-left text-xs hover:bg-accent/80"
                  onClick={() => explorer.openFolder(name)}
                >
                  <Folder className="h-4 w-4 shrink-0 text-primary/80" />
                  <span className="truncate font-semibold text-foreground">{name}</span>
                </button>
              ))}
              {explorer.fileNames.map((name) => {
                const fullPath = explorer.resolveFullPath(name)
                return (
                  <WorkspaceFileRow
                    key={`file-${fullPath}`}
                    name={name}
                    fullPath={fullPath}
                    selected={explorer.selectedPath === fullPath}
                    isSearchMode={explorer.isSearchMode}
                    canPublish={explorer.canPublish}
                    publishPending={explorer.publishMutation.isPending}
                    refreshPending={explorer.refreshMutation.isPending}
                    publishStatus={explorer.publishStatusQuery.data}
                    publishStatusLoading={explorer.publishStatusQuery.isLoading}
                    onSelect={() => explorer.selectFile(name)}
                    onPublish={() => {
                      if (explorer.selectedPath !== fullPath) {
                        explorer.selectFile(name)
                      }
                      explorer.publishMutation.mutate()
                    }}
                    onRefresh={() => {
                      if (explorer.selectedPath !== fullPath) {
                        explorer.selectFile(name)
                      }
                      explorer.refreshMutation.mutate()
                    }}
                    onDownload={(path) => void explorer.downloadFile(path)}
                    onOpenReport={(id) => {
                      window.open(`/reports/${id}`, '_blank', 'noopener,noreferrer')
                    }}
                  />
                )
              })}
            </div>
          )}
        </div>

        <ResizeHandle
          variant="bar"
          position="bottom"
          onMouseDown={resize.onHeightHandleMouseDown}
          isDragging={resize.isHeightDragging}
        />

        <WorkspacePreviewPane
          previewUrl={explorer.previewUrl}
          selectedPath={explorer.selectedPath}
          canPreview={explorer.canPreview}
          suspendPointerEvents={resize.isResizing}
        />
      </div>
    </div>
  )
}
