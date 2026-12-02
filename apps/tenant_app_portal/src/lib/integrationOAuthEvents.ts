import type { IntegrationOAuthResourceKind } from '@/lib/integrationOAuthReturn'

export const INTEGRATION_OAUTH_COMPLETE_EVENT = 'lingqing:integration-oauth-complete'

export type IntegrationOAuthCompleteDetail = {
  status: 'connected' | 'error'
  resourceKind?: IntegrationOAuthResourceKind
  resourceId?: number
}

export function dispatchIntegrationOAuthComplete(detail: IntegrationOAuthCompleteDetail): void {
  if (typeof window === 'undefined') {
    return
  }
  window.dispatchEvent(
    new CustomEvent<IntegrationOAuthCompleteDetail>(INTEGRATION_OAUTH_COMPLETE_EVENT, { detail }),
  )
}