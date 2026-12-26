import {
  catalogModelsForProvider,
  inferCatalogPresetKey,
  type CatalogModel,
  type CatalogProvider,
  type LLMModelProfile,
  type LLMProvider,
  type ModelProfileCategory,
} from '@/lib/llmConfigApi'

export type ReasoningOptionDraft = {
  value: string
  name: string
}

export function parseOptionalFloat(value: string): number | undefined {
  const trimmed = value.trim()
  if (!trimmed) {
    return undefined
  }
  const parsed = Number(trimmed)
  return Number.isFinite(parsed) ? parsed : undefined
}

export function profileContextWindowTokens(profile: LLMModelProfile): number | null {
  const raw = profile.params?.context_window
  if (typeof raw === 'number' && Number.isFinite(raw) && raw > 0) {
    return Math.trunc(raw)
  }
  if (typeof raw === 'string' && raw.trim()) {
    const parsed = Number.parseInt(raw.replace(/[,_]/g, ''), 10)
    if (Number.isFinite(parsed) && parsed > 0) {
      return parsed
    }
  }
  return null
}

export function formatContextWindowTokens(tokens: number): string {
  if (tokens >= 1_000_000) {
    const millions = tokens / 1_000_000
    return millions % 1 === 0 ? `${millions}M` : `${millions.toFixed(1)}M`
  }
  if (tokens >= 1000) {
    const thousands = tokens / 1000
    return thousands % 1 === 0 ? `${thousands}k` : `${thousands.toFixed(1)}k`
  }
  return String(tokens)
}

export function parseOptionalInt(value: string): number | undefined {
  const trimmed = value.trim()
  if (!trimmed) {
    return undefined
  }
  const parsed = Number.parseInt(trimmed, 10)
  return Number.isFinite(parsed) ? parsed : undefined
}

export function profileDefaultThinkingEffort(profile: LLMModelProfile): string {
  const options = profile.reasoning_config?.thinking_effort_options ?? []
  const values = options.map((option) => option.value)
  const explicit = profile.reasoning_config?.default_thinking_effort?.trim()
  if (explicit && values.includes(explicit)) {
    return explicit
  }
  return values[0] ?? ''
}

export function profileReasoningOptionDrafts(profile: LLMModelProfile): ReasoningOptionDraft[] {
  const options = profile.reasoning_config?.thinking_effort_options ?? []
  if (!options.length) {
    return [{ value: '', name: '' }]
  }
  return options.map((option) => ({
    value: option.value,
    name: option.name === option.value ? '' : option.name,
  }))
}

/** Short operator-facing text from provider connection-test failures. */
export function summarizeConnectionTestMessage(raw: string): string {
  const trimmed = raw.trim()
  if (!trimmed) {
    return trimmed
  }

  const withoutPrefix = trimmed.replace(/^Connection test failed:\s*/i, '')

  const jsonStart = withoutPrefix.indexOf('{')
  if (jsonStart >= 0) {
    try {
      const parsed = JSON.parse(withoutPrefix.slice(jsonStart)) as {
        error?: { message?: string }
        message?: string
      }
      const nested = parsed.error?.message ?? parsed.message
      if (typeof nested === 'string' && nested.trim()) {
        return nested.trim()
      }
    } catch {
      // fall through
    }
  }

  const codeMatch = withoutPrefix.match(/Error code:\s*\d+\s*-\s*(.+)/i)
  if (codeMatch?.[1]) {
    return summarizeConnectionTestMessage(codeMatch[1])
  }

  return withoutPrefix.length > 280 ? `${withoutPrefix.slice(0, 277)}…` : withoutPrefix
}

export function catalogModelHasReasoningControl(model: CatalogModel): boolean {
  return model.metadata?.supports_thinking === true
}

export function catalogModelSupportsImageInput(model: CatalogModel): boolean {
  const raw = model.metadata?.input_modalities
  return Array.isArray(raw) && raw.includes('image')
}

function inputModalitiesIncludeImage(raw: unknown): boolean {
  return Array.isArray(raw) && raw.includes('image')
}

