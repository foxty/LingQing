/**
 * Context Chips Bar Component
 * Displays selected resource chips in a flex-wrap row above the textarea.
 */

import ContextChip from './ContextChip'
import { Button } from '@/components/ui/button'
import type { DraftAttachment } from '@/hooks/useWorkbenchDraft'
import type { AttachedArtifact } from '@/types'
import { cn } from '@/lib/utils'
import { AlertCircle, Loader2, Paperclip, RotateCw, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'

interface ContextChipsBarProps {
  resources: AttachedArtifact[]
  onRemove: (resource: AttachedArtifact) => void
  attachments: DraftAttachment[]
  onRemoveAttachment: (id: number) => void
  onRetryAttachment: (item: Extract<DraftAttachment, { state: 'failed' }>) => void
  disabled: boolean
}

export default function ContextChipsBar({
  resources,
  onRemove,
  attachments,
  onRemoveAttachment,
  onRetryAttachment,
  disabled,
}: ContextChipsBarProps) {
  const { t } = useTranslation()
  if (!resources.length && !attachments.length) return null

  return (
    <div className="flex flex-wrap items-start gap-1.5 px-0.5">
      {resources.map((resource) => (
        <ContextChip
          key={`artifact-${resource.artifact_id}`}
          resource={resource}
          readOnly={disabled}
          onRemove={() => onRemove(resource)}
        />
      ))}
      {attachments.map((item) => {
        const failed = item.state === 'failed'
        return (
          <div
            key={item.id}
            className={cn(
              'min-w-0 max-w-sm',
              failed && 'rounded-md border border-destructive/60 bg-destructive/5 p-1.5'
            )}
            role={failed ? 'alert' : undefined}
          >
            <div
              className={cn(
                'inline-flex max-w-full items-center gap-1 text-xs',
                !failed && 'rounded-md border border-border bg-secondary px-2'
              )}
            >
              {item.state === 'uploading' ? (
                <Loader2 className="h-3 w-3 shrink-0 animate-spin" aria-hidden />
              ) : failed ? (
                <AlertCircle className="h-3.5 w-3.5 shrink-0 text-destructive" aria-hidden />
              ) : (
                <Paperclip className="h-3 w-3 shrink-0" aria-hidden />
              )}
              <span className="max-w-40 truncate" title={item.filename}>
                {item.filename}
              </span>
              {item.state === 'uploading' ? (
                <span className="text-muted-foreground" role="status">
                  {t('workbench.mediaUploading')}
                </span>
              ) : null}
              {failed ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 shrink-0 text-destructive hover:text-destructive"
                  disabled={disabled}
                  aria-label={t('workbench.retryMedia', { filename: item.filename })}
                  onClick={() => onRetryAttachment(item)}
                >
                  <RotateCw className="h-3 w-3" />
                </Button>
              ) : null}
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-7 w-7 shrink-0"
                disabled={disabled}
                aria-label={t('workbench.removeMedia', { filename: item.filename })}
                onClick={() => onRemoveAttachment(item.id)}
              >
                <X className="h-3 w-3" />
              </Button>
            </div>
            {failed ? (
              <p className="mt-1.5 pl-0.5 text-xs leading-snug text-destructive">{item.error}</p>
            ) : null}
          </div>
        )
      })}
    </div>
  )
}
