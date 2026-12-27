import api from './api'

export const MODEL_CATEGORIES = ['llm', 'embedding', 'stt', 'vision'] as const
export type ModelProfileCategory = (typeof MODEL_CATEGORIES)[number]

export type InputModality = 'text' | 'image'

export const TEXT_INPUT_MODALITIES: InputModality[] = ['text']
export const TEXT_AND_IMAGE_INPUT_MODALITIES: InputModality[] = ['text', 'image']

export interface CatalogModel {
  key: string
  name: string
  model_id: string
  default_params?: Record<string, unknown> | null
  metadata?: Record<string, unknown> | null
  category?: ModelProfileCategory | null
}

export interface CatalogProvider {
  key?: string | null
  provider: string
  name: string
  type: string
  api_base?: string | null
  api_base_env?: string | null
  metadata?: Record<string, unknown> | null
  models: CatalogModel[]
}

export interface LLMProvider {
  id: number
  display_name: string
  preset_key: string | null
  type: string
  api_base: string
  embedding_api_base: string | null
  api_key_masked: string
  status: string
}

export interface ModelReasoningOption {
  name: string
  value: string
}

export interface ModelReasoningConfig {
  supports_thinking?: boolean
  thinking_effort_options?: ModelReasoningOption[]
  /** Used when the client omits per-turn thinking_effort (Slack, scheduler). */
  default_thinking_effort?: string
  exposes_thinking_content?: boolean
}

export interface LLMModelProfile {
  id: number
  provider_id: number
  name: string
  category: ModelProfileCategory
  model_id: string
  params: Record<string, unknown> | null
  reasoning_config: ModelReasoningConfig | null
  catalog_model_key: string | null
  source: string
}

export interface LLMDefaults {
  agent_profile_id: number | null
  mini_agent_profile_id: number | null
  embedding_profile_id: number | null
  stt_profile_id: number | null
  vision_profile_id: number | null
}

export const EMPTY_DEFAULTS: LLMDefaults = {
  agent_profile_id: null,
  mini_agent_profile_id: null,
  embedding_profile_id: null,
  stt_profile_id: null,
  vision_profile_id: null,
}

export interface CreateLLMProviderRequest {
  display_name: string
  preset_key?: string | null
  type?: string
  api_base: string
  embedding_api_base?: string | null
  api_key?: string
}

export interface UpdateLLMProviderRequest {
  display_name?: string
  preset_key?: string | null
  type?: string
  api_base?: string
  embedding_api_base?: string | null
  api_key?: string
  status?: string
}

export interface CreateLLMModelProfileRequest {
  provider_id: number
  name: string
  category: ModelProfileCategory
  model_id: string
  params?: Record<string, unknown> | null
  catalog_model_key?: string | null
  source?: string
}

export interface UpdateLLMModelProfileRequest {
  name?: string
  model_id?: string
  params?: Record<string, unknown> | null
  reasoning_config?: ModelReasoningConfig | null
  catalog_model_key?: string | null
  source?: string
  reset_runtime_from_catalog?: boolean
}

export type UpdateLLMDefaultsRequest = Partial<LLMDefaults>

export const CUSTOM_CATALOG_MODEL_KEY = '__custom__'

/** Resolve catalog preset key from tenant provider (stored preset_key or exact api_base match). */
export function inferCatalogPresetKey(
  provider: Pick<LLMProvider, 'preset_key' | 'api_base'>,
  catalog: CatalogProvider[]
): string | null {
  const stored = provider.preset_key?.trim()
  if (stored) {
    return stored
  }
  const exact = catalog.find((item) => item.api_base && item.api_base === provider.api_base)
  return exact?.key ?? exact?.provider ?? null
}

export function catalogModelsForProvider(
  provider: LLMProvider,
  catalog: CatalogProvider[],
  category: ModelProfileCategory
): CatalogModel[] {
  const presetKey = inferCatalogPresetKey(provider, catalog)
  if (!presetKey) {
    return []
  }
  const preset = catalog.find((item) => item.key === presetKey || item.provider === presetKey)
  if (!preset) {
    return []
  }
  return preset.models.filter((model) => (model.category ?? 'llm') === category)
}

