import ContextChip from './ContextChip'
import {
  HUMAN_MESSAGE_ATTACHMENT_LIST_CLASS,
  HUMAN_MESSAGE_ATTACHMENT_TRAY_CLASS,
} from './attachmentChipStyles'
import MessageMediaAttachmentChip, {
  MessageAudioAttachmentSupplement,
} from './MessageMediaAttachmentChip'
import type { ContentPart, MediaContentPart } from '@/types'
import { useTranslation } from 'react-i18next'
import './workbenchChatI18n'

export default function HumanMessageAttachmentTray({
  parts,
  threadId,
}: {
  parts: Array<Exclude<ContentPart, { type: 'text' }>>
  threadId?: string
}) {
  const { t } = useTranslation()
  if (!parts.length) return null

  const audioParts = parts.filter(
    (part): part is MediaContentPart => part.type === 'audio' && part.status === 'ready'
  )

  return (
    <section
      className={HUMAN_MESSAGE_ATTACHMENT_TRAY_CLASS}
      aria-label={t('workbench.messageAttachments')}
    >
      <ul className={HUMAN_MESSAGE_ATTACHMENT_LIST_CLASS}>
        {parts.map((part, index) => (
          <li key={attachmentKey(part, index)} className="min-w-0">
            {part.type === 'artifact' ? (
              <ContextChip
                resource={{
                  ...part,
                  artifact_type: part.artifact_type ?? 'unknown',
                  title: part.inaccessible
                    ? t('workbench.artifactUnavailable')
                    : (part.title ?? t('workbench.attachmentArtifact')),
                }}
                readOnly
              />
            ) : (
              <MessageMediaAttachmentChip part={part} threadId={threadId} />
            )}
          </li>
        ))}
      </ul>
      {audioParts.length > 0 ? (
        <div className="flex w-full flex-col gap-2">
          {audioParts.map((part, index) => (
            <MessageAudioAttachmentSupplement
              key={`audio-supplement-${part.media_id ?? index}`}
              part={part}
              threadId={threadId}
            />
          ))}
        </div>
      ) : null}
    </section>
  )
}

function attachmentKey(part: Exclude<ContentPart, { type: 'text' }>, index: number): string {
  if (part.type === 'artifact') return `artifact-${part.artifact_id}-${index}`
  return `media-${part.type}-${part.media_id ?? index}-${index}`
}
