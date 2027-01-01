/** Shared attachment chip chrome (composer + human message). */

const CHIP_LAYOUT =
  'inline-flex h-12 min-h-12 max-w-[13.5rem] shrink-0 items-center gap-1.5 rounded-md px-1.5 py-1 text-xs font-medium text-foreground'

const CHIP_MOTION = 'transition-[background-color,border-color,box-shadow] duration-150 ease-out'

export const ATTACHMENT_CHIP_CLASS = `${CHIP_LAYOUT} ${CHIP_MOTION} border border-border/60 bg-background shadow-sm hover:border-border hover:bg-muted/60 hover:shadow-md`

export const MESSAGE_ATTACHMENT_CHIP_CLASS = `${CHIP_LAYOUT} ${CHIP_MOTION} border border-transparent bg-muted/20 shadow-sm hover:border-border/50 hover:bg-muted/50 hover:shadow-md`

export const ATTACHMENT_CHIP_LABEL_CLASS = 'min-w-0 flex-1 truncate'

export const ATTACHMENT_CHIP_THUMB_CLASS = 'h-10 w-10 shrink-0 rounded object-cover bg-muted/30'

/** Trailing icon control on attachment chips (remove, download). */
export const ATTACHMENT_CHIP_ICON_BUTTON_CLASS =
  'h-6 w-6 shrink-0 rounded-sm p-0 text-muted-foreground hover:bg-muted hover:text-foreground active:bg-muted/80'

/** Attachment grid inside a sent human message — no nested box border. */
export const HUMAN_MESSAGE_ATTACHMENT_TRAY_CLASS = 'mb-2 w-full space-y-2'

export const HUMAN_MESSAGE_ATTACHMENT_LIST_CLASS =
  'm-0 flex list-none flex-wrap justify-end gap-1.5 p-0'
