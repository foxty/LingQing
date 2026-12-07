import type { TFunction } from 'i18next'

export type IntegrationOAuthErrorCopy = {
  title: string
  description: string
  detailLine?: string
}

function normalizedCode(code: string | null | undefined): string {
  return (code ?? '').trim().toLowerCase()
}

function normalizedDetail(detail: string | null | undefined): string {
  return (detail ?? '').trim()
}

/** User-facing copy for OAuth callback errors (`oauth_code` / `oauth_detail` from the API redirect). */
export function describeIntegrationOAuthError(
  t: TFunction,
  code: string | null,
  detail: string | null,
  reason: string | null
): IntegrationOAuthErrorCopy {
  const c = normalizedCode(code)
  const d = normalizedDetail(detail)
  const r = normalizedDetail(reason)

  if (c === 'invalid_scope' || d.toLowerCase().includes('authorized scopes')) {
    return {
      title: t('integrationOAuth.error.title', 'Could not connect'),
      description: t(
        'integrationOAuth.error.invalidScope',
        'The OAuth app is missing permission scopes. In the provider’s developer console, enable the scopes this connector requests, publish the app version, then try Connect again.'
      ),
      detailLine: d || c || undefined,
    }
  }

  if (c === 'access_denied') {
    return {
      title: t('integrationOAuth.error.title', 'Could not connect'),
      description: t(
        'integrationOAuth.error.accessDenied',
        'Authorization was cancelled or denied. Try Connect again when you are ready.'
      ),
      detailLine: d || undefined,
    }
  }

  if (
    r === 'missing_callback_params' ||
    r === 'token_exchange_failed' ||
    r === 'authentication_failed'
  ) {
    const reasonKey = `integrationOAuth.error.reasons.${r}`
    const fromReason = t(reasonKey, { defaultValue: '' })
    if (fromReason) {
      return {
        title: t('integrationOAuth.error.title', 'Could not connect'),
        description: fromReason,
        detailLine: d || c || undefined,
      }
    }
  }

  const fallbackDetail = d || c || r
  if (fallbackDetail) {
    return {
      title: t('integrationOAuth.error.title', 'Could not connect'),
      description: t(
        'integrationOAuth.error.genericWithHint',
        '{{hint}}. Try Connect again or ask an admin to check the OAuth app settings.',
        { hint: fallbackDetail }
      ),
    }
  }

  return {
    title: t('integrationOAuth.error.title', 'Could not connect'),
    description: t(
      'integrationOAuth.error.generic',
      'OAuth connection failed. Try Connect again or ask an admin to check the OAuth app settings.'
    ),
  }
}