export async function listCatalogProviders(): Promise<CatalogProvider[]> {
  // The unfiltered endpoint includes every provider, but only its chat models.
  const [base, ...categories] = await Promise.all([
    api.get<CatalogProvider[]>('/llm-config/providers'),
    ...MODEL_CATEGORIES.filter((category) => category !== 'llm').map((category) =>
      api.get<CatalogProvider[]>(`/llm-config/providers/by-category?category=${category}`)
    ),
  ])
  const additional = categories.flatMap(({ data }) => data)
  return base.data.map((preset) => ({
    ...preset,
    models: [
      ...preset.models,
      ...additional
        .filter((item) => item.provider === preset.provider)
        .flatMap((item) => item.models),
    ],
  }))
}

export async function listCatalogModels(
  category: ModelProfileCategory,
  providerKey?: string | null
): Promise<CatalogModel[]> {
  const params = new URLSearchParams({ category })
  if (providerKey) {
    params.set('provider', providerKey)
  }
  const response = await api.get<CatalogModel[]>(`/llm-config/models?${params.toString()}`)
  return response.data
}

export async function listRegistryProviders(): Promise<LLMProvider[]> {
  const response = await api.get<LLMProvider[]>('/llm-config/registry/providers')
  return response.data
}

export async function createRegistryProvider(
  payload: CreateLLMProviderRequest
): Promise<LLMProvider> {
  const response = await api.post<LLMProvider>('/llm-config/registry/providers', payload)
  return response.data
}

export async function updateRegistryProvider(
  providerId: number,
  payload: UpdateLLMProviderRequest
): Promise<LLMProvider> {
  const response = await api.put<LLMProvider>(
    `/llm-config/registry/providers/${providerId}`,
    payload
  )
  return response.data
}

export async function deleteRegistryProvider(providerId: number): Promise<void> {
  await api.delete(`/llm-config/registry/providers/${providerId}`)
}

export async function testRegistryProviderConnection(
  providerId: number,
  payload: {
    api_base?: string
    model_id?: string
    api_key?: string
    category?: ModelProfileCategory
  } = {}
): Promise<{ status: string; message: string }> {
  const response = await api.post<{ status: string; message: string }>(
    `/llm-config/registry/providers/${providerId}/test`,
    payload
  )
  return response.data
}

export async function listRegistryProfiles(
  category?: ModelProfileCategory
): Promise<LLMModelProfile[]> {
  const query = category ? `?category=${category}` : ''
  const response = await api.get<LLMModelProfile[]>(`/llm-config/registry/profiles${query}`)
  return response.data
}

export async function createRegistryProfile(
  payload: CreateLLMModelProfileRequest
): Promise<LLMModelProfile> {
  const response = await api.post<LLMModelProfile>('/llm-config/registry/profiles', payload)
  return response.data
}

export async function updateRegistryProfile(
  profileId: number,
  payload: UpdateLLMModelProfileRequest
): Promise<LLMModelProfile> {
  const response = await api.put<LLMModelProfile>(
    `/llm-config/registry/profiles/${profileId}`,
    payload
  )
  return response.data
}

export async function deleteRegistryProfile(profileId: number): Promise<void> {
  await api.delete(`/llm-config/registry/profiles/${profileId}`)
}

export async function testRegistryProfileConnection(
  profileId: number,
  apiKey = ''
): Promise<{ status: string; message: string }> {
  const response = await api.post<{ status: string; message: string }>(
    `/llm-config/registry/profiles/${profileId}/test`,
    { api_key: apiKey }
  )
  return response.data
}

export async function getRegistryDefaults(): Promise<LLMDefaults> {
  const response = await api.get<LLMDefaults>('/llm-config/registry/defaults')
  return response.data
}

export async function updateRegistryDefaults(
  payload: UpdateLLMDefaultsRequest
): Promise<LLMDefaults> {
  const response = await api.put<LLMDefaults>('/llm-config/registry/defaults', payload)
  return response.data
}
