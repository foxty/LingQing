import { describe, expect, it } from 'vitest'
import {
  appendIntegrationOAuthParamsToPath,
  isIntegrationOAuthDefaultLanding,
  resolveOAuthResourceFromLocation,
  shouldBounceIntegrationOAuthReturn,
} from '@/lib/integrationOAuthReturn'

describe('integrationOAuthReturn', () => {
  it('detects default OAuth landing paths', () => {
    expect(isIntegrationOAuthDefaultLanding('/api-connectors/12')).toBe(true)
    expect(isIntegrationOAuthDefaultLanding('/data-sources')).toBe(true)
    expect(isIntegrationOAuthDefaultLanding('/workbench')).toBe(false)
  })

  it('bounces when return path differs from landing pathname', () => {
    expect(shouldBounceIntegrationOAuthReturn('/workbench', '/api-connectors/5')).toBe(true)
    expect(shouldBounceIntegrationOAuthReturn('/api-connectors', '/api-connectors/5')).toBe(true)
    expect(shouldBounceIntegrationOAuthReturn('/api-connectors/5', '/api-connectors/5')).toBe(false)
  })

  it('appends oauth query params to a return path', () => {
    const params = new URLSearchParams('oauth=error&oauth_code=invalid_scope&oauth_detail=bad')
    const url = appendIntegrationOAuthParamsToPath('/workbench', params)
    expect(url).toContain('/workbench?')
    expect(url).toContain('oauth=error')
    expect(url).toContain('oauth_code=invalid_scope')
    expect(url).toContain('oauth_detail=bad')
    const merged = appendIntegrationOAuthParamsToPath('/workbench?tab=1', params)
    expect(merged).toContain('tab=1')
    expect(merged).toContain('oauth=error')
  })

  it('resolves resource from callback URL', () => {
    const connector = resolveOAuthResourceFromLocation('/api-connectors/9', new URLSearchParams())
    expect(connector).toEqual({ resourceKind: 'api_connector', resourceId: 9 })
    const ds = resolveOAuthResourceFromLocation(
      '/data-sources',
      new URLSearchParams('ds=3&oauth=error'),
    )
    expect(ds).toEqual({ resourceKind: 'data_source', resourceId: 3 })
  })
})
