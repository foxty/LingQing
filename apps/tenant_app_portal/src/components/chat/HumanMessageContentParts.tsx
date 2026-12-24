import { useTranslation } from 'react-i18next'
import type { ContentPart } from '@/types'
import ChatMediaPartView from './ChatMediaPartView'
import CollapsibleMessageBody from './CollapsibleMessageBody'
import ContextChip from './ContextChip'
import './workbenchChatI18n'

export function HumanMessageText({ text }: { text: string }) {
  if (!text) return null
  return (
    <CollapsibleMessageBody
      contentLength={text.length}
      collapseCharThreshold={600}
      maxHeightClass="max-h-64"
      tone="onPrimary"
    >
      <p className="whitespace-pre-wrap break-words text-sm">{text}</p>
    </CollapsibleMessageBody>
  )
}

export default function HumanMessageContentParts({
  parts,
  threadId,
}: {
  parts: ContentPart[]
  threadId?: string
}) {
  const { t } = useTranslation()
  return (
    <div className="space-y-2">
      {parts.map((part, index) => {
        switch (part.type) {
          case 'text':
            return <HumanMessageText key={`text-${index}`} text={part.text} />
          case 'artifact':
            return (
              <div key={`artifact-${part.artifact_id}-${index}`}>
                <ContextChip
                  resource={{
                    ...part,
                    artifact_type: part.artifact_type ?? 'unknown',
                    title: part.inaccessible
                      ? t('workbench.artifactUnavailable')
                      : (part.title ?? t('workbench.attachmentArtifact')),
                  }}
                  readOnly
                  variant="message"
                />
              </div>
            )
          default:
            return (
              <ChatMediaPartView
                key={`${threadId ?? ''}-${part.media_id ?? part.type}-${index}`}
                threadId={threadId}
                part={part}
              />
            )
        }
      })}
    </div>
  )
}
