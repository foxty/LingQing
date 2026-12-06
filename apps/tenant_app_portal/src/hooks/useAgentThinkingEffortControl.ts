import { fetchThinkingEffortControl, type ThinkingEffortOption } from '@/lib/chatApi'
import { useQuery } from '@tanstack/react-query'

export function useAgentThinkingEffortControl(agentId: number, modelProfileOverride?: number) {
  const query = useQuery({
    queryKey: ['thinking-effort-control', agentId, modelProfileOverride ?? null],
    queryFn: () => fetchThinkingEffortControl(agentId, modelProfileOverride),
    enabled: Number.isFinite(agentId) && agentId !== 0,
    staleTime: 60_000,
  })

  const options: ThinkingEffortOption[] = query.data?.options ?? []
  const defaultValue = query.data?.default_value ?? ''

  return {
    thinkingEffortControlEnabled: query.data?.enabled ?? false,
    thinkingEffortOptions: options,
    defaultThinkingEffortValue: defaultValue,
    agentModelId: query.data?.model_id ?? '',
    agentProfileName: query.data?.profile_name ?? '',
    agentModelProfileId: query.data?.agent_model_profile_id ?? null,
    effectiveModelProfileId: query.data?.effective_model_profile_id ?? null,
    modelOptions: query.data?.model_options ?? [],
    loading: query.isLoading,
  }
}
