import { cn } from '@/lib/utils'
import type { ReactNode } from 'react'
import {
  ATTACHMENT_CHIP_CLASS,
  ATTACHMENT_CHIP_LABEL_CLASS,
  MESSAGE_ATTACHMENT_CHIP_CLASS,
} from './attachmentChipStyles'

interface AttachmentChipProps {
  label: ReactNode
  title?: string
  leading?: ReactNode
  trailing?: ReactNode
  suffix?: ReactNode
  className?: string
  variant?: 'composer' | 'message'
}

export default function AttachmentChip({
  label,
  title,
  leading,
  trailing,
  suffix,
  className,
  variant = 'composer',
}: AttachmentChipProps) {
  return (
    <span
      className={cn(
        variant === 'message' ? MESSAGE_ATTACHMENT_CHIP_CLASS : ATTACHMENT_CHIP_CLASS,
        className
      )}
      title={title}
    >
      {leading}
      <span className={ATTACHMENT_CHIP_LABEL_CLASS}>{label}</span>
      {suffix}
      {trailing}
    </span>
  )
}
