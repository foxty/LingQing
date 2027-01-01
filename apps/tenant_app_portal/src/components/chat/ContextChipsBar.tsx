/**
 * Selected artifacts and staged media inside the composer card.
 */

import ContextChip from './ContextChip'
import ComposerMediaChip from './ComposerMediaChip'
import type { DraftAttachment } from '@/hooks/useWorkbenchDraft'
import type { AttachedArtifact } from '@/types'
import { cn } from '@/lib/utils'

interface ContextChipsBarProps {
  resources: AttachedArtifact[]
  onRemove: (resource: AttachedArtifact) => void
  attachments: DraftAttachment[]
  onRemoveAttachment: (id: number) => void
  onRetryAttachment: (item: Extract<DraftAttachment, { state: 'failed' }>) => void
  disabled: boolean
  threadId?: string
  className?: string
}

export default function ContextChipsBar({
  resources,
  onRemove,
  attachments,
  onRemoveAttachment,
  onRetryAttachment,
  disabled,
  threadId,
  className,
}: ContextChipsBarProps) {
  if (!resources.length && !attachments.length) return null

  return (
    <div
      className={cn(
        'flex flex-wrap items-center gap-1.5 border-b border-border/60 px-2 pb-2 pt-2',
        className
      )}
    >
      {resources.map((resource) => (
        <ContextChip
          key={`artifact-${resource.artifact_id}`}
          resource={resource}
          readOnly={disabled}
          onRemove={() => onRemove(resource)}
        />
      ))}
      {attachments.map((item) => (
        <ComposerMediaChip
          key={item.id}
          item={item}
          threadId={threadId}
          disabled={disabled}
          onRemove={() => onRemoveAttachment(item.id)}
          onRetry={item.state === 'failed' ? () => onRetryAttachment(item) : undefined}
        />
      ))}
    </div>
  )
}
