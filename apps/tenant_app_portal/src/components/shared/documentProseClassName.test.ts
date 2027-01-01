import { describe, expect, it } from 'vitest'

import { buildDocumentProseClassName } from '@/components/knowledge-base/documentProseClassName'

describe('buildDocumentProseClassName', () => {
  it('includes document prose tokens by default', () => {
    const classes = buildDocumentProseClassName()
    expect(classes).toContain('document-prose')
    expect(classes).toContain('prose')
    expect(classes).not.toContain('chat-prose')
  })

  it('adds chat-prose for workbench assistant answers', () => {
    const classes = buildDocumentProseClassName('chat')
    expect(classes).toContain('chat-prose')
  })

  it('merges optional className', () => {
    const classes = buildDocumentProseClassName('document', 'prose-sm')
    expect(classes).toContain('prose-sm')
  })
})
