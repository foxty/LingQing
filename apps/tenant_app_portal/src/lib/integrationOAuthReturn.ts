import { OAUTH_HINT_PARAM_KEYS } from '@/lib/integrationOAuth'

export type IntegrationOAuthResourceKind = 'api_connector' | 'data_source'

export type IntegrationOAuthReturnContext = {
  path: string
  resourceKind: IntegrationOAuthResourceKind
  resourceId: number
}

const RETURN_CONTEXT_KEY = 'integration-oauth-return-context'

export function stashIntegrationOAuthReturn(context: IntegrationOAuthReturnContext): void {
  if (typeof sessionStorage === 'undefined') {
    return
  }
  sessionStorage.setItem(RETURN_CONTEXT_KEY, JSON.stringify(context))
}

export function peekIntegrationOAuthReturn(): IntegrationOAuthReturnContext | null {
  if (typeof sessionStorage === 'undefined') {
    return null
  }
  const raw = sessionStorage.getItem(RETURN_CONTEXT_KEY)
  if (!raw) {
    return null
  }
  try {
    const parsed = JSON.parse(raw) as IntegrationOAuthReturnContext
    if (!parsed?.path || !parsed.resourceKind || !Number.isFinite(parsed.resourceId)) {
      return null
    }
    return parsed
  } catch {
    return null
  }
}

export function takeIntegrationOAuthReturn(): IntegrationOAuthReturnContext | null {
  const ctx = peekIntegrationOAuthReturn()
  if (ctx && typeof sessionStorage !== 'undefined') {
    sessionStorage.removeItem(RETURN_CONTEXT_KEY)
  }
  return ctx
}

/** Backend success/error URLs for integration OAuth (not the user’s starting page). */
export function isIntegrationOAuthDefaultLanding(pathname: string): boolean {
  if (/^\/api-connectors\/\d+$/.test(pathname)) {
    return true
  }
  return pathname === '/data-sources'
}

export function shouldBounceIntegrationOAuthReturn(returnPath: string, pathname: string): boolean {
  const returnPathname = returnPath.split('?')[0]
  return returnPathname !== pathname
}

export function appendIntegrationOAuthParamsToPath(
  path: string,
  searchParams: URLSearchParams,
): string {
  const oauth = searchParams.get('oauth')?.trim()
  if (!oauth) {
    return path
  }
  const next = new URLSearchParams()
  next.set('oauth', oauth)
  for (const key of OAUTH_HINT_PARAM_KEYS) {
    const value = searchParams.get(key)?.trim()
    if (value) {
      next.set(key, value)
    }
  }
  const ds = searchParams.get('ds')?.trim()
  if (ds) {
    next.set('ds', ds)
  }
  const [base, existingQuery = ''] = path.split('?')
  const merged = new URLSearchParams(existingQuery)
  for (const [key, value] of next.entries()) {
    merged.set(key, value)
  }
  const query = merged.toString()
  return query ? `${base}?${query}` : base
}

export function resolveOAuthResourceFromLocation(
  pathname: string,
  searchParams: URLSearchParams,
): { resourceKind: IntegrationOAuthResourceKind; resourceId: number } | null {
  const connectorMatch = pathname.match(/^\/api-connectors\/(\d+)/)
  if (connectorMatch) {
    return { resourceKind: 'api_connector', resourceId: Number(connectorMatch[1]) }
  }
  const ds = searchParams.get('ds')?.trim()
  if (pathname === '/data-sources' && ds && Number.isFinite(Number(ds))) {
    return { resourceKind: 'data_source', resourceId: Number(ds) }
  }
  return null
}