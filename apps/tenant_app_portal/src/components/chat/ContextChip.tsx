/**
 * Context Chip Component
 * Displays a selected resource as a removable chip in the chat input area.
 */

import AttachmentChip from './AttachmentChip'
import { ATTACHMENT_CHIP_ICON_BUTTON_CLASS } from './attachmentChipStyles'
import { Button } from '@/components/ui/button'
import type { AttachedArtifact } from '@/types'
import { BarChart3, FileText, Database, Clock, AppWindow, X, FileSpreadsheet } from 'lucide-react'

interface ContextChipProps {
  resource: AttachedArtifact
  onRemove?: () => void
  readOnly?: boolean
}

const RESOURCE_TYPE_CONFIG: Record<string, { icon: React.ReactNode }> = {
  dashboard: { icon: <BarChart3 className="w-3 h-3" /> },
  chart: { icon: <BarChart3 className="w-3 h-3" /> },
  report: { icon: <FileSpreadsheet className="w-3 h-3" /> },
  scheduled_task: { icon: <Clock className="w-3 h-3" /> },
  app: { icon: <AppWindow className="w-3 h-3" /> },
  code: { icon: <FileText className="w-3 h-3" /> },
  iframe: { icon: <AppWindow className="w-3 h-3" /> },
  data_preview: { icon: <Database className="w-3 h-3" /> },
  document: { icon: <FileText className="w-3 h-3" /> },
  asset: { icon: <Database className="w-3 h-3" /> },
}

export default function ContextChip({ resource, onRemove, readOnly = false }: ContextChipProps) {
  const typeKey = resource.artifact_type ?? resource.resource_type ?? 'unknown'
  const config = RESOURCE_TYPE_CONFIG[typeKey] ?? {
    icon: <FileText className="w-3 h-3" />,
  }

  const displayTitle = resource.subtitle
    ? `${resource.title} (${resource.subtitle})`
    : resource.title

  return (
    <AttachmentChip
      variant={readOnly ? 'message' : 'composer'}
      label={displayTitle}
      title={displayTitle}
      leading={config.icon}
      trailing={
        !readOnly && onRemove ? (
          <Button
            variant="ghost"
            size="icon"
            className={ATTACHMENT_CHIP_ICON_BUTTON_CLASS}
            onClick={onRemove}
          >
            <X className="w-3 h-3" />
          </Button>
        ) : undefined
      }
    />
  )
}
