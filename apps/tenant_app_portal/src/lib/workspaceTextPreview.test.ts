import { describe, expect, it } from 'vitest'

import { decodeUtf8StreamUpToLimit, formatWorkspacePreviewBytes } from '@/lib/workspaceTextPreview'

describe('decodeUtf8StreamUpToLimit', () => {
  it('decodes full content when under limit', () => {
    const data = new TextEncoder().encode('hello world')
    const result = decodeUtf8StreamUpToLimit([data], 1024)
    expect(result.text).toBe('hello world')
    expect(result.truncated).toBe(false)
  })

  it('truncates when over limit', () => {
    const data = new TextEncoder().encode('abcdefgh')
    const result = decodeUtf8StreamUpToLimit([data], 4)
    expect(result.text).toBe('abcd')
    expect(result.truncated).toBe(true)
  })
})

describe('formatWorkspacePreviewBytes', () => {
  it('formats common caps', () => {
    expect(formatWorkspacePreviewBytes(1_048_576)).toBe('1 MB')
    expect(formatWorkspacePreviewBytes(5_242_880)).toContain('MB')
  })
})
