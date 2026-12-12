import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getTenantEgressSettings,
  updateTenantEgressSettings,
  type UpdateTenantEgressSettingsRequest,
} from '@/lib/tenantEgressApi'

const QUERY_KEY = ['tenant', 'egress-settings'] as const

export function useTenantEgressSettings() {
  return useQuery({
    queryKey: QUERY_KEY,
    queryFn: getTenantEgressSettings,
  })
}

export function useUpdateTenantEgressSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: UpdateTenantEgressSettingsRequest) => updateTenantEgressSettings(payload),
    onSuccess: (data) => {
      queryClient.setQueryData(QUERY_KEY, data)
    },
  })
}
