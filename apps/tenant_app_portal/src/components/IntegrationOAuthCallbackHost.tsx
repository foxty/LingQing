import { useEffect, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import IntegrationOAuthResultDialog, {
  type IntegrationOAuthDialogState,
} from '@/components/IntegrationOAuthResultDialog'
import {
  consumeIntegrationOAuthResultOnce,
  stripIntegrationOAuthCallbackParams,
} from '@/lib/integrationOAuth'
import { dispatchIntegrationOAuthComplete } from '@/lib/integrationOAuthEvents'
import {
  appendIntegrationOAuthParamsToPath,
  isIntegrationOAuthDefaultLanding,
  peekIntegrationOAuthReturn,
  resolveOAuthResourceFromLocation,
  shouldBounceIntegrationOAuthReturn,
  takeIntegrationOAuthReturn,
} from '@/lib/integrationOAuthReturn'

export default function IntegrationOAuthCallbackHost() {
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [dialogState, setDialogState] = useState<IntegrationOAuthDialogState | null>(null)

  useEffect(() => {
    const oauth = searchParams.get('oauth')?.trim()
    if (!oauth || (oauth !== 'connected' && oauth !== 'error')) {
      return
    }

    const returnContext = peekIntegrationOAuthReturn()
    if (
      returnContext &&
      isIntegrationOAuthDefaultLanding(location.pathname) &&
      shouldBounceIntegrationOAuthReturn(returnContext.path, location.pathname)
    ) {
      navigate(appendIntegrationOAuthParamsToPath(returnContext.path, searchParams), { replace: true })
      return
    }

    if (!consumeIntegrationOAuthResultOnce(searchParams)) {
      setSearchParams(stripIntegrationOAuthCallbackParams(searchParams), { replace: true })
      return
    }

    const context = takeIntegrationOAuthReturn()
    const fromUrl = resolveOAuthResourceFromLocation(location.pathname, searchParams)
    const resourceKind = context?.resourceKind ?? fromUrl?.resourceKind
    const resourceId = context?.resourceId ?? fromUrl?.resourceId

    if (oauth === 'connected') {
      setDialogState({ status: 'connected' })
    } else {
      setDialogState({
        status: 'error',
        oauthCode: searchParams.get('oauth_code'),
        oauthDetail: searchParams.get('oauth_detail'),
        oauthReason: searchParams.get('oauth_reason'),
      })
    }

    setSearchParams(stripIntegrationOAuthCallbackParams(searchParams), { replace: true })

    if (resourceKind && resourceId != null) {
      void queryClient.invalidateQueries({
        queryKey: ['integration-connection', resourceKind, resourceId],
      })
    }
    void queryClient.invalidateQueries({ queryKey: ['integration-connection'] })
    void queryClient.invalidateQueries({ queryKey: ['data-sources'] })

    dispatchIntegrationOAuthComplete({
      status: oauth,
      resourceKind,
      resourceId,
    })
  }, [location.pathname, navigate, queryClient, searchParams, setSearchParams])

  return (
    <IntegrationOAuthResultDialog state={dialogState} onClose={() => setDialogState(null)} />
  )
}