import EntityAvatar from '@/components/shared/EntityAvatar'
import { formatUserInitials } from '@/lib/userDisplay'
import { useAuth } from '@/hooks/useAuth'
import { Paperclip } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import './aiTurnMessageI18n'
import { Message } from '@/types'
import { getMessageAttachedArtifacts } from '@/lib/messageAttachedArtifacts'
import { getMessageContentParts } from '@/lib/messageContentParts'
import { usePreferredDateTimeFormat, usePreferredTimezone } from '@/hooks/useCurrentUserProfile'
import { formatChatTimestamp } from '@/lib/dateTime'
import HumanMessageContentParts, { HumanMessageText } from './HumanMessageContentParts'
import ContextChip from './ContextChip'
import {
  HUMAN_MESSAGE_ATTACHMENT_LIST_CLASS,
  HUMAN_MESSAGE_ATTACHMENT_TRAY_CLASS,
} from './attachmentChipStyles'
import CopyIconButton, { useCopyToClipboard } from '@/components/shared/CopyIconButton'
import { cn } from '@/lib/utils'
import { getHumanMessageBubbleWidthClass } from './aiTurnMessageUtils'
import {
  HUMAN_MESSAGE_AVATAR,
  HUMAN_MESSAGE_BUBBLE_SHELL,
  HUMAN_MESSAGE_META,
} from './humanMessageStyles'

interface HumanMessageProps {
  message: Message
  threadId?: string
  wideChatMeasure?: boolean
}

export default function HumanMessage({
  message,
  threadId,
  wideChatMeasure = false,
}: HumanMessageProps) {
  const { user } = useAuth()
  const { t, i18n } = useTranslation()
  const timeZone = usePreferredTimezone()
  const dateTimeFormat = usePreferredDateTimeFormat()
  const contextResources = getMessageAttachedArtifacts(message.message_metadata)
  const contentParts = getMessageContentParts(message)
  const copyText = contentParts
    ? contentParts.flatMap((part) => (part.type === 'text' ? [part.text] : [])).join('\n')
    : message.content
  const resetKey = message.message_id
  const { status: copyStatus, copy } = useCopyToClipboard(copyText, resetKey)

  const formattedTimestamp = message.timestamp
    ? formatChatTimestamp(message.timestamp, {
        timeZone,
        locale: i18n.language,
        formatId: dateTimeFormat,
      })
    : ''

  return (
    <div className="flex items-start gap-3 flex-row-reverse">
      <EntityAvatar
        variant="user"
        className={HUMAN_MESSAGE_AVATAR}
        label={formatUserInitials(user?.username ?? '')}
      />
      <div className="flex min-w-0 flex-1 flex-col items-end space-y-1">
        <div
          className={cn(
            'overflow-hidden rounded-lg px-4 py-2',
            HUMAN_MESSAGE_BUBBLE_SHELL,
            getHumanMessageBubbleWidthClass(wideChatMeasure)
          )}
        >
          {!contentParts && contextResources && contextResources.length > 0 && (
            <section
              className={HUMAN_MESSAGE_ATTACHMENT_TRAY_CLASS}
              aria-label={t('workbench.messageAttachments')}
            >
              <ul className={HUMAN_MESSAGE_ATTACHMENT_LIST_CLASS}>
                {contextResources.map((resource) => (
                  <li
                    key={`artifact-${resource.artifact_id ?? resource.resource_id}`}
                    className="min-w-0"
                  >
                    <ContextChip resource={resource} readOnly />
                  </li>
                ))}
              </ul>
            </section>
          )}
          {!contentParts && message.artifact && (
            <div className="mb-2 flex w-fit items-center gap-1 rounded-md bg-muted px-2 py-1 text-xs">
              <Paperclip className="h-3 w-3" />
              <span className="font-medium">{message.artifact.title}</span>
            </div>
          )}
          {contentParts ? (
            <HumanMessageContentParts parts={contentParts} threadId={threadId} />
          ) : (
            <HumanMessageText text={message.content} />
          )}
          {copyStatus === 'error' ? (
            <p className="mt-1 text-right text-[11px] text-destructive">
              {t('workbench.copyFailed')}
            </p>
          ) : null}
          <div
            className={cn(
              'mt-2 flex min-w-0 flex-wrap items-center justify-end gap-2 text-xs',
              HUMAN_MESSAGE_META
            )}
          >
            {formattedTimestamp ? (
              <span className="shrink-0 tabular-nums">{formattedTimestamp}</span>
            ) : null}
            {copyText ? (
              <CopyIconButton
                status={copyStatus}
                onCopy={() => void copy()}
                label={t('workbench.copyHumanMessage')}
                copiedLabel={t('workbench.copied')}
                variant="default"
              />
            ) : null}
          </div>
        </div>
      </div>
    </div>
  )
}
