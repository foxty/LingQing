import api from '@/lib/api'

export interface TenantEgressSettings {
  internal_connectors_enabled: boolean
  allowed_destination_domains: string[]
}

export interface UpdateTenantEgressSettingsRequest {
  internal_connectors_enabled?: boolean
  allowed_destination_domains?: string[]
}

export async function getTenantEgressSettings(): Promise<TenantEgressSettings> {
  const response = await api.get<TenantEgressSettings>('/tenants/egress-settings')
  return response.data
}

export async function updateTenantEgressSettings(
  payload: UpdateTenantEgressSettingsRequest
): Promise<TenantEgressSettings> {
  const response = await api.put<TenantEgressSettings>('/tenants/egress-settings', payload)
  return response.data
}
