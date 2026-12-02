import { describe, expect, it } from 'vitest'
import { describeIntegrationOAuthError } from '@/lib/integrationOAuthMessages'

const t = ((
  key: string,
  defaultValue?: string,
  options?: { hint?: string; defaultValue?: string },
) => {
  const base = defaultValue ?? options?.defaultValue ?? key
  if (options?.hint) {
    return base.replace('{{hint}}', options.hint)
  }
  return base
}) as never

describe('describeIntegrationOAuthError', () => {
  it('maps invalid_scope to scope guidance', () => {
    const copy = describeIntegrationOAuthError(
      t,
      'invalid_scope',
      'App has no authorized scopes configured.',
      null,
    )
    expect(copy.description).toContain('permission scopes')
    expect(copy.detailLine).toContain('authorized scopes')
  })

  it('falls back to provider detail', () => {
    const copy = describeIntegrationOAuthError(t, 'server_error', 'Upstream unavailable', null)
    expect(copy.description).toContain('Upstream unavailable')
  })
})
