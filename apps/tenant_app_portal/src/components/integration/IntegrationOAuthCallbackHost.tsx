import { useEffect, useMemo } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import IntegrationOAuthResultDialog from '@/components/integration/IntegrationOAuthResultDialog'
import {
  buildIntegrationOAuthDialogState,
  consumeIntegrationOAuthResultOnce,
  parseIntegrationOAuthCallbackOutcome,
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

  const oauthOutcome = parseIntegrationOAuthCallbackOutcome(searchParams)
  const dialogState = useMemo(
    () => (oauthOutcome ? buildIntegrationOAuthDialogState(oauthOutcome, searchParams) : null),
    [oauthOutcome, searchParams]
  )

  useEffect(() => {
    if (!oauthOutcome) {
      return
    }

    const returnContext = peekIntegrationOAuthReturn()
    if (
      returnContext &&
      isIntegrationOAuthDefaultLanding(location.pathname) &&
      shouldBounceIntegrationOAuthReturn(returnContext.path, location.pathname)
    ) {
      navigate(appendIntegrationOAuthParamsToPath(returnContext.path, searchParams), {
        replace: true,
      })
      return
    }

    if (!consumeIntegrationOAuthResultOnce(searchParams)) {
      return
    }

    const context = takeIntegrationOAuthReturn()
    const fromUrl = resolveOAuthResourceFromLocation(location.pathname, searchParams)
    const resourceKind = context?.resourceKind ?? fromUrl?.resourceKind
    const resourceId = context?.resourceId ?? fromUrl?.resourceId

    if (resourceKind && resourceId != null) {
      void queryClient.invalidateQueries({
        queryKey: ['integration-connection', resourceKind, resourceId],
      })
    }
    void queryClient.invalidateQueries({ queryKey: ['integration-connection'] })
    void queryClient.invalidateQueries({ queryKey: ['data-sources'] })

    dispatchIntegrationOAuthComplete({
      status: oauthOutcome,
      resourceKind,
      resourceId,
    })
  }, [location.pathname, navigate, oauthOutcome, queryClient, searchParams])

  const dismissDialog = () => {
    setSearchParams(stripIntegrationOAuthCallbackParams(searchParams), { replace: true })
  }

  return <IntegrationOAuthResultDialog state={dialogState} onClose={dismissDialog} />
}
