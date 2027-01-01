import SearchableCombobox from '@/components/shared/SearchableCombobox'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  CUSTOM_CATALOG_MODEL_KEY,
  type CatalogModel,
  type ModelProfileCategory,
} from '@/lib/llmConfigApi'
import { useId } from 'react'
import { useTranslation } from 'react-i18next'
import { modelsRegistryKey } from './i18n'
import type { resolveModelSelection } from './modelSelection'
import { catalogModelHasReasoningControl, catalogModelSupportsImageInput } from './utils'

interface ModelPickerProps {
  category: ModelProfileCategory
  models: CatalogModel[]
  selection: ReturnType<typeof resolveModelSelection>
  modelId: string
  onChange: (key: string, modelId: string, model?: CatalogModel) => void
}

export default function ModelPicker({
  category,
  models,
  selection,
  modelId,
  onChange,
}: ModelPickerProps) {
  const { t } = useTranslation()
  const inputId = useId()
  const { custom, model, testOnSave } = selection
  const hint =
    category === 'vision'
      ? 'customVisionHint'
      : category === 'stt'
        ? custom
          ? 'customSttHint'
          : 'speechSaveHint'
        : 'customModelHint'

  return (
    <div className="min-w-0 space-y-1.5">
      <div className="flex flex-wrap items-center justify-between gap-x-2">
        <Label htmlFor={custom ? inputId : undefined}>
          {t(modelsRegistryKey(custom ? 'modelId' : 'selectModel'))}
        </Label>
        {models.length > 0 && (
          <Button
            type="button"
            variant="link"
            size="sm"
            className="h-8 px-0 text-xs text-muted-foreground hover:text-foreground"
            onClick={() => onChange(custom ? '' : CUSTOM_CATALOG_MODEL_KEY, '')}
          >
            {t(modelsRegistryKey(custom ? 'chooseFromCatalog' : 'enterModelId'))}
          </Button>
        )}
      </div>
      {custom ? (
        <>
          <Input
            id={inputId}
            aria-describedby={`${inputId}-hint`}
            className="font-mono text-sm"
            value={modelId}
            onChange={(event) => onChange(CUSTOM_CATALOG_MODEL_KEY, event.target.value)}
          />
          <p id={`${inputId}-hint`} className="text-xs text-muted-foreground">
            {t(modelsRegistryKey(hint))}
          </p>
        </>
      ) : (
        <SearchableCombobox
          value={model?.key ?? ''}
          placeholder={t(modelsRegistryKey('selectModel'))}
          searchPlaceholder={t(modelsRegistryKey('searchModels'))}
          emptyMessage={t('common.noResults')}
          clearable={false}
          options={models.map((entry) => ({
            value: entry.key,
            label: [
              entry.name,
              entry.model_id !== entry.name && entry.model_id,
              category === 'llm' &&
                catalogModelHasReasoningControl(entry) &&
                t(modelsRegistryKey('badgeReasoningControl')),
              catalogModelSupportsImageInput(entry) && t(modelsRegistryKey('badgeImageInput')),
            ]
              .filter(Boolean)
              .join(' · '),
          }))}
          onChange={(key) => {
            const selected = models.find((entry) => entry.key === key)
            if (selected) onChange(key, selected.model_id, selected)
          }}
        />
      )}
      {!custom && testOnSave ? (
        <p className="text-xs text-muted-foreground">
          {t(modelsRegistryKey(category === 'stt' ? 'speechSaveHint' : 'customVisionHint'))}
        </p>
      ) : null}
      {testOnSave ? (
        <p className="text-xs text-muted-foreground">{t(modelsRegistryKey('mediaOutboundHint'))}</p>
      ) : null}
    </div>
  )
}
