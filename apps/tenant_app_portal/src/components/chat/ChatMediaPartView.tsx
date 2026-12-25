/** @deprecated Prefer MessageMediaAttachmentChip inside HumanMessageAttachmentTray. */
import MessageMediaAttachmentChip, {
  MessageAudioAttachmentSupplement,
} from './MessageMediaAttachmentChip'
import type { MediaContentPart } from '@/types'

export { MessageAudioAttachmentSupplement }

export default function ChatMediaPartView({
  part,
  threadId,
}: {
  part: MediaContentPart
  threadId?: string
}) {
  if (part.type === 'audio') {
    return (
      <div className="flex min-w-0 max-w-full flex-col items-end gap-1.5">
        <MessageMediaAttachmentChip part={part} threadId={threadId} />
        <MessageAudioAttachmentSupplement part={part} threadId={threadId} />
      </div>
    )
  }
  return <MessageMediaAttachmentChip part={part} threadId={threadId} />
}
