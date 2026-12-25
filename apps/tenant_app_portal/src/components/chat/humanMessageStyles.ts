/**
 * Operator (human) message chrome — neutral card + light accent ring (DESIGN.md §2:
 * neutrals dominate; solid primary reserved for CTAs like Send).
 */
import { ATTACHMENT_CHIP_CLASS } from './attachmentChipStyles'

export const HUMAN_MESSAGE_BUBBLE_SHELL = 'border border-border bg-card text-foreground shadow-sm'

export const HUMAN_MESSAGE_META = 'text-muted-foreground'

export const HUMAN_MESSAGE_AVATAR = 'bg-primary/12 text-primary ring-1 ring-primary/20'

/** @deprecated Use ATTACHMENT_CHIP_CLASS — kept for any external imports */
export const HUMAN_MESSAGE_INLINE_CHIP = ATTACHMENT_CHIP_CLASS
