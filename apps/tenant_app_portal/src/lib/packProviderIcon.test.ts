import { describe, expect, it } from 'vitest'

import { DEFAULT_PACK_ICON, packIconForKey } from '@/lib/packProviderIcon'

describe('packIconForKey', () => {
  it('returns a dedicated icon for known pack keys', () => {
    expect(packIconForKey('slack')).not.toBe(DEFAULT_PACK_ICON)
    expect(packIconForKey('grafana')).not.toBe(DEFAULT_PACK_ICON)
  })

  it('uses default for unknown, empty, or missing keys', () => {
    expect(packIconForKey('some-future-pack')).toBe(DEFAULT_PACK_ICON)
    expect(packIconForKey('')).toBe(DEFAULT_PACK_ICON)
    expect(packIconForKey(null)).toBe(DEFAULT_PACK_ICON)
    expect(packIconForKey(undefined)).toBe(DEFAULT_PACK_ICON)
  })
})