export function resolveCatalogModelForProfile(
  profile: LLMModelProfile,
  provider: LLMProvider | null,
  catalog: CatalogProvider[]
): CatalogModel | undefined {
  if (profile.category !== 'llm' || !provider) {
    return undefined
  }
  const models = catalogModelsForProvider(provider, catalog, 'llm')
  if (profile.catalog_model_key) {
    const byKey = models.find((model) => model.key === profile.catalog_model_key)
    if (byKey) {
      return byKey
    }
    const suffix = profile.catalog_model_key.split('/').pop()
    if (suffix) {
      const bySuffix = models.find((model) => model.key === suffix)
      if (bySuffix) {
        return bySuffix
      }
    }
  }
  return models.find((model) => model.model_id === profile.model_id)
}

export function profileSupportsImageInput(
  profile: LLMModelProfile,
  provider: LLMProvider | null,
  catalog: CatalogProvider[]
): boolean {
  if (profile.category !== 'llm') {
    return false
  }
  if (inputModalitiesIncludeImage(profile.params?.input_modalities)) {
    return true
  }
  if (profile.params?.input_modalities !== undefined && profile.params?.input_modalities !== null) {
    return false
  }
  const catalogModel = resolveCatalogModelForProfile(profile, provider, catalog)
  return catalogModel ? catalogModelSupportsImageInput(catalogModel) : false
}

export function profileImageInputBadge(
  profile: LLMModelProfile,
  provider: LLMProvider | null,
  catalog: CatalogProvider[],
  t: (key: string) => string
): string | null {
  return profileSupportsImageInput(profile, provider, catalog)
    ? t('settings.modelsRegistry.badgeImageInput')
    : null
}

export function profileReasoningControlBadge(
  profile: LLMModelProfile,
  t: (key: string) => string
): string | null {
  if (profile.category !== 'llm') {
    return null
  }
  if (profile.reasoning_config?.supports_thinking === true) {
    return t('settings.modelsRegistry.badgeReasoningControl')
  }
  return null
}

export function modelCountLabel(profiles: LLMModelProfile[], providerId: number): string {
  const linked = profiles.filter((profile) => profile.provider_id === providerId)
  const llmCount = linked.filter((profile) => profile.category === 'llm').length
  const embeddingCount = linked.filter((profile) => profile.category === 'embedding').length
  const parts: string[] = []
  if (llmCount) {
    parts.push(`${llmCount} LLM`)
  }
  if (embeddingCount) {
    parts.push(`${embeddingCount} Emb`)
  }
  return parts.join(' · ') || '—'
}

export function presetDisplayName(provider: LLMProvider, catalog: CatalogProvider[]): string {
  const presetKey = inferCatalogPresetKey(provider, catalog)
  if (!presetKey) {
    return '—'
  }
  const preset = catalog.find((item) => item.key === presetKey || item.provider === presetKey)
  return preset?.name || presetKey
}

export function unregisteredCatalogModels(
  provider: LLMProvider,
  profiles: LLMModelProfile[],
  catalog: CatalogProvider[]
) {
  const linked = profiles.filter((profile) => profile.provider_id === provider.id)
  return (['llm', 'embedding'] as ModelProfileCategory[]).flatMap((category) =>
    catalogModelsForProvider(provider, catalog, category).filter(
      (model) =>
        !linked.some(
          (profile) =>
            profile.model_id === model.model_id &&
            profile.category === (model.category === 'embedding' ? 'embedding' : 'llm')
        )
    )
  )
}

export function defaultBadgesForProfile(
  profileId: number,
  defaults: {
    agent_profile_id: number | null
    mini_agent_profile_id: number | null
    embedding_profile_id: number | null
  },
  t: (key: string) => string
): string[] {
  const badges: string[] = []
  if (defaults.agent_profile_id === profileId) {
    badges.push(t('settings.modelsRegistry.badgeAgentDefault'))
  }
  if (defaults.mini_agent_profile_id === profileId) {
    badges.push(t('settings.modelsRegistry.badgeMiniDefault'))
  }
  if (defaults.embedding_profile_id === profileId) {
    badges.push(t('settings.modelsRegistry.badgeEmbeddingDefault'))
  }
  return badges
}
