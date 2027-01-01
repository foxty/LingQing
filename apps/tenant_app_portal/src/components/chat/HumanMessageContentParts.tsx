import HumanMessageAttachmentTray from './HumanMessageAttachmentTray'
import CollapsibleMessageBody from './CollapsibleMessageBody'
import type { ContentPart } from '@/types'
import './workbenchChatI18n'

export function HumanMessageText({ text }: { text: string }) {
  if (!text) return null
  return (
    <CollapsibleMessageBody
      contentLength={text.length}
      collapseCharThreshold={600}
      maxHeightClass="max-h-64"
      tone="default"
    >
      <p className="whitespace-pre-wrap break-words text-sm">{text}</p>
    </CollapsibleMessageBody>
  )
}

function partitionContentParts(parts: ContentPart[]) {
  const textParts: string[] = []
  const attachments: Array<Exclude<ContentPart, { type: 'text' }>> = []
  for (const part of parts) {
    if (part.type === 'text') textParts.push(part.text)
    else attachments.push(part)
  }
  return { textParts, attachments }
}

export default function HumanMessageContentParts({
  parts,
  threadId,
}: {
  parts: ContentPart[]
  threadId?: string
}) {
  const { textParts, attachments } = partitionContentParts(parts)

  return (
    <div className="flex w-full min-w-0 flex-col">
      {attachments.length > 0 ? (
        <HumanMessageAttachmentTray parts={attachments} threadId={threadId} />
      ) : null}
      {textParts.map((text, index) => (
        <HumanMessageText key={`text-${index}`} text={text} />
      ))}
    </div>
  )
}
