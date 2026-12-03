import { afterEach, describe, expect, it } from 'vitest'

import {
  buildIntegrationOAuthDialogState,
  consumeIntegrationOAuthResultOnce,
  parseIntegrationOAuthCallbackOutcome,
} from '@/lib/integrationOAuth'

afterEach(() => {
  sessionStorage.clear()
})

describe('parseIntegrationOAuthCallbackOutcome', () => {
  it('accepts connected and error', () => {
    expect(parseIntegrationOAuthCallbackOutcome(new URLSearchParams('oauth=connected'))).toBe(
      'connected',
    )
    expect(parseIntegrationOAuthCallbackOutcome(new URLSearchParams('oauth=error'))).toBe('error')
    expect(parseIntegrationOAuthCallbackOutcome(new URLSearchParams('oauth=weird'))).toBeNull()
  })
})

describe('buildIntegrationOAuthDialogState', () => {
  it('builds error dialog state from callback query params', () => {
    const params = new URLSearchParams({
      oauth: 'error',
      oauth_code: 'invalid_scope',
      oauth_detail: 'missing scopes',
    })
    expect(buildIntegrationOAuthDialogState('error', params)).toEqual({
      status: 'error',
      oauthCode: 'invalid_scope',
      oauthDetail: 'missing scopes',
      oauthReason: null,
    })
  })
})

describe('consumeIntegrationOAuthResultOnce', () => {
  it('returns false on duplicate handling for the same result', () => {
    const params = new URLSearchParams({
      oauth: 'error',
      oauth_code: 'invalid_scope',
      oauth_detail: 'detail',
    })
    expect(consumeIntegrationOAuthResultOnce(params)).toBe(true)
    expect(consumeIntegrationOAuthResultOnce(params)).toBe(false)
  })
})
