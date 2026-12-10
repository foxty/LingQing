import { useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useIntegrationOAuth } from '@/hooks/useIntegrationOAuth'
import { useNotification } from '@/hooks/useNotification'
import { getApiErrorMessage } from '@/lib/api'
import {
  INTEGRATION_OAUTH_AUTO_START_QUERY,
  INTEGRATION_OAUTH_AUTO_START_VALUE,
} from '@/lib/integrationOAuth'
import type { IntegrationOAuthResourceKind } from '@/lib/integrationOAuthReturn'
import { stashIntegrationOAuthReturn } from '@/lib/integrationOAuthReturn'

type Options = {
  resourceKind: IntegrationOAuthResourceKind
  resourceId: number | undefined
  enabled: boolean
  authTypeHint?: string | null
}

/** When ``?connectOAuth=1``, start OAuth once (deep links from agent/Slack). */
export function useIntegrationOAuthAutoStart({
  resourceKind,
  resourceId,
  enabled,
  authTypeHint,
}: Options) {
  const [searchParams, setSearchParams] = useSearchParams()
  const { showError } = useNotification()
  const { startOAuth, starting } = useIntegrationOAuth(resourceKind)
  const startedRef = useRef(false)

  useEffect(() => {
    if (!enabled || !resourceId || authTypeHint !== 'oauth2') {
      return
    }
    const flag = searchParams.get(INTEGRATION_OAUTH_AUTO_START_QUERY)
    if (flag !== INTEGRATION_OAUTH_AUTO_START_VALUE || startedRef.current || starting) {
      return
    }
    startedRef.current = true
    const next = new URLSearchParams(searchParams)
    next.delete(INTEGRATION_OAUTH_AUTO_START_QUERY)
    setSearchParams(next, { replace: true })

    const path = `${window.location.pathname}${next.toString() ? `?${next}` : ''}`
    stashIntegrationOAuthReturn({ path, resourceKind, resourceId })

    void (async () => {
      try {
        const result = await startOAuth(resourceId)
        window.location.assign(result.authorization_url)
      } catch (err: unknown) {
        startedRef.current = false
        showError(getApiErrorMessage(err, 'OAuth failed'))
      }
    })()
  }, [
    authTypeHint,
    enabled,
    resourceId,
    resourceKind,
    searchParams,
    setSearchParams,
    showError,
    startOAuth,
    starting,
  ])
}
