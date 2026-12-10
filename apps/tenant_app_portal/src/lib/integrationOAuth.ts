import config from '@/lib/config'

/** Shared backend OAuth callback route for user-scoped integrations (connectors, data sources). */
export const INTEGRATION_OAUTH_CALLBACK_PATH = '/integrations/oauth/callback'

/**
 * Absolute callback URL for OAuth app registration.
 * Uses VITE_BACKEND_URL when absolute; otherwise current origin + relative API prefix.
 */
export function getIntegrationOAuthRedirectUri(path: string): string {
  const base = config.backendUrl.replace(/\/$/, '')
  if (/^https?:\/\//i.test(base)) {
    return `${base}${path}`
  }
  const prefix = base.startsWith('/') ? base : `/${base}`
  const origin = typeof window !== 'undefined' ? window.location.origin : ''
  return `${origin}${prefix}${path}`
}

export function getDefaultIntegrationOAuthRedirectUri(): string {
  return getIntegrationOAuthRedirectUri(INTEGRATION_OAUTH_CALLBACK_PATH)
}

export const INTEGRATION_OAUTH_AUTO_START_QUERY = 'connectOAuth'
export const INTEGRATION_OAUTH_AUTO_START_VALUE = '1'

export const OAUTH_HINT_PARAM_KEYS = ['oauth_detail', 'oauth_code', 'oauth_reason'] as const

export type IntegrationOAuthCallbackOutcome = 'connected' | 'error'

export type IntegrationOAuthDialogState =
  | { status: 'connected' }
  | {
      status: 'error'
      oauthCode: string | null
      oauthDetail: string | null
      oauthReason: string | null
    }

export function parseIntegrationOAuthCallbackOutcome(
  searchParams: URLSearchParams
): IntegrationOAuthCallbackOutcome | null {
  const oauth = searchParams.get('oauth')?.trim()
  if (oauth === 'connected' || oauth === 'error') {
    return oauth
  }
  return null
}

export function buildIntegrationOAuthDialogState(
  oauth: IntegrationOAuthCallbackOutcome,
  searchParams: URLSearchParams
): IntegrationOAuthDialogState {
  if (oauth === 'connected') {
    return { status: 'connected' }
  }
  return {
    status: 'error',
    oauthCode: searchParams.get('oauth_code'),
    oauthDetail: searchParams.get('oauth_detail'),
    oauthReason: searchParams.get('oauth_reason'),
  }
}

/** Prefer IdP description, then error code, then server reason (callback redirect query). */
export function readOAuthCallbackHint(searchParams: URLSearchParams): string | null {
  for (const key of OAUTH_HINT_PARAM_KEYS) {
    const value = searchParams.get(key)?.trim()
    if (value) {
      return value
    }
  }
  return null
}

/**
 * Dedupe one-shot side effects (query invalidation, completion event) across Strict Mode
 * double effects and remounts. UI reads ``oauth`` from the URL until the user dismisses the dialog.
 */
export function consumeIntegrationOAuthResultOnce(searchParams: URLSearchParams): boolean {
  const oauth = searchParams.get('oauth')
  if (!oauth || typeof sessionStorage === 'undefined') {
    return true
  }
  const key = `integration-oauth-result:${oauth}:${OAUTH_HINT_PARAM_KEYS.map((k) => searchParams.get(k) ?? '').join('|')}`
  if (sessionStorage.getItem(key)) {
    return false
  }
  sessionStorage.setItem(key, '1')
  return true
}

export function stripIntegrationOAuthCallbackParams(
  searchParams: URLSearchParams
): URLSearchParams {
  const next = new URLSearchParams(searchParams)
  next.delete('oauth')
  next.delete('ds')
  for (const key of OAUTH_HINT_PARAM_KEYS) {
    next.delete(key)
  }
  return next
}
