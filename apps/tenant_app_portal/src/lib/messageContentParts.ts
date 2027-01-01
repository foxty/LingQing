import { getMessageAttachedArtifacts } from '@/lib/messageAttachedArtifacts'
import type { AttachedArtifact, ContentPart, MediaContentPart, Message } from '@/types'

/** History may project the persisted parts at the top level, or only include metadata. */
export function getMessageContentParts(message: Message): ContentPart[] | undefined {
  const parts = message.content_parts ?? message.message_metadata?.content_parts
  return parts?.length ? parts : undefined
}

export function buildMessageContentParts(
  text: string,
  artifacts: AttachedArtifact[],
  media: MediaContentPart[]
): ContentPart[] | undefined {
  if (!artifacts.length && !media.length) return undefined
  return [
    ...(text ? [{ type: 'text' as const, text }] : []),
    ...artifacts.map((artifact) => ({ ...artifact, type: 'artifact' as const })),
    ...media,
  ]
}

function attachmentIds(message: Message): string[] {
  const parts = getMessageContentParts(message)
  if (!parts) {
    return (getMessageAttachedArtifacts(message.message_metadata) ?? [])
      .map((artifact) => `artifact:${artifact.artifact_id ?? artifact.resource_id}`)
      .sort()
  }
  return parts
    .flatMap((part) => {
      if (part.type === 'text') return []
      if (part.type === 'artifact') return [`artifact:${part.artifact_id}`]
      return part.media_id ? [`media:${part.media_id}`] : []
    })
    .sort()
}

/** A history row can use normalized text/metadata and need not carry the SSE session ID. */
export function findAdmittedHumanMessage(
  history: Message[],
  optimistic: Message,
  previousIds: ReadonlySet<string>,
  messageId?: string
): Message | undefined {
  const expectedAttachments = attachmentIds(optimistic)
  return [...history].reverse().find((candidate) => {
    if (candidate.role !== 'human' || !candidate.message_id) return false
    if (messageId) return candidate.message_id === messageId
    if (previousIds.has(candidate.message_id)) return false

    // A media ID is scoped to the uploaded draft; text-only/legacy messages need a
    // freshness check as well (the first history page might not have loaded yet).
    const hasMedia = expectedAttachments.some((id) => id.startsWith('media:'))
    const candidateTime = Date.parse(candidate.timestamp ?? '')
    const optimisticTime = Date.parse(optimistic.timestamp ?? '')
    if (!hasMedia && Number.isFinite(candidateTime) && candidateTime < optimisticTime - 5000) {
      return false
    }

    const actualAttachments = attachmentIds(candidate)
    if (
      actualAttachments.length !== expectedAttachments.length ||
      !actualAttachments.every((id, idx) => id === expectedAttachments[idx])
    ) {
      return false
    }
    const displayedText = (message: Message) =>
      getMessageContentParts(message)
        ?.flatMap((part) => (part.type === 'text' ? [part.text] : []))
        .join('\n') ?? message.content
    return displayedText(candidate).trim() === displayedText(optimistic).trim()
  })
}
