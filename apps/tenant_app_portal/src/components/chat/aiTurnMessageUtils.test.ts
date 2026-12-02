import { describe, expect, it } from 'vitest'
import { getChatBubbleMaxWidthClass, getChatBubbleWidthClass } from './aiTurnMessageUtils'

describe('chat bubble width', () => {
  it('uses narrow max width by default', () => {
    expect(getChatBubbleMaxWidthClass(false)).toContain('42rem')
    expect(getChatBubbleWidthClass(false)).toContain('w-full')
  })

  it('uses wide max width when right pane is closed', () => {
    expect(getChatBubbleMaxWidthClass(true)).toContain('56rem')
  })
})
