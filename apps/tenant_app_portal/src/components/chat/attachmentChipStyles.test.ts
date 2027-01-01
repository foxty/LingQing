import { describe, expect, it } from 'vitest'
import {
  ATTACHMENT_CHIP_CLASS,
  ATTACHMENT_CHIP_ICON_BUTTON_CLASS,
  MESSAGE_ATTACHMENT_CHIP_CLASS,
} from './attachmentChipStyles'

describe('attachmentChipStyles', () => {
  it('exposes composer and message chip surfaces with hover', () => {
    expect(ATTACHMENT_CHIP_CLASS).toContain('hover:')
    expect(MESSAGE_ATTACHMENT_CHIP_CLASS).toContain('hover:')
    expect(ATTACHMENT_CHIP_CLASS).not.toBe(MESSAGE_ATTACHMENT_CHIP_CLASS)
  })

  it('styles trailing icon buttons with visible hover', () => {
    expect(ATTACHMENT_CHIP_ICON_BUTTON_CLASS).toContain('hover:bg-muted')
    expect(ATTACHMENT_CHIP_ICON_BUTTON_CLASS).not.toContain('hover:bg-transparent')
  })
})
