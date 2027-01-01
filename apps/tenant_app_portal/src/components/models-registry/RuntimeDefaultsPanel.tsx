import { FormField } from '@/components/shared/FormField'
import SearchableCombobox from '@/components/shared/SearchableCombobox'
import { Button } from '@/components/ui/button'
import type {
  CatalogProvider,
  LLMDefaults,
  LLMModelProfile,
  LLMProvider,
  ModelProfileCategory,
} from '@/lib/llmConfigApi'
import { useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { modelsRegistryKey, registerModelsRegistryI18n } from './i18n'
import { isAvailableDefault } from './utils'

interface RuntimeDefaultsPanelProps {
  defaults: LLMDefaults
  profiles: LLMModelProfile[]
  catalog: CatalogProvider[]
  providers: LLMProvider[]
  busy: boolean
  canWrite?: boolean
  onChange: (defaults: LLMDefaults) => void
}

type FieldDef = {
  key: keyof LLMDefaults
  category: ModelProfileCategory
  label: string
  clearable: boolean
}

const fields: FieldDef[] = [
  { key: 'agent_profile_id', category: 'llm', label: 'agentDefault', clearable: false },
  { key: 'mini_agent_profile_id', category: 'llm', label: 'miniDefault', clearable: false },
  {
    key: 'embedding_profile_id',
    category: 'embedding',
    label: 'embeddingDefault',
    clearable: false,
  },
  { key: 'stt_profile_id', category: 'stt', label: 'sttDefault', clearable: true },
  { key: 'vision_profile_id', category: 'vision', label: 'visionDefault', clearable: true },
]

function profilePickerLabel(profile: LLMModelProfile, providers: LLMProvider[]) {
  const providerName =
    providers.find((provider) => provider.id === profile.provider_id)?.display_name ||
    `#${profile.provider_id}`
  return `${providerName} · ${profile.name}`
}

function buildComboboxOptions(
  options: LLMModelProfile[],
  providers: LLMProvider[]
): { value: string; label: string }[] {
  return [...options]
    .sort((a, b) => {
      const pa =
        providers.find((p) => p.id === a.provider_id)?.display_name ?? String(a.provider_id)
      const pb =
        providers.find((p) => p.id === b.provider_id)?.display_name ?? String(b.provider_id)
      const byProvider = pa.localeCompare(pb)
      if (byProvider !== 0) {
        return byProvider
      }
      return a.name.localeCompare(b.name)
    })
    .map((profile) => ({
      value: String(profile.id),
      label: profilePickerLabel(profile, providers),
    }))
}

export function defaultsFormHasInvalid(
  defaults: LLMDefaults,
  profiles: LLMModelProfile[],
  providers: LLMProvider[],
  catalog: CatalogProvider[]
): boolean {
  const available = profiles.filter((profile) => isAvailableDefault(profile, providers, catalog))
  for (const field of fields) {
    if (!field.clearable) {
      continue
    }
    const value = defaults[field.key] ?? null
    if (value === null) {
      continue
    }
    const options = available.filter((profile) => profile.category === field.category)
    if (!options.some((profile) => profile.id === value)) {
      return true
    }
  }
  return false
}

export default function RuntimeDefaultsPanel({
  defaults,
  profiles,
  catalog,
  providers,
  busy,
  canWrite = true,
  onChange,
}: RuntimeDefaultsPanelProps) {
  registerModelsRegistryI18n()
  const { t } = useTranslation()
  const available = profiles.filter((profile) => isAvailableDefault(profile, providers, catalog))
  const disabled = busy || !canWrite

  const fieldRows = useMemo(() => {
    return fields.map((field) => {
      const options = available.filter((profile) => profile.category === field.category)
      const value = defaults[field.key] ?? null
      const unavailable = value !== null && !options.some((profile) => profile.id === value)
      return {
        ...field,
        value,
        comboboxOptions: buildComboboxOptions(options, providers),
        unavailable,
      }
    })
  }, [available, defaults, providers])

  return (
    <div className="space-y-4">
      {fieldRows.map((row) => (
        <FormField key={row.key} label={t(modelsRegistryKey(row.label))}>
          {row.comboboxOptions.length === 0 ? (
            <div className="space-y-1">
              <p className="text-sm text-muted-foreground">
                {t(modelsRegistryKey('notConfigured'))}
              </p>
              <Button variant="link" size="sm" className="h-auto p-0" asChild>
                <Link to="/settings/models/providers">{t(modelsRegistryKey('addModel'))}</Link>
              </Button>
            </div>
          ) : (
            <>
              <SearchableCombobox
                value={row.value === null ? '' : String(row.value)}
                onChange={(next) =>
                  onChange({
                    ...defaults,
                    [row.key]: next === '' ? null : Number(next),
                  })
                }
                options={row.comboboxOptions}
                placeholder={t(modelsRegistryKey('notConfigured'))}
                searchPlaceholder={t(modelsRegistryKey('searchModels'))}
                emptyMessage={t('common.noResults')}
                disabled={disabled}
                clearable={row.clearable}
                showClearButton={false}
                clearLabel={t(modelsRegistryKey('notConfigured'))}
              />
              {row.clearable && row.unavailable ? (
                <p role="alert" className="text-xs text-destructive">
                  {t(modelsRegistryKey('invalidDefault'))}
                </p>
              ) : null}
            </>
          )}
        </FormField>
      ))}
    </div>
  )
}
