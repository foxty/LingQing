import { useEffect } from 'react'
import {
  INTEGRATION_OAUTH_COMPLETE_EVENT,
  type IntegrationOAuthCompleteDetail,
} from '@/lib/integrationOAuthEvents'

export function useIntegrationOAuthCompleteListener(
  onComplete: (detail: IntegrationOAuthCompleteDetail) => void,
): void {
  useEffect(() => {
    const handler = (event: Event) => {
      const detail = (event as CustomEvent<IntegrationOAuthCompleteDetail>).detail
      if (!detail?.status) {
        return
      }
      onComplete(detail)
    }
    window.addEventListener(INTEGRATION_OAUTH_COMPLETE_EVENT, handler)
    return () => window.removeEventListener(INTEGRATION_OAUTH_COMPLETE_EVENT, handler)
  }, [onComplete])
}