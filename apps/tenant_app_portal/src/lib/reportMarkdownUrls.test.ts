import { describe, expect, it } from 'vitest'
import { normalizeMarkdownUrls } from './reportMarkdownUrls'

describe('normalizeMarkdownUrls', () => {
  const base = 'https://app.example.com'

  it('leaves absolute URLs unchanged', () => {
    const input = '[x](https://other.test/a) ![y](mailto:a@b.c)'
    expect(normalizeMarkdownUrls(input, base)).toBe(input)
  })

  it('resolves relative paths against base', () => {
    expect(normalizeMarkdownUrls('[doc](/reports/1/embed)', base)).toBe(
      '[doc](https://app.example.com/reports/1/embed)'
    )
  })
})
