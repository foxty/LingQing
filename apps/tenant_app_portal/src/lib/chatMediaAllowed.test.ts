import { describe, expect, it } from 'vitest'
import { chatMediaAcceptExtensionsLabel, fileMatchesChatMediaAccept } from '@/lib/chatMediaAllowed'

describe('chatMediaAllowed', () => {
  it('matches extensions and mime tokens from accept', () => {
    const accept = '.pdf,image/png,application/pdf'
    expect(fileMatchesChatMediaAccept(new File(['x'], 'doc.pdf'), accept)).toBe(true)
    expect(
      fileMatchesChatMediaAccept(new File(['x'], 'pic.png', { type: 'image/png' }), accept)
    ).toBe(true)
    expect(fileMatchesChatMediaAccept(new File(['x'], 'pic.heic'), accept)).toBe(false)
  })

  it('formats extension labels for errors', () => {
    expect(chatMediaAcceptExtensionsLabel('.pdf,.png,image/jpeg')).toBe('.pdf, .png')
  })
})
